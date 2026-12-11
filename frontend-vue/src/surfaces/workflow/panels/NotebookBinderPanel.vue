<template>
  <div class="wf-panel notebook-binder-panel">
    <div class="wf-panel__main wf-zen-surface">
      <!-- Standard Header -->
      <SurfaceToolbar label="Binder actions" density="comfortable">
        <template #left>
          <div class="binder-toolbar__title">
            <h2>Binders</h2>
            <p v-if="activeBinder" class="binder-toolbar__status">
              <span class="binder-status-badge" :class="`binder-status-badge--${activeBinder.metadata.state}`">
                {{ activeBinder.metadata.state.replaceAll('_', ' ') }}
              </span>
            </p>
            <p v-else>Select or create a binder.</p>
          </div>
        </template>
        <template #center>
          <select
            v-if="binders.length"
            v-model="selectedBinderId"
            class="binder-select binder-select--current"
            aria-label="Current binder"
          >
            <option v-if="!binders.some(b => (b.id || b.name) === selectedBinderId)"
              :value="selectedBinderId" disabled>Choose a Binder</option>
            <option v-for="b in binders" :key="b.id || b.name" :value="b.id || b.name">
              {{ b.title || b.name }}
            </option>
          </select>
        </template>
        <template #right>
          <RouterLink class="usx-btn" :to="{ name: 'reference-library', query: { binder: selectedBinderId || undefined } }">
            <UIcon name="book" aria-hidden="true" /> Reference Library
          </RouterLink>
          <BinderActions icon-only />
          <button class="usx-btn" type="button" @click="wf.requestBinderCreation()">
            <UIcon name="add" aria-hidden="true" /> New Binder
          </button>
        </template>
      </SurfaceToolbar>

      <!-- Loading / Error states -->
      <div v-if="loading" class="wf-loading">
        <UIcon name="sync" /> Loading binder data...
      </div>
      <div v-if="errorMessage" class="wf-error">
        <UIcon name="error" /> {{ errorMessage }}
      </div>
      <div v-if="successMessage" class="wf-success">
        <UIcon name="check_circle" /> {{ successMessage }}
      </div>

      <section v-if="activeBinder && !loading" class="binder-card" aria-label="Binder missions">
        <h3>Missions</h3>
        <div v-for="mission in binderMissions" :key="mission.id">
          <strong>{{ mission.title }}</strong> · {{ mission.status }}
          <RouterLink class="usx-btn" :to="{ path: '/snackbar', query: { tab: 'feeds', binder: selectedBinderId, mission: mission.id } }">
            <UIcon name="rss_feed" aria-hidden="true" /> Review feeds
          </RouterLink>
          <RouterLink class="usx-btn" :to="{ path: '/workflow', query: { tab: 'queue', binder: selectedBinderId, mission: mission.id } }">
            <UIcon name="pending_actions" aria-hidden="true" /> Open queue
          </RouterLink>
        </div>
        <form @submit.prevent="startBinderMission">
          <label>Mission objective <input v-model.trim="missionObjective" maxlength="500" required /></label>
          <button class="usx-btn" type="submit" :disabled="creatingMission || !missionObjective">
            <UIcon name="flag" aria-hidden="true" /> Start mission
          </button>
        </form>
      </section>
      <section v-if="activeBinder && !loading" class="binder-card" aria-label="Tasks in this Binder" @dragover.prevent @drop.prevent="dropRelatedTask">
        <div class="binder-card__toolbar" role="group" aria-label="Binder task actions">
          <div class="binder-card__heading">
            <h3>Tasks in this Binder</h3>
            <small>{{ relatedTasks.filter(task => task.status === 'completed').length }} of {{ relatedTasks.length }} done</small>
          </div>
          <div class="wf-segmented-group" role="group" aria-label="Task view mode">
            <button
              type="button"
              class="usx-btn wf-segmented-btn"
              :class="{ 'wf-segmented-btn--active': binderTaskViewMode === 'list' }"
              title="Task rows"
              @click="binderTaskViewMode = 'list'"
            >
              <UIcon name="table_rows" />
              <span>List</span>
            </button>
            <button
              type="button"
              class="usx-btn wf-segmented-btn"
              :class="{ 'wf-segmented-btn--active': binderTaskViewMode === 'kanban' }"
              title="Kanban view"
              @click="binderTaskViewMode = 'kanban'"
            >
              <UIcon name="view_kanban" />
              <span>Kanban</span>
            </button>
          </div>
          <button class="usx-btn" @click="addBinderTask"><UIcon name="add" /> Add task</button>
          <button class="usx-btn" @click="openDraftInEditor"><UIcon name="edit_document" /> Open draft in Editor</button>
        </div>

        <p v-if="!relatedTasks.length">Drop tasks here to link them to this binder.</p>

        <!-- List View -->
        <div v-if="binderTaskViewMode === 'list'" class="binder-task-list">
          <div
            v-for="group in binderTaskGroups"
            :key="group.name"
            class="binder-task-group"
            @dragover.prevent
            @drop.prevent="dropIntoGroup($event, group.name === 'Ungrouped' ? '' : group.name)"
          >
            <h4>{{ group.name }} <small>{{ group.tasks.length }}</small></h4>
            <p v-if="!group.tasks.length">Drop tasks here to group them.</p>
            <div
              v-for="task in group.tasks"
              :key="task.id"
              class="binder-task-row"
              :class="{ 'binder-task-row--selected': wf.selectedTask?.id === task.id }"
              draggable="true"
              @dragstart="wf.startTaskDrag($event, task)"
            >
              <input type="checkbox" :checked="task.status === 'completed'" :aria-label="`Complete ${task.title}`" @change="changeBinderTask(task, { status: task.status === 'completed' ? 'todo' : 'completed' })" />
              <button class="binder-task-main usx-btn" @click="openBinderTask(task)">
                <span class="binder-task-copy">
                  <strong>{{ task.title }}</strong>
                  <small>{{ wf.binders.find(b => b.id === task.binder)?.title || task.binder || "No Binder" }} · {{ formatStatus(task.status) }}</small>
                </span>
              </button>
              <div class="binder-task-controls">
                <select :value="task.status" :aria-label="`Status for ${task.title}`" @change="changeBinderTask(task, { status: ($event.target as HTMLSelectElement).value })">
                  <option v-if="!binderTaskStatuses.includes(task.status as any)" :value="task.status">{{ formatStatus(task.status) }}</option>
                  <option v-for="status in binderTaskStatuses" :key="status" :value="status">{{ formatStatus(status) }}</option>
                </select>
                <button class="usx-btn" :aria-label="`Move ${task.title}`" @click="moveBinderTask(task)"><UIcon name="drive_file_move" /></button>
                <button class="usx-btn" :aria-label="`Copy ${task.title}`" @click="copyBinderTask(task)"><UIcon name="content_copy" /></button>
              </div>
            </div>
          </div>
        </div>

        <!-- Kanban View -->
        <div v-else-if="binderTaskViewMode === 'kanban'" class="binder-kanban-board">
          <div
            v-for="status in binderTaskStatuses"
            :key="status"
            class="binder-kanban-column"
            @dragover.prevent
            @drop.prevent="dropIntoStatus($event, status)"
          >
            <div class="binder-kanban-column-header" :class="`binder-kanban-column-header--${status}`">
              <span class="binder-kanban-column-label">
                <UIcon :name="columnIcon(status)" />{{ formatStatus(status) }}
              </span>
            </div>
            <div class="binder-kanban-cards">
              <div v-if="binderVisibleByStatus[status]?.length === 0" class="binder-kanban-empty">No tasks</div>
              <div
                v-for="task in binderVisibleByStatus[status] || []"
                :key="task.id"
                class="binder-kanban-card"
                :class="{ 'binder-kanban-card--selected': wf.selectedTask?.id === task.id }"
                draggable="true"
                @dragstart="wf.startTaskDrag($event, task)"
                @click="openBinderTask(task)"
              >
                <div class="binder-kanban-card-top">
                  <button type="button" class="usx-btn binder-kanban-card-title" @click.stop="openBinderTask(task)">
                    {{ task.title }}
                  </button>
                </div>
                <p v-if="nextKanbanStep(task)" class="binder-kanban-card-next">{{ nextKanbanStep(task) }}</p>
                <div v-if="task.binder || task.tags.length" class="binder-kanban-card-pills">
                  <span v-if="task.binder" class="task-pill task-pill--board">{{ wf.binders.find(b => b.id === task.binder)?.title || task.binder }}</span>
                  <span v-for="tag in task.tags" :key="tag" class="task-pill task-pill--tag">{{ tag }}</span>
                </div>
                <select
                  class="binder-kanban-card-status"
                  :aria-label="`Status for ${task.title}`"
                  :value="task.status"
                  @click.stop
                  @change="changeBinderKanbanStatus(task, $event)"
                >
                  <option v-for="option in binderTaskStatuses" :key="option" :value="option">{{ formatStatus(option) }}</option>
                </select>
              </div>
            </div>
          </div>
        </div>
      </section>
      <section v-if="activeBinder && !loading" class="binder-card" aria-label="Binder documents">
        <h3><UIcon name="description" aria-hidden="true" /> Documents</h3>
        <p>Stored in the host vault and accessible from any local uCore profile.</p>
        <p v-if="!activeBinder.documents?.length">No saved documents yet.</p>
        <button v-for="document in activeBinder.documents || []" :key="document.path" class="usx-btn" @click="openSavedDocument(document)">
          <UIcon name="description" /> {{ document.filename }}
        </button>
      </section>
      <!-- Binder Active Workspace -->
      <div v-if="activeBinder && !loading" class="binder-workspace">
        <!-- Stage Navigation Bar -->
        <nav class="stages-nav">
          <button
            v-for="(stage, idx) in STAGES"
            :key="stage.id"
            class="stage-tab"
            :class="{ 'stage-tab--active': currentStage === stage.id }"
            type="button"
            @click="currentStage = stage.id"
          >
            <span class="stage-step">{{ idx + 1 }}</span>
            <span class="stage-label">{{ stage.label }}</span>
            <span
              v-if="getStageBadge(stage.id)"
              class="stage-badge"
            >
              {{ getStageBadge(stage.id) }}
            </span>
          </button>
        </nav>

        <!-- Stage 1: Brief -->
        <section v-if="currentStage === 'brief'" class="stage-content stage-brief">
          <DocumentArticle class="binder-document" :content="activeBinder.brief" @navigate="openBinderLink" />
        </section>

        <!-- Stage 2: Sources & Cryptographic Intake -->
        <section v-if="currentStage === 'sources'" class="stage-content stage-sources">
          <div class="sources-upload-box" @dragover.prevent @drop.prevent="onDropFiles">
            <UIcon name="cloud_upload" :size="32" />
            <p><strong>Drop document files here</strong> or choose files for cryptographic intake</p>
            <span class="subtext">Originals byte-preserved in {{ vaultPaths.effective.user }}/Memory/Intake/Originals/ with SHA-256 integrity</span>
            <input
              ref="fileInputRef"
              type="file"
              class="file-input-hidden"
              multiple
              @change="onFileSelected"
            />
            <button class="usx-btn wf-zen-secondary" type="button" @click="triggerFileInput">
              Browse Files
            </button>
          </div>

          <div class="sources-ledger">
            <h3>Attached Sources Ledger ({{ activeBinder.sources.length }})</h3>
            <div v-if="activeBinder.sources.length === 0" class="empty-hint">
              No source documents attached yet. Ingest documents to provide factual citation backing.
            </div>
            <div
              v-for="src in activeBinder.sources"
              :key="src.citation_tag"
              class="source-row"
            >
              <span class="source-tag">{{ src.citation_tag }}</span>
              <div class="source-info">
                <strong>{{ src.file_name }}</strong>
                <span class="source-hash">SHA256: {{ src.source_sha256 }}</span>
                <span class="source-path">{{ src.markdown_path }}</span>
              </div>
            </div>
          </div>
        </section>

        <!-- Stage 3: Plan -->
        <!-- Stage 3: Plan -->
        <section v-if="currentStage === 'plan'" class="stage-content stage-plan">
          <div class="plan-header">
            <div>
              <h3>Plan</h3>
              <p class="section-subtext">uFlow strictly enforces requirements mapping and execution budgeting.</p>
            </div>
            <div class="plan-actions">
              <button
                v-if="activeBinder.metadata.state === 'draft_brief' || activeBinder.metadata.state === 'planned'"
                class="usx-btn wf-zen-secondary"
                type="button"
                :disabled="authorisingRun"
                @click="authoriseRun"
              >
                <UIcon name="lock" />
                {{ authorisingRun ? 'Authorising...' : 'Authorise Run' }}
              </button>
              <button
                v-if="activeBinder.metadata.state === 'running' || activeBinder.metadata.state === 'blocked'"
                class="usx-btn wf-zen-secondary"
                type="button"
                :disabled="runningAssembly"
                @click="resumeRun"
              >
                <UIcon name="replay" />
                Resume from Checkpoint
              </button>
              <button class="usx-btn usx-btn--primary wf-zen-primary" type="button" :disabled="runningAssembly" @click="runAssembly">
                <UIcon name="play_arrow" />
                {{ runningAssembly ? 'Assembling Draft...' : 'Run Bounded Assembly' }}
              </button>
            </div>
          </div>

          <div class="requirements-grid">
            <div
              v-for="req in activeBinder.requirements"
              :key="req.id"
              class="req-card"
              :class="`req-card--${req.status}`"
            >
              <div class="req-card__header">
                <span class="req-id">{{ req.id }}</span>
                <span class="req-status">{{ req.status }}</span>
              </div>
              <h4>{{ req.title }}</h4>
              <p>{{ req.description }}</p>
            </div>
          </div>

          <div class="tasks-table-card">
            <h4>Assembly steps</h4>
            <div v-for="t in activeBinder.plan" :key="t.task_id" class="task-row">
              <span class="task-id">{{ t.task_id }}</span>
              <span class="task-title">{{ t.title }}</span>
              <span class="task-req">{{ t.req_id }}</span>
              <span class="task-status" :class="`task-status--${t.status}`">{{ t.status }}</span>
            </div>
          </div>
        </section>

        <!-- Stage 4: Decisions & Rationale Log -->
        <section v-if="currentStage === 'decisions'" class="stage-content stage-decisions">
          <div class="decisions-header">
            <div>
              <h3>Architectural Decisions & Rationale Log</h3>
              <p class="section-subtext">Record accepted choices, rejected proposals, and superseded alternatives.</p>
            </div>
            <button class="usx-btn usx-btn--primary wf-zen-primary" type="button" @click="showAddDecisionModal = true">
              <UIcon name="add" /> Record Decision
            </button>
          </div>

          <div v-if="!activeBinder.decisions || activeBinder.decisions.length === 0" class="empty-hint">
            No decisions recorded yet. Document key technical choices to maintain project traceability.
          </div>
          <div v-else class="decisions-grid">
            <div
              v-for="dec in activeBinder.decisions"
              :key="dec.id"
              class="decision-card"
            >
              <div class="decision-card__header">
                <span class="decision-id">{{ dec.id }}</span>
                <span class="decision-status" :class="`decision-status--${dec.status}`">{{ dec.status }}</span>
              </div>
              <h4>{{ dec.title }}</h4>
              <p v-if="dec.rationale" class="decision-rationale">{{ dec.rationale }}</p>
              <span class="decision-time">{{ new Date(dec.timestamp).toLocaleDateString() }}</span>
            </div>
          </div>
        </section>

        <!-- Stage 5: Zen Lite Editor & Anti-Drift Audit -->
        <section v-if="currentStage === 'draft'" class="stage-content stage-draft">
          <div class="draft-actions">
            <button class="usx-btn" @click="openDraftInEditor"><UIcon name="edit" /> Edit draft</button>
            <button class="usx-btn" :disabled="auditing" @click="runAudit"><UIcon name="fact_check" /> Check draft</button>
            <button class="usx-btn" @click="reloadBinder"><UIcon name="refresh" /> Refresh</button>
            <span>{{ wordCount }} words</span>
          </div>
          <!-- Anti-Drift Audit Result Banner -->
          <div v-if="auditReport" class="audit-banner" :class="auditReport.passed ? 'audit-banner--passed' : 'audit-banner--warn'">
            <UIcon :name="auditReport.passed ? 'check_circle' : 'warning'" />
            <div>
              <strong>Audit: {{ auditReport.coverage_percentage }}% Requirement Coverage</strong>
              <span v-if="auditReport.passed"> — All {{ auditReport.requirements_total }} requirements verified with provenance linkage.</span>
              <span v-else> — Missing requirements: {{ auditReport.missing_requirements?.join(', ') }}</span>
            </div>
          </div>

          <!-- Concurrency conflict banner -->
          <div v-if="conflictDetected" class="conflict-alert">
            <UIcon name="warning" />
            <div>
              <strong>Concurrency Conflict Detected!</strong>
              <p>The draft on disk was modified elsewhere. Your changes were not overwritten. Click 'Reload' to fetch latest disk revision.</p>
            </div>
          </div>

          <DocumentArticle v-if="editableDraft" class="binder-document" :content="editableDraft" @navigate="openBinderLink" />
          <p v-else>No draft yet. Open the editor to begin.</p>

          <div class="evidence-ledger">
            <h3>Evidence & Claim Citations Chain ({{ activeBinder.evidence?.length || 0 }})</h3>
            <div v-if="!activeBinder.evidence || activeBinder.evidence.length === 0" class="empty-hint">
              No evidence citations recorded. Run assembly or insert citation references.
            </div>
            <table v-else class="evidence-table">
              <thead>
                <tr>
                  <th>Requirement</th>
                  <th>Section</th>
                  <th>Citation</th>
                  <th>Source Hash</th>
                  <th>Verified</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="ev in activeBinder.evidence" :key="ev.req_id">
                  <td><code>{{ ev.req_id }}</code></td>
                  <td>{{ ev.section }}</td>
                  <td><span class="source-tag">{{ ev.citation }}</span></td>
                  <td><code>{{ ev.source_hash ? ev.source_hash.slice(0, 12) : '' }}...</code></td>
                  <td>{{ ev.verified_at ? new Date(ev.verified_at).toLocaleTimeString() : 'Verified' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <!-- Stage 6: Editions & Universal Export Bridges -->
        <section v-if="currentStage === 'publish'" class="stage-content stage-publish">
          <!-- Universal Export Bridges Card -->
          <div class="universal-exports-card">
            <div class="universal-exports-card__header">
              <UIcon name="share" />
              <div>
                <h4>Universal Export Bridges</h4>
                <p>Download the Binder draft for Jupyter or NotebookLM, or generate a vault index for Obsidian.</p>
              </div>
            </div>
            <div class="export-actions">
              <button class="usx-btn wf-zen-secondary" type="button" @click="exportGemini">
                <UIcon name="download" /> Download Markdown for NotebookLM
              </button>
              <button class="usx-btn wf-zen-secondary" type="button" @click="exportJupyter">
                <UIcon name="download" /> Download Jupyter notebook
              </button>
              <button class="usx-btn wf-zen-secondary" type="button" @click="exportObsidian">
                <UIcon name="folder_open" /> Generate Obsidian Vault Index
              </button>
            </div>
          </div>

          <!-- Sovereign Dispatch & Interactive Invitation Studio Card -->
          <div class="dispatch-studio-card">
            <div class="dispatch-studio-card__header">
              <div class="dispatch-studio-title">
                <UIcon name="send" />
                <div>
                  <h4>Invitations</h4>
                  <p>Publish an ephemeral, tracked-free interactive story or greeting card dispatch directly from this binder's content.</p>
                </div>
              </div>
              <div class="dispatch-header-actions">
                <a href="/api/dispatch/feed.xml" target="_blank" class="wf-zen-subtle action-btn" title="Open Syndicated RSS 2.0 Feed with GIF enclosures">
                  <UIcon name="rss_feed" /> Syndicated RSS
                </a>
                <button class="usx-btn wf-zen-secondary" type="button" @click="showDispatchCreator = !showDispatchCreator">
                  <UIcon :name="showDispatchCreator ? 'expand_less' : 'add'" />
                  {{ showDispatchCreator ? 'Close Studio' : 'New Dispatch' }}
                </button>
              </div>
            </div>

            <!-- Dispatch Creation Form Panel -->
            <div v-if="showDispatchCreator" class="dispatch-form">
              <div class="dispatch-form__grid">
                <div class="dispatch-form__col">
                  <label>Dispatch Title
                    <input v-model="dispatchForm.title" type="text" placeholder="e.g. Project Odyssey: Invitation to Collaborate" />
                  </label>
                  <label>Lead / Subtitle
                    <input v-model="dispatchForm.lead_text" type="text" placeholder="A short introduction…" />
                  </label>
                  <div class="form-row">
                    <label>Initial Viewport Mode
                      <select v-model="dispatchForm.mode_default">
                        <option value="card">[Card] Focused Step-by-Step Flow</option>
                        <option value="deck">[Deck] 10-Foot Lean-back Slide Deck</option>
                        <option value="prose">[Prose] 70ch Continuous Document</option>
                      </select>
                    </label>
                    <label>Expiration
                      <select v-model="dispatchForm.expires_in_hours">
                        <option :value="1">1 Hour</option>
                        <option :value="24">24 Hours (1 Day)</option>
                        <option :value="72">72 Hours (3 Days)</option>
                        <option :value="168">7 Days</option>
                        <option :value="0">Permanent (No expiry)</option>
                      </select>
                    </label>
                  </div>
                  <label class="checkbox-label">
                    <input v-model="dispatchForm.burn_after_read" type="checkbox" />
                    <span>Burn after read (dissolve into ether on first view or RSVP submission)</span>
                  </label>
                </div>

                <!-- Hero Animated BOB / Element Picker -->
                <div class="dispatch-form__col">
                  <div class="bob-header-row">
                    <label>Hero Animated BOB / Element</label>
                    <button class="usx-btn usx-btn--ghost wf-zen-subtle motif-toggle-btn" type="button" @click="showMotifGenerator = !showMotifGenerator">
                      <UIcon name="palette" /> {{ showMotifGenerator ? 'Hide Vector Generator' : 'Generate Vector Motif' }}
                    </button>
                  </div>

                  <!-- Vector Motif Generator Drawer -->
                  <div v-if="showMotifGenerator" class="motif-generator-box">
                    <span class="motif-box-title">Dot Lattice Vector Generator</span>
                    <div class="form-row">
                      <label>Motif
                        <select v-model="selectedMotif">
                          <option value="zen_envelope">Envelope</option>
                          <option value="teletext_pulse">Teletext Diamond Pulse</option>
                          <option value="cosmic_orbiter">Cosmic Celestial Orbiter</option>
                          <option value="signal_beacon">Signal</option>
                        </select>
                      </label>
                      <label>Palette
                        <select v-model="selectedMotifPalette">
                          <option value="teletext_ceefax">Teletext Ceefax (8 Colors)</option>
                          <option value="terminal_green">Terminal Green</option>
                        </select>
                      </label>
                    </div>
                    <button class="usx-btn usx-btn--primary wf-zen-primary motif-gen-btn" type="button" :disabled="generatingBob" @click="generateVectorBob">
                      <UIcon name="auto_awesome" /> {{ generatingBob ? 'Quantizing...' : 'Generate &amp; Set as Hero' }}
                    </button>
                  </div>

                  <div class="bob-picker">
                    <div
                      class="bob-option"
                      :class="{ 'bob-option--selected': !dispatchForm.hero_gif_name }"
                      @click="dispatchForm.hero_gif_name = ''"
                    >
                      <div class="bob-placeholder">None</div>
                      <span class="bob-label">No Hero</span>
                    </div>
                    <div
                      v-for="bob in catalogBobs"
                      :key="bob.id"
                      class="bob-option"
                      :class="{ 'bob-option--selected': dispatchForm.hero_gif_name === bob.asset_path }"
                      @click="dispatchForm.hero_gif_name = bob.asset_path"
                    >
                      <img :src="bob.preview_url || ('/api/dispatch/catalog/asset/' + bob.asset_path)" :alt="bob.name" class="bob-thumb" />
                      <span class="bob-label">{{ bob.name }}</span>
                    </div>
                  </div>
                </div>
              </div>

              <!-- Dispatch Markdown Content Preview / Edit -->
              <div class="dispatch-content-field">
                <div class="field-header">
                  <label>Dispatch Story Markdown (defaults to active binder draft)</label>
                  <button class="usx-btn usx-btn--ghost wf-zen-subtle" type="button" @click="dispatchForm.story_markdown = editableDraft">
                    <UIcon name="refresh" /> Reset from Current Draft
                  </button>
                </div>
                <textarea
                  v-model="dispatchForm.story_markdown"
                  rows="6"
                  class="dispatch-textarea"
                  placeholder="Enter story markdown with --- card breaks and ? [ ] RSVP choice blocks..."
                />
              </div>

              <div class="dispatch-actions">
                <button
                  class="usx-btn usx-btn--primary wf-zen-primary"
                  type="button"
                  :disabled="creatingDispatch || !dispatchForm.title.trim()"
                  @click="createBinderDispatch"
                >
                  <UIcon name="send" />
                  {{ creatingDispatch ? 'Creating Dispatch...' : 'Create invitation' }}
                </button>
              </div>
            </div>

            <!-- Existing Dispatches for this Binder -->
            <div class="binder-dispatches-list">
              <div class="dispatches-header">
                <h5>Invitations ({{ binderDispatches.length }})</h5>
                <button class="usx-btn usx-btn--ghost wf-zen-subtle" type="button" @click="loadBinderDispatches">
                  <UIcon name="refresh" /> Refresh
                </button>
              </div>

              <div v-if="binderDispatches.length === 0" class="empty-hint">
                No interactive dispatches published for this binder yet. Click "New Dispatch" above to generate a shareable token.
              </div>

              <div v-for="disp in binderDispatches" :key="disp.id" class="dispatch-item-card">
                <div class="dispatch-item-main">
                  <div class="dispatch-item-info">
                    <div class="dispatch-item-title-row">
                      <strong>{{ disp.title }}</strong>
                      <span class="dispatch-mode-tag">Mode: {{ disp.mode_default }}</span>
                      <span v-if="disp.burn_after_read" class="dispatch-burn-tag">🔥 Burn After Read</span>
                      <span v-if="disp.is_expired" class="dispatch-expired-tag">Expired</span>
                    </div>
                    <div class="dispatch-item-meta">
                      <span>Token: <code>{{ disp.token }}</code></span>
                      <span>Created: {{ new Date(disp.created_at).toLocaleDateString() }}</span>
                      <span v-if="disp.expires_at">Expires: {{ new Date(disp.expires_at).toLocaleDateString() }}</span>
                      <span>Views: {{ disp.views_count || 0 }}</span>
                    </div>
                  </div>

                  <div class="dispatch-item-actions">
                    <a :href="'/p/' + disp.token" target="_blank" class="wf-zen-secondary action-btn" title="Open Guest Interactive Story">
                      <UIcon name="open_in_new" /> Open Story (/p/{{ disp.token }})
                    </a>
                    <a :href="'/api/dispatch/preview-email/' + disp.id" target="_blank" class="wf-zen-secondary action-btn" title="View Prose HTML Email">
                      <UIcon name="mail" /> Preview Email
                    </a>
                    <button
                      class="usx-btn wf-zen-secondary action-btn"
                      type="button"
                      :disabled="exportingOfflineId === disp.id"
                      @click="exportOffline(disp.id)"
                      title="Export Standalone Offline HTML and signed .capsule"
                    >
                      <UIcon name="download" />
                      {{ exportingOfflineId === disp.id ? 'Exporting...' : 'Export Offline' }}
                    </button>
                    <button
                      class="usx-btn wf-zen-secondary action-btn"
                      type="button"
                      @click="toggleResponsesLedger(disp.id)"
                    >
                      <UIcon name="ballot" />
                      RSVPs ({{ (disp.responses && disp.responses.length) || (responsesByDispatch[disp.id] && responsesByDispatch[disp.id].length) || 0 }})
                    </button>
                  </div>
                </div>

                <!-- Responses Ledger Drawer -->
                <div v-if="activeResponseDispatchId === disp.id" class="responses-ledger">
                  <div class="ledger-header-row">
                    <h6>RSVP &amp; Response Ledger ({{ responsesByDispatch[disp.id]?.length || 0 }} submissions)</h6>
                    <div class="ledger-header-actions">
                      <label class="sync-reminders-checkbox" title="Automatically push converted task to Apple Reminders under this Binder's list">
                        <input type="checkbox" v-model="syncToRemindersOnTaskCreation" />
                        <span>Apple Reminders Sync</span>
                      </label>
                      <label class="wf-zen-subtle ingest-file-btn" title="Ingest offline response JSON file into Activity Pod">
                        <UIcon name="file_upload" /> Ingest Offline File
                        <input type="file" accept=".json" @change="handleUploadResponseFile($event, disp.id)" style="display:none;" />
                      </label>
                    </div>
                  </div>
                  <div v-if="!responsesByDispatch[disp.id] || responsesByDispatch[disp.id].length === 0" class="empty-hint">
                    No responses or RSVP submissions received yet.
                  </div>
                  <table v-else class="responses-table">
                    <thead>
                      <tr>
                        <th>Respondent / Attendee</th>
                        <th>Status</th>
                        <th>Email / Note</th>
                        <th>Form Responses</th>
                        <th>Timestamp</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="(resp, rIdx) in responsesByDispatch[disp.id]" :key="rIdx">
                        <td><strong>{{ resp.name || resp.attendee_name || 'Anonymous' }}</strong></td>
                        <td>
                          <span class="status-pill" :class="'status-' + (resp.status || 'received')">
                            {{ resp.status || 'Received' }}
                          </span>
                        </td>
                        <td>{{ resp.email || resp.notes || '-' }}</td>
                        <td>
                          <div v-if="resp.answers" class="answers-summary">
                            <span v-for="(val, q) in resp.answers" :key="q" class="answer-item">
                              <code>{{ q }}</code>: {{ val }}
                            </span>
                          </div>
                          <span v-else>-</span>
                        </td>
                        <td class="time-col">{{ new Date(resp.timestamp || resp.created_at || Date.now()).toLocaleTimeString() }}</td>
                        <td class="action-col">
                          <span v-if="resp.task_id" class="task-badge" :title="'Linked task: ' + resp.task_id">
                            <UIcon name="task_alt" /> Linked
                          </span>
                          <button
                            v-else
                            class="usx-btn usx-btn--ghost wf-zen-subtle create-task-btn"
                            :disabled="creatingTaskIndex === `${disp.id}-${rIdx}`"
                            @click="convertRsvpToTask(disp.id, rIdx)"
                            title="Create a task from this response"
                          >
                            <UIcon name="add_task" />
                            {{ creatingTaskIndex === `${disp.id}-${rIdx}` ? 'Converting...' : 'Create Task' }}
                          </button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>

          <div class="acceptance-box">
            <h3>Accept Working Draft into Immutable Edition</h3>
            <p>Freezes current draft, requirements coverage, and evidence into a permanent snapshot.</p>
            <div class="accept-form">
              <input
                v-model="reviewerNotes"
                type="text"
                class="notes-input"
                placeholder="Reviewer notes / approval rationale..."
              />
              <button class="usx-btn usx-btn--primary wf-zen-primary" type="button" :disabled="acceptingEdition" @click="acceptEdition">
                <UIcon name="verified" /> {{ acceptingEdition ? 'Accepting...' : 'Accept Edition' }}
              </button>
            </div>
          </div>

          <div class="editions-list">
            <h3>Publications</h3>
            <div v-if="!activeBinder.editions || activeBinder.editions.length === 0" class="empty-hint">
              No accepted editions yet. Once the draft is reviewed, accept it to freeze edition 1.
            </div>
            <div
              v-for="ed in activeBinder.editions"
              :key="ed.edition"
              class="edition-card"
            >
              <div class="edition-card__header">
                <div class="edition-title">
                  <span class="edition-badge">Edition {{ ed.edition }}</span>
                  <strong>{{ ed.file_name }}</strong>
                </div>
                <button class="usx-btn" type="button" :disabled="previewingEdition !== null"
                  @click="reviewEditionLinks(ed.edition)">
                  <UIcon name="link" />{{ previewingEdition === ed.edition ? 'Checking links…' : 'Review links' }}
                </button>
                <button
                  class="usx-btn usx-btn--primary wf-zen-primary"
                  type="button"
                  :disabled="publishingEdition !== null"
                  @click="publishEdition(ed.edition)"
                >
                  <UIcon name="public" />
                  {{ publishingEdition === ed.edition ? 'Exporting…' : 'Export to Public' }}
                </button>
              </div>
              <section v-if="editionLinkPreview?.binder === selectedBinderId && editionLinkPreview.edition === ed.edition"
                aria-label="Edition link preview"
                class="edition-link-preview">
                <header class="edition-link-preview__header">
                  <strong>Link manifest preview</strong>
                  <span class="edition-link-preview__count">{{ editionLinkPreview.links.length }} link{{ editionLinkPreview.links.length === 1 ? '' : 's' }}</span>
                </header>
                <p v-if="!editionLinkPreview.links.length" role="status" class="edition-link-preview__empty">
                  <UIcon name="info" :size="16" /> No wiki links in this edition.
                </p>
                <div v-else class="edition-link-preview__list">
                  <div v-for="link in editionLinkPreview.links" :key="JSON.stringify(link)" class="edition-link-item">
                    <span class="edition-link-item__target">
                      <UIcon name="link" :size="16" />
                      <code>{{ link.label || link.target }}</code>
                    </span>
                    <span class="edition-link-item__badge" :class="`edition-link-item__badge--${link.status}`">
                      <UIcon :name="linkStatusIcon(link.status)" :size="14" />
                      {{ linkPreviewLabels[link.status] }}
                    </span>
                  </div>
                </div>
              </section>
              <p class="edition-notes">"{{ ed.reviewer_notes }}"</p>
              <div class="edition-meta">
                <span>SHA-256: <code>{{ ed.sha256 }}</code></span>
                <span>Sources: {{ ed.sources_count }}</span>
                <span>Created: {{ new Date(ed.created_at).toLocaleString() }}</span>
              </div>
            </div>
          </div>

          <div v-if="publicationReceipt?.binder_id === selectedBinderId" class="publication-receipt-card" role="status">
            <header>
              <UIcon name="check_circle" />
              <strong>Publication receipt</strong>
            </header>
            <div class="receipt-details">
              <div><strong>Target:</strong> {{ publicationReceipt.target }}</div>
              <div><strong>Published At:</strong> {{ publicationReceipt.published_at }}</div>
              <div><strong>Static Output:</strong> <code>{{ publicationReceipt.output_path }}</code></div>
              <p>Open the static output in your local file browser.</p>
            </div>
          </div>
        </section>
      </div>

      <!-- Add Decision Modal -->
      <div v-if="showAddDecisionModal" class="modal-backdrop" @click.self="showAddDecisionModal = false">
        <div class="modal-card">
          <header class="modal-header">
            <h3>Record Architectural Decision</h3>
            <button class="usx-btn usx-btn--ghost" type="button" aria-label="Close" @click="showAddDecisionModal = false"><UIcon name="close" /></button>
          </header>
          <div class="modal-body">
            <label>Decision Title
              <input v-model="newDecision.title" type="text" placeholder="e.g. Use local mDNS over centralized DNS" />
            </label>
            <label>Status
              <select v-model="newDecision.status" class="binder-select">
                <option value="accepted">Accepted</option>
                <option value="rejected">Rejected</option>
                <option value="superseded">Superseded</option>
              </select>
            </label>
            <label>Rationale / Architecture Context
              <textarea v-model="newDecision.rationale" rows="3" placeholder="Why this option was chosen or rejected..." />
            </label>
          </div>
          <footer class="modal-footer">
            <button class="usx-btn wf-zen-secondary" type="button" @click="showAddDecisionModal = false">Cancel</button>
            <button class="usx-btn usx-btn--primary wf-zen-primary" type="button" :disabled="!newDecision.title.trim()" @click="addDecision">
              Save Decision
            </button>
          </footer>
        </div>
      </div>

      <Teleport to="body">
        <div v-if="showCreateModal" class="modal-backdrop binder-dialog-backdrop"
          @click.self="!creating && (showCreateModal = false)"
          @keydown.esc.stop="!creating && (showCreateModal = false)">
          <form class="modal-card binder-dialog" role="dialog" aria-modal="true"
            aria-label="New Binder" @submit.prevent="createBinder">
            <header class="modal-header">
              <h3>New Binder</h3>
              <button class="usx-btn binder-dialog__close" type="button" aria-label="Close"
                :disabled="creating" @click="showCreateModal = false"><UIcon name="close" /></button>
            </header>
            <div class="modal-body">
              <label>Name
                <input v-model="newBinder.title" type="text" placeholder="My learning project" required />
              </label>
              <label>Description (optional)
                <textarea v-model="newBinder.outcome" rows="2" placeholder="What belongs in this Binder?" />
              </label>
              <label>Audience
                <input v-model="newBinder.audience" type="text" placeholder="Me, my family or my community" />
              </label>
              <p v-if="errorMessage" role="alert">{{ errorMessage }}</p>
            </div>
            <footer class="modal-footer">
              <button class="usx-btn" type="button" :disabled="creating" @click="showCreateModal = false">Cancel</button>
              <button class="usx-btn usx-btn--primary" type="submit" :disabled="creating || !newBinder.title.trim()">
                {{ creating ? 'Creating…' : 'Create Binder' }}
              </button>
            </footer>
          </form>
        </div>
      </Teleport>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, computed, watch, toRefs } from "vue";
import BinderActions from "../../../skills/molecules/BinderActions.vue";
import SurfaceToolbar from "../../../skills/organisms/SurfaceToolbar.vue";
import { useWorkflowStore } from "@/stores/workflow";
import DocumentArticle from "@/skills/molecules/DocumentArticle.vue";
import UIcon from "@/skills/atoms/UIcon.vue";
import { useVaultPathsStore } from "@/stores/vaultPaths";

const STAGES = [
  { id: "brief", label: "Brief" },
  { id: "sources", label: "Sources" },
  { id: "plan", label: "Plan" },
  { id: "decisions", label: "Decisions Log" },
  { id: "draft", label: "Draft" },
  { id: "publish", label: "Publish" },
];

const wf = useWorkflowStore();
const vaultPaths = useVaultPathsStore();
const { binders, activeBinderId: selectedBinderId, binderStage: currentStage } = toRefs(wf);
const activeBinder = ref<any>(null);


const loading = ref(false);
const savingDraft = ref(false);
const runningAssembly = ref(false);
const acceptingEdition = ref(false);
type EditionLinkStatus = "outside_edition" | "heading_found" | "ambiguous_heading" | "missing_heading";
const linkPreviewLabels: Record<EditionLinkStatus, string> = {
  outside_edition: "Outside this edition",
  heading_found: "Heading found in source",
  ambiguous_heading: "More than one matching heading",
  missing_heading: "Heading missing",
};
function linkStatusIcon(status: EditionLinkStatus): string {
  switch (status) {
    case "heading_found": return "check_circle";
    case "outside_edition": return "open_in_new";
    case "ambiguous_heading": return "warning";
    case "missing_heading": return "error_outline";
    default: return "help_outline";
  }
}
const editionLinkPreview = ref<{ binder: string; edition: number; links: { target: string; label?: string; status: EditionLinkStatus }[] } | null>(null);
const previewingEdition = ref<number | null>(null);
const publishingEdition = ref<number | null>(null);
const creating = ref(false);
const authorisingRun = ref(false);
const auditing = ref(false);
const auditReport = ref<any>(null);
const editorFont = ref<"serif" | "sans" | "mono">("serif");

const errorMessage = ref("");
const successMessage = ref("");
const conflictDetected = ref(false);

const editableDraft = ref("");
const loadedBaseHash = ref("");
const reviewerNotes = ref("");
const publicationReceipt = ref<any>(null);

const showDispatchCreator = ref(false);
const creatingDispatch = ref(false);
const catalogBobs = ref<any[]>([]);
const binderDispatches = ref<any[]>([]);
const responsesByDispatch = ref<Record<string, any[]>>({});
const activeResponseDispatchId = ref<string | null>(null);
const showMotifGenerator = ref(false);
const selectedMotif = ref("zen_envelope");
const selectedMotifPalette = ref("teletext_ceefax");
const generatingBob = ref(false);
const exportingOfflineId = ref<string | null>(null);
const syncToRemindersOnTaskCreation = ref(true);
const creatingTaskIndex = ref<string | null>(null);
const dispatchForm = ref({
  title: "",
  lead_text: "",
  story_markdown: "",
  hero_gif_name: "",
  mode_default: "card",
  expires_in_hours: 24,
  burn_after_read: false,
});

const showCreateModal = ref(false);
const newBinder = ref({
  id: "",
  title: "",
  outcome: "",
  audience: "General",
});

const showAddDecisionModal = ref(false);
const newDecision = ref({
  title: "",
  status: "accepted",
  rationale: "",
});

const fileInputRef = ref<HTMLInputElement | null>(null);

const wordCount = computed(() => {
  if (!editableDraft.value) return 0;
  const words = editableDraft.value.trim().split(/\s+/);
  return words[0] === "" ? 0 : words.length;
});

const readingTimeMinutes = computed(() => {
  return Math.ceil(wordCount.value / 200) || 1;
});

function getStageBadge(stageId: string): string {
  if (!activeBinder.value) return "";
  if (stageId === "sources") return String(activeBinder.value.sources?.length || 0);
  if (stageId === "plan") return String(activeBinder.value.requirements?.length || 0);
  if (stageId === "decisions") return String(activeBinder.value.decisions?.length || 0);
  if (stageId === "publish") return String(activeBinder.value.editions?.length || 0);
  return "";
}

watch(() => wf.binderCreateRequested, requested => {
  if (requested) { showCreateModal.value = true; wf.binderCreateRequested = false; }
}, { immediate: true });
const binderMissions = computed(() => wf.missions.filter(mission => mission.binder === selectedBinderId.value));
const missionObjective = ref("");
const creatingMission = ref(false);

async function startBinderMission() {
  if (creatingMission.value || !selectedBinderId.value || !missionObjective.value) return;
  creatingMission.value = true;
  errorMessage.value = "";
  try {
    await wf.createMission(missionObjective.value, selectedBinderId.value);
    missionObjective.value = "";
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : String(error);
  } finally {
    creatingMission.value = false;
  }
}

const relatedTasks = computed(() => wf.tasks.filter(task => task.binder === selectedBinderId.value));

// Binder task view mode
const binderTaskViewMode = ref<"list" | "kanban">("list");
const binderTaskStatuses = ["todo", "in-progress", "review", "blocked", "completed"] as const;

const binderVisibleTasks = computed(() => relatedTasks.value.filter(task => binderTaskCompletionFilter.value === "all" || (binderTaskCompletionFilter.value === "done" ? task.status === "completed" : !["completed", "superseded", "cancelled", "archived"].includes(task.status))));
const binderVisibleByStatus = computed(() => Object.fromEntries(binderTaskStatuses.map(status => [status, binderVisibleTasks.value.filter(task => task.status === status)])));
const binderTaskGroups = computed(() => [...new Set(binderVisibleTasks.value.map(task => task.group || "Ungrouped"))].map(name => ({ name, tasks: binderVisibleTasks.value.filter(task => (task.group || "Ungrouped") === name) })));
const binderTaskCompletionFilter = ref<"active" | "done" | "all">("active");

function nextKanbanStep(task: any) {
  return task.steps?.find((step: any) => step.status !== "completed")?.title;
}

function formatStatus(status: string): string {
  const labels: Record<string, string> = {
    todo: "To Do",
    "in-progress": "In Progress",
    review: "Review",
    blocked: "Blocked",
    completed: "Done",
  };
  return labels[status] || status;
}

function columnIcon(status: string): string {
  const icons: Record<string, string> = {
    todo: "radio_button_unchecked",
    "in-progress": "play_circle",
    review: "rate_review",
    blocked: "block",
    completed: "task_alt",
  };
  return icons[status] || "circle";
}

async function changeBinderTask(task: any, patch: { status?: string; group?: string; binder?: string }) {
  if (task.steps?.some((s: any) => s.status !== "completed") && (patch.status === "in-progress" || patch.status === "completed")) {
    // Would open story form, but for binder panel just update directly
  }
  try { await wf.patchTask(task.id, patch); }
  catch (error) { errorMessage.value = error instanceof Error ? error.message : "Could not update task"; }
}

async function changeBinderKanbanStatus(task: any, event: Event) {
  const control = event.target as HTMLSelectElement;
  const status = control.value;
  control.value = task.status;
  await changeBinderTask(task, { status });
}

function moveBinderTask(task: any) {
  const binder = window.prompt("Move to Binder ID", task.binder || "");
  if (binder?.trim()) changeBinderTask(task, { binder: binder.trim() });
}

function copyBinderTask(task: any) {
  const binder = window.prompt("Copy to Binder ID", task.binder || "");
  if (!binder?.trim()) return;
  wf.duplicateTask(task.id, { binder: binder.trim() }).catch((e: any) => { errorMessage.value = e instanceof Error ? e.message : "Could not copy task"; });
}

function openBinderTask(task: any) {
  wf.openTask(task);
}

async function dropIntoGroup(event: DragEvent, group: string) {
  try { await wf.dropTask(event, { group }); }
  catch (error) { errorMessage.value = error instanceof Error ? error.message : "Could not move task"; }
}

async function dropIntoStatus(event: DragEvent, status: string) {
  try { await wf.dropTask(event, { status }); }
  catch (error) { errorMessage.value = error instanceof Error ? error.message : "Could not move task"; }
}

async function dropRelatedTask(event: DragEvent) {
  try { await wf.dropTask(event, { binder: selectedBinderId.value }); }
  catch (error) { errorMessage.value = error instanceof Error ? error.message : "Could not link task"; }
}
async function addBinderTask() {
  const title = window.prompt("Task title");
  if (!title?.trim()) return;
  try { await wf.createTask(title.trim(), "inbox", selectedBinderId.value); }
  catch (error) { errorMessage.value = error instanceof Error ? error.message : "Could not create task"; }
}
async function openBinderLink(href: string) {
  try {
    const documentPath = activeBinder.value?.documents?.[0]?.path;
    if (!documentPath) throw new Error("This Binder has no attached documents.");
    const root = documentPath.slice(0, documentPath.lastIndexOf("/docs/") + 1);
    const path = decodeURIComponent(new URL(href, `https://workspace.invalid${root}draft.md`).pathname);
    const document = activeBinder.value?.documents?.find((item: { path: string }) => item.path === path);
    if (!document) throw new Error("This document is not attached to the selected Binder.");
    await openSavedDocument(document);
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Could not open attached document";
  }
}
async function openSavedDocument(document: { path: string; filename: string }) {
  try { await wf.openVaultDocument(document.path, document.filename, selectedBinderId.value); }
  catch (error) { errorMessage.value = error instanceof Error ? error.message : "Could not open document"; }
}
function openDraftInEditor() {
  if (!activeBinder.value) return;
  wf.openBinderDocument(selectedBinderId.value, `${activeBinder.value.metadata.title} · Draft`, editableDraft.value, loadedBaseHash.value);
}
async function fetchBinders(force = false) {
  try {
    await wf.fetchBinders(force);
    if (!selectedBinderId.value && binders.value.length) selectedBinderId.value = binders.value[0].id;
    else if (selectedBinderId.value) await loadActiveBinder();
  } catch (error) { errorMessage.value = error instanceof Error ? error.message : "Could not load binders"; }
}
let binderRequest = 0;
watch(selectedBinderId, () => { void loadActiveBinder(); });
watch(() => binders.value.find(binder => binder.id === selectedBinderId.value)?.title, title => {
  if (title && activeBinder.value?.metadata.id === selectedBinderId.value) {
    activeBinder.value.metadata.title = title;
  }
});

async function loadActiveBinder() {
  const requestId = ++binderRequest;
  if (!selectedBinderId.value) {
    activeBinder.value = null;
    loading.value = false;
    return;
  }
  loading.value = true;
  errorMessage.value = "";
  conflictDetected.value = false;
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}`);
    if (res.status === 404) {
      if (requestId === binderRequest) {
        activeBinder.value = null;
        errorMessage.value = "Binder unavailable. Choose another Binder or create one.";
      }
      return;
    }
    if (!res.ok) throw new Error(`Failed loading binder (${res.status})`);
    const data = await res.json();
    if (requestId !== binderRequest) return;
    activeBinder.value = data.binder;
    editableDraft.value = data.binder.draft || "";
    if (!dispatchForm.value.story_markdown) {
      dispatchForm.value.story_markdown = editableDraft.value;
    }
    loadedBaseHash.value = data.binder.draft_sha256 || "";
    await loadBinderDispatches();
  } catch (e: any) {
    if (requestId === binderRequest) errorMessage.value = e.message || String(e);
  } finally {
    if (requestId === binderRequest) loading.value = false;
  }
}

async function reloadBinder() {
  await loadActiveBinder();
  successMessage.value = "Draft reloaded from disk revision.";
  setTimeout(() => { successMessage.value = ""; }, 3000);
}

function triggerFileInput() {
  fileInputRef.value?.click();
}

async function onFileSelected(event: Event) {
  const target = event.target as HTMLInputElement;
  if (!target.files?.length) return;
  await uploadFiles(Array.from(target.files));
  target.value = "";
}

async function onDropFiles(event: DragEvent) {
  if (!event.dataTransfer?.files?.length) return;
  await uploadFiles(Array.from(event.dataTransfer.files));
}

async function uploadFiles(files: File[]) {
  if (!selectedBinderId.value) return;
  errorMessage.value = "";
  successMessage.value = "";
  loading.value = true;
  try {
    for (const file of files) {
      const formData = new FormData();
      formData.append("file", file, file.name);
      formData.append("author", "User");
      const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/intake`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.error || `Intake failed for ${file.name}`);
      }
    }
    successMessage.value = `Successfully ingested ${files.length} document(s) with SHA-256 provenance.`;
    await loadActiveBinder();
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    loading.value = false;
  }
}

async function runAssembly() {
  if (!selectedBinderId.value) return;
  runningAssembly.value = true;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/run`, {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Assembly failed (${res.status})`);
    const data = await res.json();
    activeBinder.value = data.binder;
    editableDraft.value = data.binder.draft;
    loadedBaseHash.value = data.binder.draft_sha256;
    currentStage.value = "draft";
    successMessage.value = "Draft successfully assembled with anti-drift citations!";
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    runningAssembly.value = false;
  }
}

async function saveDraft() {
  if (!selectedBinderId.value) return;
  savingDraft.value = true;
  errorMessage.value = "";
  successMessage.value = "";
  conflictDetected.value = false;
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/draft`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        content: editableDraft.value,
        expected_base_hash: loadedBaseHash.value,
      }),
    });
    if (res.status === 409) {
      conflictDetected.value = true;
      const data = await res.json();
      throw new Error(data.message || "Concurrency conflict: base hash mismatch!");
    }
    if (!res.ok) {
      const data = await res.json();
      throw new Error(data.error || `Failed saving draft (${res.status})`);
    }
    const data = await res.json();
    loadedBaseHash.value = data.draft_sha256;
    if (activeBinder.value) {
      activeBinder.value.draft_sha256 = data.draft_sha256;
    }
    successMessage.value = "Draft saved cleanly with hash integrity verification.";
    setTimeout(() => { successMessage.value = ""; }, 3000);
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    savingDraft.value = false;
  }
}

async function acceptEdition() {
  if (!selectedBinderId.value) return;
  acceptingEdition.value = true;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/accept`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ notes: reviewerNotes.value }),
    });
    if (!res.ok) throw new Error(`Accept edition failed (${res.status})`);
    const data = await res.json();
    successMessage.value = `Edition ${data.edition.edition} accepted and frozen into immutable storage.`;
    reviewerNotes.value = "";
    await loadActiveBinder();
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    acceptingEdition.value = false;
  }
}

async function reviewEditionLinks(edition: number) {
  const binder = selectedBinderId.value;
  if (!binder || previewingEdition.value !== null) return;
  previewingEdition.value = edition;
  editionLinkPreview.value = null;
  errorMessage.value = "";
  try {
    const response = await fetch(`/api/binder/${encodeURIComponent(binder)}/publish`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ edition, preview: true }),
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || "Could not review edition links");
    if (selectedBinderId.value === binder) editionLinkPreview.value = { binder, edition, links: data.preview.links };
  } catch (error) {
    if (selectedBinderId.value === binder) errorMessage.value = error instanceof Error ? error.message : "Could not review edition links";
  } finally {
    previewingEdition.value = null;
  }
}

async function publishEdition(edNum: number) {
  const binder = selectedBinderId.value;
  if (!binder || publishingEdition.value !== null) return;
  publishingEdition.value = edNum;
  publicationReceipt.value = null;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(binder)}/publish`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ edition: edNum, target: "local_static" }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `Export failed (${res.status})`);
    if (selectedBinderId.value !== binder) return;
    publicationReceipt.value = data.receipt;
    successMessage.value = `Edition ${edNum} exported to the local Public editions folder.`;
    await loadActiveBinder();
  } catch (error) {
    if (selectedBinderId.value === binder) {
      errorMessage.value = error instanceof Error ? error.message : "Could not export the edition";
    }
  } finally {
    publishingEdition.value = null;
  }
}

async function createBinder() {
  if (creating.value || !newBinder.value.title.trim()) return;
  newBinder.value.id = newBinder.value.title.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || `binder-${Date.now()}`;
  creating.value = true;
  errorMessage.value = "";
  try {
    const res = await fetch("/api/binder/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(newBinder.value),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || `Creation failed (${res.status})`);
    }
    const data = await res.json();
    showCreateModal.value = false;
    newBinder.value = { id: "", title: "", outcome: "", audience: "General" };
    await fetchBinders(true);
    selectedBinderId.value = data.binder.metadata.id;
    await loadActiveBinder();
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    creating.value = false;
  }
}

async function authoriseRun() {
  if (!selectedBinderId.value) return;
  authorisingRun.value = true;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/authorise`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        network_allowed: false,
        run_budget: { max_iterations: 10, max_token_budget: 100000 },
      }),
    });
    if (!res.ok) throw new Error(`Authorisation failed (${res.status})`);
    successMessage.value = "Run authorized with budget receipts (max 10 iterations).";
    await loadActiveBinder();
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    authorisingRun.value = false;
  }
}

async function resumeRun() {
  if (!selectedBinderId.value) return;
  runningAssembly.value = true;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/resume`, {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Resume failed (${res.status})`);
    const data = await res.json();
    activeBinder.value = data.binder;
    editableDraft.value = data.binder.draft || "";
    loadedBaseHash.value = data.binder.draft_sha256 || "";
    successMessage.value = "Resumed and reconciled from last durable checkpoint.";
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    runningAssembly.value = false;
  }
}

async function addDecision() {
  if (!selectedBinderId.value || !newDecision.value.title.trim()) return;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/decisions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(newDecision.value),
    });
    if (!res.ok) throw new Error(`Recording decision failed (${res.status})`);
    showAddDecisionModal.value = false;
    newDecision.value = { title: "", status: "accepted", rationale: "" };
    successMessage.value = "Decision recorded cleanly in decisions.json ledger.";
    await loadActiveBinder();
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  }
}

function insertCitation(citationTag: string) {
  if (!citationTag) return;
  editableDraft.value += ` [${citationTag}]`;
  successMessage.value = `Citation [${citationTag}] inserted into draft.`;
  setTimeout(() => { successMessage.value = ""; }, 2500);
}

async function runAudit() {
  if (!selectedBinderId.value) return;
  auditing.value = true;
  errorMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/audit`);
    if (!res.ok) throw new Error(`Audit failed (${res.status})`);
    const data = await res.json();
    auditReport.value = data.audit;
    if (data.audit.passed) {
      successMessage.value = `Audit Passed: ${data.audit.coverage_percentage}% requirement coverage with provenance.`;
    } else {
      errorMessage.value = `Audit Warning: Missing requirements [${data.audit.missing_requirements?.join(", ")}]`;
    }
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    auditing.value = false;
  }
}

function downloadTextFile(filename: string, content: string) {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

async function exportGemini() {
  if (!selectedBinderId.value) return;
  errorMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/export/gemini`);
    if (!res.ok) throw new Error(`Gemini export failed (${res.status})`);
    const data = await res.json();
    downloadTextFile(`${selectedBinderId.value}_gemini_notebook.md`, data.package.content);
    successMessage.value = `Exported Gemini Notebook with ${data.package.sources_count} sources & footnotes.`;
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  }
}

function exportJupyter() {
  const binder = activeBinder.value;
  if (!binder) return;
  const notebook = {
    nbformat: 4,
    nbformat_minor: 5,
    metadata: {},
    cells: [
      { id: "brief", cell_type: "markdown", metadata: {}, source: binder.brief || "" },
      { id: "draft", cell_type: "markdown", metadata: {}, source: binder.draft || "" },
    ],
  };
  downloadTextFile(`${selectedBinderId.value}.ipynb`, JSON.stringify(notebook, null, 2));
}

async function exportObsidian() {
  if (!selectedBinderId.value) return;
  errorMessage.value = "";
  try {
    const res = await fetch(`/api/binder/${encodeURIComponent(selectedBinderId.value)}/export/obsidian`);
    if (!res.ok) throw new Error(`Obsidian export failed (${res.status})`);
    const data = await res.json();
    downloadTextFile(`${selectedBinderId.value}_Index.md`, data.content);
    successMessage.value = `Generated Obsidian index with [[WikiLinks]] (${data.index_path}).`;
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  }
}

async function loadElementCatalog() {
  try {
    const res = await fetch("/api/dispatch/catalog");
    if (!res.ok) return;
    const data = await res.json();
    catalogBobs.value = data.bobs || [];
  } catch (e) {
    // Non-critical background catalog load
  }
}

async function loadBinderDispatches() {
  if (!selectedBinderId.value) {
    binderDispatches.value = [];
    return;
  }
  try {
    const res = await fetch(`/api/dispatch/by-binder/${encodeURIComponent(selectedBinderId.value)}`);
    if (!res.ok) return;
    const data = await res.json();
    binderDispatches.value = data.dispatches || [];
  } catch (e) {
    // Non-critical background load
  }
}

async function createBinderDispatch() {
  if (!dispatchForm.value.title.trim() || !selectedBinderId.value) return;
  creatingDispatch.value = true;
  errorMessage.value = "";
  try {
    const payload = {
      binder_id: selectedBinderId.value,
      title: dispatchForm.value.title.trim(),
      lead_text: dispatchForm.value.lead_text.trim(),
      story_markdown: dispatchForm.value.story_markdown || editableDraft.value,
      hero_gif_name: dispatchForm.value.hero_gif_name || null,
      mode_default: dispatchForm.value.mode_default,
      burn_after_read: dispatchForm.value.burn_after_read,
      expires_in_seconds: dispatchForm.value.expires_in_hours > 0 ? dispatchForm.value.expires_in_hours * 3600 : null,
    };
    const res = await fetch("/api/dispatch/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || `Dispatch creation failed (${res.status})`);
    }
    const data = await res.json();
    successMessage.value = `Invitation created: ${data.story_url}`;
    showDispatchCreator.value = false;
    dispatchForm.value = {
      title: "",
      lead_text: "",
      story_markdown: editableDraft.value,
      hero_gif_name: "",
      mode_default: "card",
      expires_in_hours: 24,
      burn_after_read: false,
    };
    await loadBinderDispatches();
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    creatingDispatch.value = false;
  }
}

async function toggleResponsesLedger(dispatchId: string) {
  if (activeResponseDispatchId.value === dispatchId) {
    activeResponseDispatchId.value = null;
    return;
  }
  activeResponseDispatchId.value = dispatchId;
  try {
    const res = await fetch(`/api/dispatch/responses/${encodeURIComponent(dispatchId)}`);
    if (!res.ok) return;
    const data = await res.json();
    responsesByDispatch.value = {
      ...responsesByDispatch.value,
      [dispatchId]: data.responses || [],
    };
  } catch (e) {
    // Non-critical
  }
}

async function generateVectorBob() {
  generatingBob.value = true;
  errorMessage.value = "";
  try {
    const res = await fetch("/api/dispatch/generate-bob", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        motif: selectedMotif.value,
        palette_id: selectedMotifPalette.value,
        steps: 4,
        delay_ms: 100,
      }),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || `BOB generation failed (${res.status})`);
    }
    const data = await res.json();
    dispatchForm.value.hero_gif_name = data.asset_name;
    // Add to catalog items if not present
    if (!catalogBobs.value.some((b: any) => b.asset_path === data.asset_name)) {
      catalogBobs.value.unshift({
        id: data.asset_name,
        name: data.asset_name,
        asset_path: data.asset_name,
        preview_url: data.asset_url,
      });
    }
    successMessage.value = `Vector BOB generated on 4×4 dot lattice: ${data.asset_name} (${data.gif_size_bytes} bytes)`;
    showMotifGenerator.value = false;
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    generatingBob.value = false;
  }
}

async function exportOffline(dispatchId: string) {
  exportingOfflineId.value = dispatchId;
  errorMessage.value = "";
  try {
    const res = await fetch(`/api/dispatch/export-offline/${encodeURIComponent(dispatchId)}`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || `Offline export failed (${res.status})`);
    }
    const data = await res.json();
    successMessage.value = `Offline bundle ready: ${data.standalone_html_path}`;
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    exportingOfflineId.value = null;
  }
}

async function handleUploadResponseFile(event: Event, dispatchId: string) {
  const target = event.target as HTMLInputElement;
  if (!target.files || target.files.length === 0) return;
  const file = target.files[0];
  try {
    const text = await file.text();
    const payload = JSON.parse(text);
    const res = await fetch("/api/dispatch/inbox/ingest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || `Ingestion failed (${res.status})`);
    }
    successMessage.value = `Offline response from ${payload.name || 'guest'} ingested peacefully into Activity Pod & ledger!`;
    await toggleResponsesLedger(dispatchId);
  } catch (e: any) {
    errorMessage.value = `Failed to ingest response file: ${e.message || e}`;
  } finally {
    target.value = "";
  }
}

async function convertRsvpToTask(dispatchId: string, rsvpIndex: number) {
  creatingTaskIndex.value = `${dispatchId}-${rsvpIndex}`;
  errorMessage.value = "";
  try {
    const res = await fetch(`/api/dispatch/${encodeURIComponent(dispatchId)}/rsvp/${rsvpIndex}/task`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        binder: activeBinder.value?.name || "Sandbox",
        sync_apple_reminders: syncToRemindersOnTaskCreation.value,
      }),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || "Failed to convert RSVP to task");
    }
    const data = await res.json();
    if (responsesByDispatch.value[dispatchId] && responsesByDispatch.value[dispatchId][rsvpIndex]) {
      responsesByDispatch.value[dispatchId][rsvpIndex].task_id = data.task_id;
    }
    successMessage.value = `Created task: ${data.task_id}${data.reminders_sync?.ok ? ' & synced to Apple Reminders' : ''}`;
  } catch (e: any) {
    errorMessage.value = e.message || String(e);
  } finally {
    creatingTaskIndex.value = null;
  }
}

onMounted(() => {
  void vaultPaths.load();
  void fetchBinders();
  void loadElementCatalog();
});
</script>

<style scoped>
.binder-toolbar {
  display: grid;
  gap: var(--usx-spacing-sm);
  padding-block-end: var(--usx-spacing-sm);
}

.binder-toolbar__title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-xs) var(--usx-spacing-sm);
}

.binder-toolbar__title h2,
.binder-toolbar__title p { margin: 0; }

.binder-toolbar__controls,
.binder-toolbar__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-xs);
  min-width: 0;
}

.binder-toolbar__controls .binder-select {
  flex: 1 1 12rem;
  min-width: 0;
  height: 32px;
  min-height: 32px;
  margin: 0;
  padding: 4px 8px;
  width: 100%;
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
  border-color: var(--usx-color-border);
}

.binder-toolbar__actions .usx-btn,
.binder-toolbar__actions :deep(.binder-actions .usx-btn) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--usx-spacing-xs);
  box-sizing: border-box;
  min-height: 32px;
  height: 32px;
  margin: 0;
  padding: 0 8px;
  white-space: nowrap;
  font-size: var(--usx-font-size-sm);
}

.binder-toolbar__actions .binder-toolbar__new {
  border: 1px solid var(--usx-color-primary);
  border-radius: var(--usx-radius-sm);
  background: color-mix(in srgb, var(--usx-color-primary) 12%, transparent);
  color: var(--usx-color-primary);
}
.binder-toolbar__actions .binder-toolbar__new:hover {
  background: color-mix(in srgb, var(--usx-color-primary) 22%, transparent);
}
.binder-toolbar__actions :deep(.u-icon) { font-size: 18px; }

.binder-toolbar__actions :deep(.binder-actions .usx-btn) {
  width: 32px;
  padding: 0;
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
  border: 1px solid var(--usx-color-border);
}

.binder-toolbar__actions :deep(.binder-actions .usx-btn:hover) {
  background: var(--usx-color-surface-variant);
}

.binder-card {
  display: grid;
  justify-items: start;
  gap: var(--usx-spacing-sm);
  min-width: 0;
  margin-block: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
}

.binder-card__toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-xs);
  width: 100%;
}

.binder-card__heading { margin-inline-end: auto; }
.binder-card h3, .binder-card p { margin: 0; }
.binder-card h3 { font-size: var(--usx-font-size-base); }
.binder-card p, .binder-card small { color: var(--usx-color-on-surface-muted); }
.binder-card .usx-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  margin: 0;
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  font-size: var(--usx-font-size-sm);
}

.binder-select.binder-select--current:focus {
  border-color: transparent;
  box-shadow: none;
  outline: 2px solid var(--usx-color-primary);
  outline-offset: -2px;
}

.notebook-binder-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow-y: auto;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.binder-select {
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  padding: 0.4rem 0.75rem;
  font-size: 0.875rem;
}

.binder-status-badge {
  display: inline-block;
  padding: 0.15rem 0.5rem;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: capitalize;
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface-muted);
}

.stages-nav {
  display: flex;
  gap: 0.5rem;
  border-bottom: 1px solid var(--usx-color-border);
  margin-bottom: 1.5rem;
  overflow-x: auto;
  padding-bottom: 0.5rem;
}

.stage-tab {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  border-radius: 6px;
  background: transparent;
  border: 1px solid transparent;
  color: var(--usx-color-on-surface-muted);
  font-size: 0.875rem;
  cursor: pointer;
  white-space: nowrap;
}

.stage-tab:hover {
  background: color-mix(in srgb, var(--usx-color-on-surface) 4%, transparent);
}

.stage-tab--active {
  background: color-mix(in srgb, var(--usx-color-info) 12%, transparent);
  border-color: color-mix(in srgb, var(--usx-color-info) 30%, transparent);
  color: var(--usx-color-info);
  font-weight: 600;
}

.stage-step {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: color-mix(in srgb, var(--usx-color-on-surface) 10%, transparent);
  font-size: 0.75rem;
}

.stage-badge {
  background: color-mix(in srgb, var(--usx-color-on-surface) 15%, transparent);
  padding: 0.1rem 0.4rem;
  border-radius: 10px;
  font-size: 0.7rem;
}

.stage-content {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
}

.stage-brief {
  padding: 0;
}

.stage-draft {
  padding: var(--usx-spacing-sm) 0 0;
}

.binder-document {
  width: 100%;
  margin: 0;
  padding: 0;
  background: transparent;
  box-shadow: none;
}

.binder-document :deep(.reading-prose) {
  max-width: 72ch;
}

.binder-document :deep(.reading-contents > summary) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: var(--usx-touch-min);
  padding-block: var(--usx-spacing-xs);
  line-height: 1.4;
}

.sources-upload-box {
  border: 2px dashed var(--usx-color-border);
  border-radius: 8px;
  padding: 2.5rem;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  text-align: center;
}

.file-input-hidden { display: none; }
.subtext { font-size: 0.75rem; color: var(--usx-color-on-surface-muted); }

.sources-ledger, .tasks-table-card, .evidence-ledger, .editions-list {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 1.25rem;
}

.source-row {
  display: flex;
  align-items: flex-start;
  gap: 0.75rem;
  padding: 0.75rem;
  border-bottom: 1px solid var(--usx-color-border);
}

.source-tag {
  background: color-mix(in srgb, var(--usx-color-info) 20%, transparent);
  color: var(--usx-color-info);
  padding: 0.2rem 0.5rem;
  border-radius: 4px;
  font-family: monospace;
  font-weight: 600;
  font-size: 0.75rem;
}

.source-info {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.85rem;
}

.source-hash, .source-path {
  font-family: monospace;
  font-size: 0.75rem;
  color: var(--usx-color-on-surface-muted);
}

.plan-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.requirements-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 1rem;
}

.req-card {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.req-card__header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.req-id {
  font-family: monospace;
  font-weight: 700;
  color: var(--usx-color-info);
  font-size: 0.85rem;
}

.req-status {
  font-size: 0.75rem;
  text-transform: uppercase;
  font-weight: 600;
}

.req-card--verified .req-status { color: var(--usx-color-success); }
.req-card--pending .req-status { color: var(--usx-color-warning); }

.task-row {
  display: flex;
  align-items: center;
  gap: 1rem;
  padding: 0.5rem 0;
  border-bottom: 1px solid var(--usx-color-border);
  font-size: 0.85rem;
}

.task-id { font-family: monospace; font-weight: 600; }
.task-title { flex: 1; }
.task-req { font-family: monospace; color: var(--usx-color-on-surface-muted); }

.draft-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  padding: 0.75rem 1rem;
  border-radius: 8px;
}

.draft-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--usx-spacing-sm);
}

.draft-actions .usx-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  margin: 0;
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
}

.draft-actions > span {
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}

.draft-textarea {
  width: 100%;
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 1rem;
  font-family: monospace;
  font-size: 0.9rem;
  line-height: 1.5;
  resize: vertical;
}

.conflict-alert {
  background: color-mix(in srgb, var(--usx-color-danger) 15%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-danger) 40%, transparent);
  color: var(--usx-color-danger);
  padding: 1rem;
  border-radius: 8px;
  display: flex;
  gap: 0.75rem;
  align-items: flex-start;
}

.evidence-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.85rem;
}

.evidence-table th, .evidence-table td {
  padding: 0.6rem;
  text-align: left;
  border-bottom: 1px solid var(--usx-color-border);
}

.acceptance-box {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 1.5rem;
}

.accept-form {
  display: flex;
  gap: 0.75rem;
  margin-top: 1rem;
}

.notes-input {
  flex: 1;
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  padding: 0.5rem 0.75rem;
}

.edition-card {
  border: 1px solid var(--usx-color-border);
  background: var(--usx-color-surface);
  border-radius: var(--usx-radius-md, 8px);
  padding: var(--usx-spacing-md);
  margin-top: var(--usx-spacing-sm);
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
}

.edition-card__header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

.edition-badge {
  background: color-mix(in srgb, var(--usx-color-success) 16%, transparent);
  color: var(--usx-color-success);
  padding: 2px 8px;
  border-radius: var(--usx-radius-sm, 4px);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-semibold);
  margin-right: var(--usx-spacing-xs);
}

.edition-link-preview {
  margin-top: var(--usx-spacing-xs);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm, 6px);
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}

.edition-link-preview__header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding-bottom: var(--usx-spacing-xs);
  border-bottom: 1px solid var(--usx-color-border);
}

.edition-link-preview__count {
  font-family: var(--usx-font-family-mono);
}

.edition-link-preview__empty {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  margin: var(--usx-spacing-xs) 0;
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}

.edition-link-preview__list {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}

.edition-link-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-xs) 0;
  font-size: var(--usx-font-size-sm);
  border-bottom: 1px dashed var(--usx-color-border);
}

.edition-link-item:last-child {
  border-bottom: none;
}

.edition-link-item__target {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  min-width: 0;
}

.edition-link-item__target code {
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-xs);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.edition-link-item__badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-medium);
  padding: 2px 8px;
  border-radius: var(--usx-radius-sm, 4px);
  white-space: nowrap;
}

.edition-link-item__badge--heading_found {
  background: color-mix(in srgb, var(--usx-color-success) 16%, transparent);
  color: var(--usx-color-success);
}

.edition-link-item__badge--outside_edition {
  background: color-mix(in srgb, var(--usx-color-secondary) 16%, transparent);
  color: var(--usx-color-on-surface-muted);
}

.edition-link-item__badge--ambiguous_heading {
  background: color-mix(in srgb, var(--usx-color-warning) 16%, transparent);
  color: var(--usx-color-warning);
}

.edition-link-item__badge--missing_heading {
  background: color-mix(in srgb, var(--usx-color-danger) 16%, transparent);
  color: var(--usx-color-danger);
}

.edition-meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-md);
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
}

.publication-receipt-card {
  background: color-mix(in srgb, var(--usx-color-success) 8%, var(--usx-color-surface));
  border: 1px solid color-mix(in srgb, var(--usx-color-success) 30%, var(--usx-color-border));
  border-radius: var(--usx-radius-md, 8px);
  padding: var(--usx-spacing-md);
  margin-top: var(--usx-spacing-md);
}

.modal-backdrop {
  position: fixed;
  inset: 0;
  background: color-mix(in srgb, var(--usx-color-scrim) 60%, transparent);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 999;
}

.modal-card {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 12px;
  width: 100%;
  max-width: 480px;
  padding: 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.modal-body {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.modal-body label {
  display: flex;
  flex-direction: column;
  font-size: 0.85rem;
  color: var(--usx-color-on-surface-muted);
  gap: 0.25rem;
}

.modal-body input, .modal-body textarea {
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  padding: 0.5rem;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}

.binder-dialog-backdrop { padding: 12px; box-sizing: border-box; }
.binder-dialog {
  box-sizing: border-box;
  width: min(100%, 27rem);
  max-height: calc(100dvh - 24px);
  overflow: auto;
  padding: var(--usx-spacing-md);
  gap: var(--usx-spacing-md);
  color: var(--usx-color-on-surface);
  background: var(--usx-color-surface);
  border-color: var(--usx-color-border);
  border-radius: var(--usx-radius-md);
}
.binder-dialog h3, .binder-dialog p { margin: 0; }
.binder-dialog .modal-header,
.binder-dialog .modal-footer {
  gap: var(--usx-spacing-sm);
}
.binder-dialog .modal-footer { flex-wrap: wrap; }
.binder-dialog .modal-body label { color: var(--usx-color-on-surface-muted); }
.binder-dialog .modal-body :is(input, textarea) {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  padding: 8px;
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface);
  border-color: var(--usx-color-border);
}
.binder-dialog :is(.modal-footer button, .binder-dialog__close) {
  margin: 0;
  min-height: 36px;
  padding: 4px 12px;
}
.binder-dialog .binder-dialog__close { padding-inline: 8px; background: transparent; }
.binder-dialog [role="alert"] { color: var(--usx-color-danger); }

.wf-zen-primary {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  background: var(--usx-color-info);
  color: var(--usx-color-background);
  border: none;
  border-radius: 6px;
  padding: 0.5rem 0.85rem;
  font-weight: 600;
  cursor: pointer;
}

.wf-zen-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.wf-zen-secondary {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  background: transparent;
  color: var(--usx-color-on-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  padding: 0.5rem 0.85rem;
  cursor: pointer;
}

.wf-loading, .wf-error, .wf-success {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.75rem 1rem;
  border-radius: 6px;
  font-size: 0.875rem;
  margin-bottom: 1rem;
}

.wf-loading { background: color-mix(in srgb, var(--usx-color-info) 10%, transparent); color: var(--usx-color-info); }
.wf-error { background: color-mix(in srgb, var(--usx-color-danger) 10%, transparent); color: var(--usx-color-danger); }
.wf-success { background: color-mix(in srgb, var(--usx-color-success) 10%, transparent); color: var(--usx-color-success); }
.empty-hint { color: var(--usx-color-on-surface-muted); font-size: 0.85rem; font-style: italic; padding: 1rem 0; }

/* Zen Lite Toolbar & Editor Styles */
.zen-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.75rem;
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  padding: 0.75rem 1rem;
  border-radius: 8px;
}

.zen-typography-toggles {
  display: inline-flex;
  border-radius: 6px;
  background: color-mix(in srgb, var(--usx-color-scrim) 25%, transparent);
  padding: 2px;
  gap: 2px;
}

.zen-pill {
  border: none;
  background: transparent;
  color: var(--usx-color-on-surface-muted);
  padding: 0.25rem 0.6rem;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}

.zen-pill:hover {
  color: var(--usx-color-on-surface);
}

.zen-pill--active {
  background: var(--usx-color-info);
  color: var(--usx-color-background);
  font-weight: 600;
}

.zen-stats {
  font-size: 0.8rem;
  color: var(--usx-color-on-surface-muted);
}

.zen-citation-chips {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-wrap: wrap;
}

.citation-hint {
  font-size: 0.75rem;
  color: var(--usx-color-on-surface-muted);
}

.citation-chip-btn {
  background: color-mix(in srgb, var(--usx-color-info) 15%, transparent);
  color: var(--usx-color-info);
  border: 1px solid color-mix(in srgb, var(--usx-color-info) 30%, transparent);
  border-radius: 4px;
  padding: 0.15rem 0.45rem;
  font-family: monospace;
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.15s ease;
}

.citation-chip-btn:hover {
  background: color-mix(in srgb, var(--usx-color-info) 30%, transparent);
}

.audit-banner {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  font-size: 0.85rem;
}

.audit-banner--passed {
  background: color-mix(in srgb, var(--usx-color-success) 15%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-success) 40%, transparent);
  color: var(--usx-color-success);
}

.audit-banner--warn {
  background: color-mix(in srgb, var(--usx-color-warning) 15%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-warning) 40%, transparent);
  color: var(--usx-color-warning);
}

.draft-editor-container {
  display: flex;
  justify-content: center;
  width: 100%;
}

.draft-textarea--serif {
  font-family: "Georgia", "Cambria", "Times New Roman", serif;
  font-size: 1.05rem;
  line-height: 1.7;
  max-width: 72ch;
}

.draft-textarea--sans {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 1rem;
  line-height: 1.6;
  max-width: 72ch;
}

.draft-textarea--mono {
  font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
  font-size: 0.9rem;
  line-height: 1.5;
  max-width: 80ch;
}

/* Decisions Log Styles */
.decisions-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.decisions-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 1rem;
}

.decision-card {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.decision-card__header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.decision-id {
  font-family: monospace;
  font-weight: 700;
  color: var(--usx-color-info);
  font-size: 0.8rem;
}

.decision-status {
  font-size: 0.7rem;
  text-transform: uppercase;
  font-weight: 600;
  padding: 0.1rem 0.4rem;
  border-radius: 4px;
}

.decision-status--accepted {
  background: color-mix(in srgb, var(--usx-color-success) 20%, transparent);
  color: var(--usx-color-success);
}

.decision-status--rejected {
  background: color-mix(in srgb, var(--usx-color-danger) 20%, transparent);
  color: var(--usx-color-danger);
}

.decision-status--superseded {
  background: color-mix(in srgb, var(--usx-color-on-surface-muted) 20%, transparent);
  color: var(--usx-color-on-surface-muted);
}

.decision-rationale {
  font-size: 0.85rem;
  color: var(--usx-color-on-surface-muted);
  line-height: 1.4;
}

.decision-time {
  font-size: 0.75rem;
  color: var(--usx-color-on-surface-muted);
}

/* Universal Export Bridges Styles */
.universal-exports-card {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 1.25rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.universal-exports-card__header {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.universal-exports-card__header h4 {
  margin: 0;
  font-size: 1rem;
}

.universal-exports-card__header p {
  margin: 0.2rem 0 0;
  font-size: 0.8rem;
  color: var(--usx-color-on-surface-muted);
}

.export-actions {
  display: flex;
  gap: 0.75rem;
  flex-wrap: wrap;
}

/* Sovereign Dispatch Studio Styles */
.dispatch-studio-card {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 1.25rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.dispatch-studio-card__header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.dispatch-studio-title {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.dispatch-studio-title h4 {
  margin: 0;
  font-size: 1rem;
  color: var(--usx-color-on-surface);
}

.dispatch-studio-title p {
  margin: 0.2rem 0 0;
  font-size: 0.8rem;
  color: var(--usx-color-on-surface-muted);
}

.dispatch-form {
  background: color-mix(in srgb, var(--usx-color-scrim) 60%, transparent);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  padding: 1rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.dispatch-form__grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1rem;
}

@media (max-width: 768px) {
  .dispatch-form__grid {
    grid-template-columns: 1fr;
  }
}

.dispatch-form__col {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.dispatch-form__col label {
  font-size: 0.8rem;
  color: var(--usx-color-on-surface-muted);
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.dispatch-form__col input[type="text"],
.dispatch-form__col select {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 4px;
  padding: 0.5rem 0.75rem;
  color: var(--usx-color-on-surface);
  font-size: 0.875rem;
}

.form-row {
  display: flex;
  gap: 0.75rem;
}

.form-row > * {
  flex: 1;
}

.checkbox-label {
  display: flex !important;
  flex-direction: row !important;
  align-items: center;
  gap: 0.5rem;
  cursor: pointer;
  font-size: 0.8rem;
  color: var(--usx-color-on-surface-muted);
  margin-top: 0.25rem;
}

.bob-picker {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(80px, 1fr));
  gap: 0.5rem;
  max-height: 180px;
  overflow-y: auto;
  padding: 0.5rem;
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
}

.bob-option {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.25rem;
  padding: 0.4rem;
  border-radius: 4px;
  cursor: pointer;
  border: 1px solid transparent;
  background: color-mix(in srgb, var(--usx-color-on-surface) 3%, transparent);
  transition: all 0.15s ease;
}

.bob-option:hover {
  background: color-mix(in srgb, var(--usx-color-on-surface) 8%, transparent);
  border-color: color-mix(in srgb, var(--usx-color-info) 40%, transparent);
}

.bob-option--selected {
  border-color: var(--usx-color-info);
  background: color-mix(in srgb, var(--usx-color-info) 15%, transparent);
}

.bob-thumb {
  width: 48px;
  height: 48px;
  object-fit: contain;
  image-rendering: pixelated;
}

.bob-placeholder {
  width: 48px;
  height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.75rem;
  color: var(--usx-color-on-surface-muted);
  background: color-mix(in srgb, var(--usx-color-scrim) 30%, transparent);
  border-radius: 4px;
}

.bob-label {
  font-size: 0.7rem;
  text-align: center;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 72px;
  color: var(--usx-color-on-surface-muted);
}

.dispatch-content-field {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.dispatch-content-field .field-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.dispatch-content-field label {
  font-size: 0.8rem;
  color: var(--usx-color-on-surface-muted);
}

.dispatch-textarea {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 4px;
  padding: 0.6rem;
  color: var(--usx-color-on-surface);
  font-family: monospace;
  font-size: 0.85rem;
  line-height: 1.4;
  resize: vertical;
}

.dispatch-actions {
  display: flex;
  justify-content: flex-end;
}

.binder-dispatches-list {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  margin-top: 0.5rem;
}

.dispatches-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.dispatches-header h5 {
  margin: 0;
  font-size: 0.9rem;
  color: var(--usx-color-on-surface);
}

.dispatch-item-card {
  background: color-mix(in srgb, var(--usx-color-scrim) 40%, transparent);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  padding: 0.75rem 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.dispatch-item-main {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.dispatch-item-info {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.dispatch-item-title-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.95rem;
}

.dispatch-mode-tag, .dispatch-burn-tag, .dispatch-expired-tag {
  font-size: 0.7rem;
  padding: 0.1rem 0.35rem;
  border-radius: 3px;
  text-transform: uppercase;
}

.dispatch-mode-tag {
  background: color-mix(in srgb, var(--usx-color-info) 15%, transparent);
  color: var(--usx-color-info);
}

.dispatch-burn-tag {
  background: color-mix(in srgb, var(--usx-color-danger) 15%, transparent);
  color: var(--usx-color-danger);
}

.dispatch-expired-tag {
  background: color-mix(in srgb, var(--usx-color-on-surface-muted) 15%, transparent);
  color: var(--usx-color-on-surface-muted);
}

.dispatch-item-meta {
  display: flex;
  gap: 0.75rem;
  font-size: 0.75rem;
  color: var(--usx-color-on-surface-muted);
}

.dispatch-item-meta code {
  color: var(--usx-color-info);
}

.dispatch-item-actions {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  flex-wrap: wrap;
}

.dispatch-item-actions .action-btn {
  font-size: 0.8rem;
  padding: 0.35rem 0.65rem;
  text-decoration: none;
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
}

.responses-ledger {
  border-top: 1px solid var(--usx-color-border);
  padding-top: 0.75rem;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.responses-ledger h6 {
  margin: 0;
  font-size: 0.85rem;
  color: var(--usx-color-on-surface-muted);
}

.responses-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8rem;
}

.responses-table th, .responses-table td {
  padding: 0.4rem 0.6rem;
  text-align: left;
  border-bottom: 1px solid color-mix(in srgb, var(--usx-color-scrim) 50%, transparent);
}

.responses-table th {
  color: var(--usx-color-on-surface-muted);
  font-weight: 600;
  font-size: 0.75rem;
  text-transform: uppercase;
}

.status-pill {
  font-size: 0.7rem;
  padding: 0.1rem 0.4rem;
  border-radius: 3px;
  font-weight: 600;
  text-transform: uppercase;
}

.status-accepted, .status-yes, .status-attending {
  background: color-mix(in srgb, var(--usx-color-success) 20%, transparent);
  color: var(--usx-color-success);
}

.status-declined, .status-no {
  background: color-mix(in srgb, var(--usx-color-danger) 20%, transparent);
  color: var(--usx-color-danger);
}

.status-maybe, .status-received {
  background: color-mix(in srgb, var(--usx-color-info) 20%, transparent);
  color: var(--usx-color-info);
}

.answers-summary {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
}

.answer-item {
  font-size: 0.75rem;
}

.answer-item code {
  color: var(--usx-color-on-surface-muted);
}

.time-col {
  color: var(--usx-color-on-surface-muted);
  font-size: 0.75rem;
  white-space: nowrap;
}

.ledger-header-actions {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.sync-reminders-checkbox {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  font-size: 0.75rem;
  color: var(--usx-color-on-surface-muted);
  cursor: pointer;
  user-select: none;
}

.sync-reminders-checkbox input {
  cursor: pointer;
  accent-color: var(--usx-color-info);
}

.action-col {
  white-space: nowrap;
}

.task-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  font-size: 0.75rem;
  color: var(--usx-color-success);
  background: color-mix(in srgb, var(--usx-color-success) 15%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-success) 30%, transparent);
  padding: 0.15rem 0.45rem;
  border-radius: 4px;
}

.create-task-btn {
  font-size: 0.75rem;
  padding: 0.2rem 0.5rem;
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
}

.dispatch-header-actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.bob-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.35rem;
}

.motif-toggle-btn {
  font-size: 0.75rem;
  padding: 0.15rem 0.4rem;
}

.motif-generator-box {
  background: color-mix(in srgb, var(--usx-color-primary) 6%, transparent);
  border: 1px solid var(--border, var(--usx-color-border));
  border-radius: 6px;
  padding: 0.75rem;
  margin-bottom: 0.75rem;
}

.motif-box-title {
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--accent, var(--usx-color-primary));
  display: block;
  margin-bottom: 0.5rem;
}

.motif-gen-btn {
  margin-top: 0.5rem;
  width: 100%;
}

.ledger-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.75rem;
}

.ingest-file-btn {
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  font-size: 0.75rem;
  padding: 0.2rem 0.5rem;
  border-radius: 4px;
  border: 1px dashed var(--border, var(--usx-color-border));
}

.ingest-file-btn:hover {
  border-color: var(--accent, var(--usx-color-primary));
  color: var(--accent, var(--usx-color-primary));
}

/* ── Binder Task View (List/Kanban) ───────────────────────────── */

.binder-card__toolbar .wf-segmented-group {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  background: var(--usx-color-surface-variant);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  gap: 2px;
}

.binder-card__toolbar .wf-segmented-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: 0.25rem 0.6rem;
  font-size: var(--usx-font-size-xs);
  font-weight: 500;
  border: none;
  border-radius: var(--usx-radius-sm);
  background: transparent;
  color: var(--usx-color-on-surface-muted);
  cursor: pointer;
  transition: all 0.15s ease;
}

.binder-card__toolbar .wf-segmented-btn:hover {
  color: var(--usx-color-on-surface);
  background: color-mix(in srgb, var(--usx-color-surface) 60%, transparent);
}

.binder-card__toolbar .wf-segmented-btn--active {
  background: var(--usx-color-surface);
  color: var(--usx-color-primary);
  font-weight: 600;
  box-shadow: 0 1px 2px color-mix(in srgb, var(--usx-color-scrim) 8%, transparent);
}

.binder-task-list {
  container-type: inline-size;
}

.binder-task-group {
  min-height: 4rem;
  border-top: 1px solid var(--usx-color-border);
  padding: var(--usx-spacing-sm);
}

.binder-task-group h4 {
  font-size: var(--usx-font-size-base);
}

.binder-task-row {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  min-height: 3.25rem;
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  cursor: pointer;
}

.binder-task-row:last-child {
  border-bottom: none;
}

.binder-task-row:hover {
  background: color-mix(in srgb, var(--usx-color-primary) 5%, transparent);
}

.binder-task-row--selected {
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
}

.binder-task-main {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  flex: 1;
  min-width: 0;
}

.binder-task-copy {
  text-align: left;
  overflow-wrap: anywhere;
}

.binder-task-copy strong {
  font-size: var(--usx-font-size-sm);
  line-height: var(--usx-line-height-tight);
}

.binder-task-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--usx-spacing-xs);
  min-width: 0;
}

.binder-task-controls select {
  width: auto;
  max-width: min(10rem, 100%);
}

.binder-kanban-board {
  --kanban-col-min: calc(var(--usx-touch-min) * 5.5);
  display: grid;
  grid-template-columns: repeat(
    auto-fit,
    minmax(min(100%, var(--kanban-col-min)), 1fr)
  );
  gap: var(--usx-spacing-md);
  align-items: start;
  min-width: 0;
}

.binder-kanban-column {
  background: transparent;
  border-radius: 0;
  border: 0;
  border-top: var(--usx-border-width) solid var(--usx-color-border);
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: calc(var(--usx-touch-min) * 5);
}

.binder-kanban-column-header {
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  font-weight: var(--usx-font-weight-semibold);
  font-size: var(--usx-font-size-sm);
  border-top-style: solid;
  border-top-width: calc(
    var(--usx-border-width) + var(--usx-border-width-thick)
  );
}

.binder-kanban-column-label {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.binder-kanban-column-header--completed {
  border-top-color: var(--usx-color-success);
}
.binder-kanban-column-header--in-progress {
  border-top-color: var(--usx-color-primary);
}
.binder-kanban-column-header--review {
  border-top-color: var(--usx-color-warning);
}
.binder-kanban-column-header--blocked {
  border-top-color: var(--usx-color-danger);
}
.binder-kanban-column-header--todo {
  border-top-color: var(--usx-color-on-surface-muted);
}

.binder-kanban-cards {
  flex: 1;
  padding: var(--usx-spacing-sm) var(--usx-spacing-md) var(--usx-spacing-md);
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
  min-width: 0;
}

.binder-kanban-empty {
  padding: var(--usx-spacing-lg);
  text-align: center;
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
  font-style: italic;
}

.binder-kanban-card {
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  background: var(--usx-color-surface);
  border-radius: var(--usx-radius-sm);
  border: var(--usx-border-width) solid var(--usx-color-border);
  cursor: pointer;
  min-width: 0;
  transition:
    background var(--usx-transition-fast),
    border-color var(--usx-transition-fast),
    box-shadow var(--usx-transition-fast),
    transform var(--usx-transition-fast);
}

.binder-kanban-card:hover {
  background: color-mix(in srgb, var(--usx-color-primary) 5%, transparent);
}

.binder-kanban-card--selected {
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
}

.binder-kanban-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
}

.binder-kanban-card-title.usx-btn {
  min-width: 0;
  min-height: var(--usx-touch-min-sm);
  justify-content: flex-start;
  padding: 0;
  text-align: start;
  white-space: normal;
  background: transparent;
  border-color: transparent;
  color: var(--usx-color-on-surface);
  font-weight: var(--usx-font-weight-semibold);
  font-size: var(--usx-font-size-sm);
  line-height: var(--usx-line-height-tight);
  overflow-wrap: anywhere;
}

.binder-kanban-card-next {
  margin: 0;
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
  overflow-wrap: anywhere;
}

.binder-kanban-card-pills {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  flex-wrap: wrap;
  margin-top: var(--usx-spacing-xs);
}

.binder-kanban-card-status {
  max-width: 100%;
  min-height: var(--usx-touch-min);
  margin-top: var(--usx-spacing-xs);
}

</style>
