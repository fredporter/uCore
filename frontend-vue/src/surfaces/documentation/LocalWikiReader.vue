<template>
  <div ref="readerRoot" class="local-wiki-reader" :class="{ 'local-wiki-reader--zen': zenMode }">
    <!-- Top Reader Header / Toolbar -->
    <header class="wiki-toolbar" role="toolbar" aria-label="Knowledge reader">
      <div class="wiki-toolbar__left">
        <button
          type="button"
          class="usx-btn wiki-btn wiki-btn--icon"
          :title="zenMode ? 'Exit full screen' : 'Full screen'"
          @click="zenMode = !zenMode"
        >
          <UIcon :name="zenMode ? 'fullscreen_exit' : 'fit_screen'" />
          <span class="wiki-btn__text">{{ zenMode ? 'Exit full screen' : 'Full screen' }}</span>
        </button>


        <button v-if="activePath" type="button" class="usx-btn wiki-btn"
          aria-label="Global Knowledge library index" title="Global Knowledge library index"
          @click="openLibraryIndex">
          <UIcon name="local_library" aria-hidden="true" />
          <span class="wiki-btn__text">Library index</span>
        </button>
      </div>

      <nav v-if="activePath" class="wiki-reading-nav" aria-label="Reading sequence">
        <button class="usx-btn" aria-label="Previous article" :disabled="readingPosition <= 0 || loadingContent" @click="navigateArticle(-1)"><UIcon name="chevron_left" /></button>
        <span v-if="readingPosition >= 0">{{ readingPosition + 1 }} of {{ readingSequence.length }}</span>
        <button class="usx-btn" aria-label="Next article" :disabled="readingPosition < 0 || readingPosition >= readingSequence.length - 1 || loadingContent" @click="navigateArticle(1)"><UIcon name="chevron_right" /></button>
      </nav>
      <div class="wiki-toolbar__center">
        <div v-if="activeTitle" class="wiki-meta">
          <span class="wiki-meta__title">{{ activeTitle }}</span>
          <span v-if="estimatedMinutes" class="wiki-meta__reading-time">
            <UIcon name="schedule" size="xs" /> {{ estimatedMinutes }} min read ({{ wordCount }} words)
          </span>
        </div>
      </div>

      <div class="wiki-toolbar__right">
        <button v-if="activePath" class="usx-btn wiki-btn" :aria-pressed="showProperties" aria-label="Document properties" title="Show or hide document properties" @click="showProperties=!showProperties"><UIcon name="label" /></button>
        <button v-if="headings.length>2" class="usx-btn wiki-btn" :aria-pressed="showContents" aria-label="Table of contents" title="Show or hide table of contents" @click="showContents=!showContents"><UIcon name="format_list_bulleted" /></button>
        <details v-if="activeOverlay && activeOverlay.effective_layer !== null" class="wiki-reader-actions"><summary class="usx-btn" aria-label="Document actions" title="Document actions"><UIcon name="more_horiz" /></summary><div class="wiki-reader-actions__menu">          <button v-if="!settings.advancedView && activeOverlay?.effective_layer === 0" class="usx-btn" :disabled="customizingOverlay" @click="customizeInVault">Save a personal copy</button>
          <!-- Knowledge Federation Action Strip -->
          <div v-if="settings.advancedView && activeOverlay && activeOverlay.effective_layer !== null" class="wiki-federation-toolbar">
            <div class="wiki-fed-actions">
              <!-- Compare vs Canon (if diff available) -->
              <button
                v-if="activeOverlay.canon_exists && activeOverlay.has_diff"
                type="button"
                class="usx-btn wiki-btn wiki-btn--xs wiki-btn--diff"
                title="View unified diff against canonical Layer 0"
                @click="openDiffModal"
              >
                <UIcon name="difference" size="xs" />
                <span>Compare vs Canon</span>
                <span class="wiki-fed-diff-stats">
                  +{{ activeOverlay.diff_stats?.additions || 0 }} -{{ activeOverlay.diff_stats?.deletions || 0 }}
                </span>
              </button>

              <!-- Toggle Canon baseline view -->
              <button
                v-if="activeOverlay.is_overlaid && activeOverlay.canon_exists"
                type="button"
                class="usx-btn wiki-btn wiki-btn--xs"
                :class="{ 'wiki-btn--active': showingCanonOnly }"
                title="Toggle between personal overlay and canonical baseline"
                @click="toggleCanonOnly"
              >
                <UIcon :name="showingCanonOnly ? 'visibility_off' : 'visibility'" size="xs" />
                <span>{{ showingCanonOnly ? 'Showing Canon Baseline' : 'Show Canon Baseline' }}</span>
              </button>

              <!-- Revert to Canon (Layer 2) -->
              <button
                v-if="activeOverlay.effective_layer === 2 && activeOverlay.canon_exists"
                type="button"
                class="usx-btn wiki-btn wiki-btn--xs wiki-btn--revert"
                :disabled="revertingOverlay"
                title="Revert personal overlay and restore pristine canonical baseline"
                @click="confirmRevertToCanon"
              >
                <UIcon name="undo" size="xs" />
                <span>{{ revertingOverlay ? 'Reverting...' : 'Revert to Canon' }}</span>
              </button>

              <!-- Customize in Vault (Layer 0 or 1) -->
              <button
                v-if="activeOverlay.effective_layer !== 2"
                type="button"
                class="usx-btn wiki-btn wiki-btn--xs wiki-btn--fork"
                title="Create a personal copy"
                :disabled="customizingOverlay"
                @click="customizeInVault"
              >
                <UIcon name="edit_note" size="xs" />
                <span>{{ customizingOverlay ? 'Forking...' : 'Customize in Vault' }}</span>
              </button>

              <!-- Export Submission Package (Layer 2) -->
              <button
                v-if="activeOverlay.effective_layer === 2"
                type="button"
                class="usx-btn wiki-btn wiki-btn--xs wiki-btn--export"
                title="Bundle personal changes into cryptographic submission package"
                @click="openSubmissionModal"
              >
                <UIcon name="send" size="xs" />
                <span>Export Submission</span>
              </button>
            </div>

            <div class="wiki-fed-status-link">
              <button
                type="button"
                class="usx-btn wiki-btn wiki-btn--xs wiki-btn--ghost"
                title="Open Federation Layer Overview"
                @click="openFederationOverviewModal"
              >
                <UIcon name="info" size="xs" />
                <span>Layer Info</span>
              </button>
            </div>
          </div>

</div></details>

        <button
          type="button"
          class="usx-btn wiki-search-trigger"
          title="Search knowledge (⌘K)"
          @click="openSearchModal"
        >
          <UIcon name="search" size="xs" />
          <span class="wiki-search-trigger__text">Search knowledge…</span>
          <kbd class="wiki-kbd">⌘K</kbd>
        </button>

        <button
          type="button"
          class="usx-btn wiki-btn wiki-btn--icon"
          v-if="settings.advancedView"
          title="Knowledge sharing and review"
          @click="openFederationOverviewModal"
        >
          <UIcon name="hub" />
          <span class="wiki-btn__text">Federation</span>
        </button>

        <button
          type="button"
          class="usx-btn wiki-btn wiki-btn--icon"
          title="Refresh library"
          aria-label="Refresh library"
          :disabled="loadingTree"
          @click="loadTree"
        >
          <UIcon :name="loadingTree ? 'sync' : 'refresh'" />
        </button>
      </div>
    </header>

    <div class="wiki-body">
      <nav class="wiki-sidebar" aria-label="Knowledge navigation">
        <button type="button" class="usx-btn wiki-sidebar__home" @click="openLibraryIndex">
          Global Knowledge
        </button>
        <ul>
          <li v-for="topic in libraryTopics" :key="topic.item.path">
            <RouterLink :to="topicLocation(topic)" :aria-current="activeTopic?.item.path === topic.item.path ? 'true' : undefined">
              {{ topic.item.name }}
            </RouterLink>
          </li>
        </ul>
        <button v-if="!zenMode" type="button" class="usx-btn wiki-index-browse" @click="browseFiles">
          <UIcon name="folder_open" aria-hidden="true" /> Browse files
        </button>
      </nav>
      <!-- Main Article Reader -->
      <main class="wiki-content">
        <div v-if="loadingContent" class="wiki-loading-content">
          <UIcon name="sync" /> Loading document…
        </div>

        <section v-else-if="!activePath" class="wiki-library-index" aria-labelledby="wiki-library-title">
          <h1 id="wiki-library-title" ref="libraryTitle" tabindex="-1">{{ selectedTopic?.item.name || "Global Knowledge" }}</h1>
          <p v-if="loadingTree" role="status">Loading library…</p>
          <p v-else-if="treeError" role="alert">{{ treeError }}</p>
          <p v-else-if="!libraryEntries.length">The Global Knowledge collection is unavailable. Check the library in Public and refresh.</p>
          <template v-else>
            <template v-if="selectedTopic">
              <p v-if="!selectedTopic.documents.length">This topic has no documents yet.</p>
              <ul v-else class="wiki-index-topics">
                <li v-for="document in selectedTopic.documents" :key="document.path">
                  <RouterLink :to="articleLocation(document.source, document.path)">{{ document.title || document.name }}</RouterLink>
                </li>
              </ul>
            </template>
            <template v-else>
              <h2>Topics</h2>
              <ul class="wiki-index-topics">
                <li v-for="topic in libraryTopics" :key="topic.item.path">
                  <RouterLink :to="topicLocation(topic)">{{ topic.item.name }}</RouterLink>
                </li>
              </ul>
            </template>
          </template>
        </section>

        <article v-else class="wiki-article">
          <div class="wiki-document-heading">
            <h1 tabindex="0">{{ readingTitle }}</h1>
            <button v-if="documentLoaded && activePath.toLowerCase().endsWith('.md')" type="button"
              class="usx-btn wiki-btn" aria-label="Open in Editor" title="Open in Editor"
              @click="openInEditor"><UIcon name="edit_note" aria-hidden="true" /></button>
          </div>
          <div v-if="readingPills.length" class="wiki-article__tags" aria-label="Document metadata">
            <span v-for="pill in readingPills" :key="pill" class="wiki-chip">{{ pill }}</span>
          </div>
          <!-- Article Breadcrumb & Provenance Banner -->
          <div class="wiki-article__header">
            <div class="wiki-breadcrumb">
              <span class="wiki-breadcrumb__source">{{ sourceLabel(activeSource) }}</span>
              <span class="wiki-breadcrumb__sep">/</span>
              <span class="wiki-breadcrumb__path">{{ activePath }}</span>
            </div>
            <div class="wiki-article__tags">
              <span
                v-if="activeOverlay && activeOverlay.effective_layer !== null"
                class="wiki-chip"
                :class="layerChipClass(activeOverlay.effective_layer, activeOverlay.is_overlaid)"
                :title="activeOverlay.is_overlaid ? 'Overlaid with local edits' : 'Pristine base'"
              >
                <UIcon :name="layerIcon(activeOverlay.effective_layer)" size="xs" />
                {{ layerBadgeLabel(activeOverlay.effective_layer, activeOverlay.is_overlaid) }}
              </span>
              <span class="wiki-chip wiki-chip--offline">
                <UIcon name="cloud_off" size="xs" /> 100% Offline
              </span>
            </div>
          </div>

          <DocumentProperties v-if="showProperties" :frontmatter="readingDocument.frontmatter" />
          <!-- Auto-generated Table of Contents -->
          <div v-if="showContents && headings.length > 2" class="wiki-toc">
            <div class="wiki-toc__title">
              <UIcon name="list" size="xs" /> Table of Contents
            </div>
            <ul class="wiki-toc__list">
              <li
                v-for="h in headings"
                :key="h.id"
                class="wiki-toc__item"
                :class="`wiki-toc__item--l${h.level}`"
              >
                <a :href="`#${h.id}`" @click.prevent="scrollToHeading(h.id)">{{ h.text }}</a>
              </li>
            </ul>
          </div>

          <!-- Rendered HTML Document Body -->
          <div
            ref="wikiProseRef"
            class="wiki-prose prose-measure"
            v-html="renderedHtml"
            @click="handleProseClick"
          />
        </article>
      </main>
    </div>

    <!-- Offline Search Modal (Cmd+K) -->
    <div v-if="showSearchModal" class="wiki-modal-backdrop" @click.self="closeSearchModal">
      <div class="wiki-search-modal" role="dialog" aria-label="Search knowledge">
        <header class="wiki-search-modal__header">
          <UIcon name="search" class="wiki-search-modal__icon" />
          <input
            ref="searchInputRef"
            v-model="searchQuery"
            type="text"
            placeholder="Search all local vaults, manuals, and datasets..."
            class="wiki-search-modal__input"
            @keydown.down.prevent="navigateResults(1)"
            @keydown.up.prevent="navigateResults(-1)"
            @keydown.enter.prevent="selectCurrentResult"
            @keydown.esc="closeSearchModal"
          />
          <button
            v-if="searchQuery"
            type="button"
            class="wiki-search-clear"
            @click="searchQuery = ''; searchResults = []"
          >
            <UIcon name="close" size="xs" />
          </button>
          <kbd class="wiki-kbd">ESC</kbd>
        </header>

        <!-- Zone filter pills -->
        <div class="wiki-search-modal__filters">
          <button
            type="button"
            class="wiki-filter-pill"
            :class="{ 'wiki-filter-pill--active': searchZone === 'all' }"
            @click="setSearchZone('all')"
          >
            All Zones
          </button>
          <button
            type="button"
            class="wiki-filter-pill"
            :class="{ 'wiki-filter-pill--active': searchZone === 'personal' }"
            @click="setSearchZone('personal')"
          >
            Personal (~/Vault)
          </button>
          <button
            type="button"
            class="wiki-filter-pill"
            :class="{ 'wiki-filter-pill--active': searchZone === 'public' }"
            @click="setSearchZone('public')"
          >
            Public Canon (~/Public)
          </button>
          <button
            type="button"
            class="wiki-filter-pill"
            :class="{ 'wiki-filter-pill--active': searchZone === 'manuals' }"
            @click="setSearchZone('manuals')"
          >
            Curriculum & Manuals
          </button>
          <button
            type="button"
            class="wiki-filter-pill"
            :class="{ 'wiki-filter-pill--active': searchZone === 'shared' }"
            @click="setSearchZone('shared')"
          >
            Shared (~/Shared)
          </button>
        </div>

        <!-- Results list -->
        <div class="wiki-search-modal__results">
          <div v-if="searching" class="wiki-search-loading">
            <UIcon name="sync" /> Searching local FTS index...
          </div>
          <div v-else-if="searchError" class="wiki-search-empty" role="alert">{{ searchError }}</div>
          <div v-else-if="searchQuery && searchResults.length === 0" class="wiki-search-empty">
            <UIcon name="search_off" :size="32" />
            <p>No matches found for "<strong>{{ searchQuery }}</strong>"</p>
            <span class="subtext">Search covers ~/Vault, ~/Shared, ~/Public, offline datasets, and manuals.</span>
          </div>
          <div v-else-if="!searchQuery" class="wiki-search-hint">
            <p>Type to search offline articles, canonical datasets (world parameters, coordinates), USX design tokens, and manuals.</p>
            <div class="wiki-search-quick-tags">
              <span class="subtext">Try searching:</span>
              <button type="button" class="quick-tag" @click="runQuickSearch('world parameters')">world parameters</button>
              <button type="button" class="quick-tag" @click="runQuickSearch('BBC BASIC')">BBC BASIC</button>
              <button type="button" class="quick-tag" @click="runQuickSearch('USX tokens')">USX tokens</button>
              <button type="button" class="quick-tag" @click="runQuickSearch('hardware revival')">hardware revival</button>
            </div>
          </div>
          <ul v-else class="wiki-results-list">
            <li
              v-for="(item, idx) in searchResults"
              :key="item.id"
              class="wiki-result-item"
              :class="{ 'wiki-result-item--selected': selectedResultIndex === idx }"
              @mouseenter="selectedResultIndex = idx"
            >
              <button
                type="button"
                class="usx-btn usx-btn--ghost wiki-result-open"
                :disabled="!canOpenSearchResult(item)"
                @click="chooseSearchResult(item)"
              >
                <span class="wiki-result-item__top">
                  <span class="wiki-result-item__title">{{ item.title }}</span>
                  <span class="wiki-result-item__badge">{{ item.type === "file" ? "File" : item.type }} · {{ librarySourceLabels[item.source] || item.source }}</span>
                </span>
                <span class="wiki-result-item__snippet">{{ item.preview }}</span>
                <span class="wiki-result-item__meta">
                  <span class="wiki-result-item__path">{{ item.relative_path }}</span>
                  <span v-if="item.modified_at" class="wiki-result-item__date">
                    {{ new Date(item.modified_at).toLocaleDateString() }}
                  </span>
                </span>
              </button>
            </li>
          </ul>
        </div>

        <!-- Modal Footer -->
        <footer class="wiki-search-modal__footer">
          <div class="footer-left">
            <UIcon name="cloud_off" size="xs" />
            <span>{{ indexStatus }}</span>
          </div>
          <div class="footer-right">
            <span><kbd class="wiki-kbd-mini">↑</kbd><kbd class="wiki-kbd-mini">↓</kbd> Navigate</span>
            <span><kbd class="wiki-kbd-mini">↵</kbd> Open</span>
            <span><kbd class="wiki-kbd-mini">ESC</kbd> Close</span>
          </div>
        </footer>
      </div>
    </div>

    <!-- 1. Unified Diff vs Canon Modal -->
    <div v-if="showDiffModal && activeOverlay" class="wiki-modal-backdrop" @click.self="showDiffModal = false">
      <div class="wiki-fed-modal" role="dialog" aria-label="Compare vs Canon Diff">
        <header class="wiki-fed-modal__header">
          <div class="wiki-fed-modal__title-row">
            <UIcon name="difference" class="wiki-fed-modal__icon" />
            <h3 class="wiki-fed-modal__title">Diff vs Canon Baseline</h3>
            <span class="wiki-fed-diff-stats">
              +{{ activeOverlay.diff_stats?.additions || 0 }} -{{ activeOverlay.diff_stats?.deletions || 0 }}
            </span>
          </div>
          <button type="button" class="usx-btn usx-btn--ghost wiki-search-clear" aria-label="Close" @click="showDiffModal = false">
            <UIcon name="close" size="xs" />
          </button>
        </header>

        <div class="wiki-fed-modal__body">
          <div class="wiki-fed-diff-meta">
            <div><strong>Document:</strong> <code>{{ activeOverlay.rel_path }}</code></div>
            <div><strong>Baseline:</strong> Layer 0 Canon (<code>~/Public/global-knowledge</code>)</div>
            <div><strong>Active Layer:</strong> Layer {{ activeOverlay.effective_layer }} ({{ activeOverlay.effective_layer_name }})</div>
          </div>
          <div class="wiki-fed-diff-viewer">
            <div v-for="(line, idx) in formattedDiffLines" :key="idx" :class="['wiki-diff-line', line.type]">
              <span class="wiki-diff-line-num">{{ line.num }}</span>
              <span class="wiki-diff-line-content">{{ line.content }}</span>
            </div>
          </div>
        </div>

        <footer class="wiki-fed-modal__footer">
          <button type="button" class="usx-btn usx-btn--secondary wiki-btn wiki-btn--secondary" @click="showDiffModal = false">
            Close
          </button>
        </footer>
      </div>
    </div>

    <!-- 2. Export Contribution Submission Modal -->
    <div v-if="showSubmissionModal && activeOverlay" class="wiki-modal-backdrop" @click.self="showSubmissionModal = false">
      <div class="wiki-fed-modal" role="dialog" aria-label="Export Contribution Package">
        <header class="wiki-fed-modal__header">
          <div class="wiki-fed-modal__title-row">
            <UIcon name="send" class="wiki-fed-modal__icon" />
            <h3 class="wiki-fed-modal__title">Export Contribution Submission Bundle</h3>
          </div>
          <button type="button" class="usx-btn usx-btn--ghost wiki-search-clear" aria-label="Close" @click="showSubmissionModal = false">
            <UIcon name="close" size="xs" />
          </button>
        </header>

        <div class="wiki-fed-modal__body">
          <!-- Submission success -->
          <div v-if="submissionSuccess" class="wiki-submission-success">
            <div class="wiki-success-title">
              <UIcon name="check_circle" /> Submission Bundle Generated
            </div>
            <p>Cryptographic package saved plainly to disk (AGENTS.md compliant):</p>
            <code>{{ submissionSuccess.package_path }}</code>
            <div class="wiki-checksum-row">
              <span>SHA-256 Checksum:</span>
              <code>{{ submissionSuccess.diff_checksum }}</code>
            </div>
            <div class="wiki-submission-actions">
              <button type="button" class="usx-btn usx-btn--primary wiki-btn wiki-btn--primary" @click="showSubmissionModal = false">
                Done
              </button>
            </div>
          </div>

          <div v-else class="wiki-submission-form">
            <p class="wiki-fed-modal__desc">
              Export your changes for sharing or review.
            </p>

            <div class="wiki-form-group">
              <label>Target Article</label>
              <input type="text" :value="activeOverlay.rel_path" readonly class="wiki-input wiki-input--readonly" />
            </div>

            <div class="wiki-form-group">
              <label>Author / Pseudonym</label>
              <input v-model="submissionAuthor" type="text" placeholder="Your name" class="wiki-input" />
            </div>

            <div class="wiki-form-group">
              <label>Contribution Notes / Research Justification</label>
              <textarea v-model="submissionNotes" rows="3" placeholder="Describe field-tested updates or citations..." class="wiki-textarea" />
            </div>

            <!-- Preflight checklist -->
            <div class="wiki-preflight-panel">
              <div class="wiki-preflight-title">
                <UIcon name="verified_user" size="xs" />
                <span>Automated AI Preflight Linter</span>
                <span v-if="preflightResult" :class="['wiki-status-tag', preflightResult.passed ? 'tag--pass' : 'tag--fail']">
                  {{ preflightResult.passed ? 'PASSED' : 'ACTION REQUIRED' }}
                </span>
              </div>

              <div v-if="!preflightResult" class="wiki-preflight-loading">
                <UIcon name="sync" /> Running privacy & standards checks...
              </div>

              <div v-else class="wiki-preflight-checks">
                <div class="wiki-check-item" :class="{ 'check--ok': preflightResult.checks?.privacy_clean, 'check--fail': !preflightResult.checks?.privacy_clean }">
                  <UIcon :name="preflightResult.checks?.privacy_clean ? 'check' : 'error'" size="xs" />
                  <span>Privacy Leak Scanner: Zero local home paths (/Users/...)</span>
                </div>
                <div class="wiki-check-item" :class="{ 'check--ok': preflightResult.checks?.credentials_clean, 'check--fail': !preflightResult.checks?.credentials_clean }">
                  <UIcon :name="preflightResult.checks?.credentials_clean ? 'check' : 'error'" size="xs" />
                  <span>Credential Scanner: Zero API keys or tokens</span>
                </div>
                <div class="wiki-check-item" :class="{ 'check--ok': preflightResult.checks?.prose_compliant, 'check--warn': !preflightResult.checks?.prose_compliant }">
                  <UIcon :name="preflightResult.checks?.prose_compliant ? 'check' : 'warning'" size="xs" />
                  <span>Prose Standards: Sentence-case typography</span>
                </div>
                <div class="wiki-check-item" :class="{ 'check--ok': preflightResult.checks?.assets_offline, 'check--warn': !preflightResult.checks?.assets_offline }">
                  <UIcon :name="preflightResult.checks?.assets_offline ? 'check' : 'warning'" size="xs" />
                  <span>Offline First: Relative & local asset paths</span>
                </div>

                <div v-if="preflightResult.errors && preflightResult.errors.length > 0" class="wiki-preflight-errors">
                  <div v-for="(err, i) in preflightResult.errors" :key="i" class="preflight-err-msg">
                    ✗ {{ err }}
                  </div>
                </div>
              </div>
            </div>

            <footer class="wiki-fed-modal__footer">
              <button type="button" class="usx-btn usx-btn--secondary wiki-btn wiki-btn--secondary" @click="showSubmissionModal = false">
                Cancel
              </button>
              <button
                type="button"
                class="usx-btn usx-btn--primary wiki-btn wiki-btn--primary"
                :disabled="packagingSubmission || (preflightResult && !preflightResult.passed)"
                @click="submitPackage"
              >
                <UIcon :name="packagingSubmission ? 'sync' : 'send'" />
                <span>{{ packagingSubmission ? 'Packaging...' : 'Create Submission Bundle' }}</span>
              </button>
            </footer>
          </div>
        </div>
      </div>
    </div>

    <!-- 3. Knowledge Federation Overview Modal -->
    <div v-if="showFederationModal" class="wiki-modal-backdrop" @click.self="showFederationModal = false">
      <div class="wiki-fed-modal wiki-fed-modal--wide" role="dialog" aria-label="Knowledge Federation Overview">
        <header class="wiki-fed-modal__header">
          <div class="wiki-fed-modal__title-row">
            <UIcon name="hub" class="wiki-fed-modal__icon" />
            <h3 class="wiki-fed-modal__title">Knowledge layers</h3>
          </div>
          <button type="button" class="usx-btn usx-btn--ghost wiki-search-clear" aria-label="Close" @click="showFederationModal = false">
            <UIcon name="close" size="xs" />
          </button>
        </header>

        <div class="wiki-fed-modal__body">
          <div class="wiki-fed-tier-grid">
            <div class="wiki-fed-tier-card tier--personal">
              <div class="tier-card__header">
                <span class="tier-badge">Layer 2</span>
                <h4>Personal</h4>
              </div>
              <p class="tier-path"><code>~/Vault/Memory/Reference/knowledge/</code></p>
              <div class="tier-stat">
                <span class="stat-number">{{ fedSummary?.layers?.layer_2_personal?.articles_count || 0 }}</span>
                <span class="stat-label">articles</span>
              </div>
              <p class="tier-desc">Your notes and changes take precedence locally.</p>
            </div>

            <div class="wiki-fed-tier-card tier--community">
              <div class="tier-card__header">
                <span class="tier-badge">Layer 1</span>
                <h4>Community & Shared</h4>
              </div>
              <p class="tier-path"><code>~/Shared/knowledge/</code></p>
              <div class="tier-stat">
                <span class="stat-number">{{ fedSummary?.layers?.layer_1_shared?.articles_count || 0 }}</span>
                <span class="stat-label">articles</span>
              </div>
              <p class="tier-desc">Household vaults, shared team guides, peer datasets. Filter overlay.</p>
            </div>

            <div class="wiki-fed-tier-card tier--canon">
              <div class="tier-card__header">
                <span class="tier-badge">Layer 0</span>
                <h4>Base Canon</h4>
              </div>
              <p class="tier-path"><code>~/Public/global-knowledge/</code></p>
              <div class="tier-stat">
                <span class="stat-number">{{ fedSummary?.layers?.layer_0_canon?.articles_count || 0 }}</span>
                <span class="stat-label">articles</span>
              </div>
              <p class="tier-desc">Universal standards (USX, GridCore, Prose). Immutable baseline, curated by Wizard.</p>
            </div>
          </div>

          <!-- Active Overlays Section -->
          <div class="wiki-fed-section">
            <h4 class="wiki-fed-section-title">
              Active Overlays ({{ fedOverlays.length }})
            </h4>
            <div v-if="fedOverlays.length === 0" class="wiki-fed-empty">
              No active personal or shared overlays. All articles currently resolve to pristine Layer 0 canon.
            </div>
            <div v-else class="wiki-fed-table-wrapper">
              <table class="wiki-fed-table">
                <thead>
                  <tr>
                    <th>Article</th>
                    <th>Layer</th>
                    <th>Status</th>
                    <th>Diff</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in fedOverlays" :key="item.rel_path">
                    <td><code>{{ item.rel_path }}</code></td>
                    <td>
                      <span class="wiki-chip" :class="layerChipClass(item.layer, item.is_overlaid)">
                        {{ layerBadgeLabel(item.layer, item.is_overlaid) }}
                      </span>
                    </td>
                    <td>
                      <span v-if="item.canon_exists" class="wiki-tag--overlaid">Overlays Canon</span>
                      <span v-else class="wiki-tag--new">New Article</span>
                    </td>
                    <td>
                      <span v-if="item.has_diff" class="wiki-fed-diff-stats">
                        +{{ item.diff_stats?.additions || 0 }} -{{ item.diff_stats?.deletions || 0 }}
                      </span>
                      <span v-else class="wiki-muted-text">Identical</span>
                    </td>
                    <td>
                      <button
                        type="button"
                        class="usx-btn usx-btn--ghost wiki-btn wiki-btn--xs wiki-btn--ghost"
                        @click="openArticle(item.layer === 2 ? 'vault' : 'shared', item.path); showFederationModal = false"
                      >
                        Open
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- Submissions Section -->
          <div class="wiki-fed-section">
            <h4 class="wiki-fed-section-title">
              Exported Contribution Bundles ({{ fedSubmissions.length }})
            </h4>
            <div v-if="fedSubmissions.length === 0" class="wiki-fed-empty">
              No contribution bundles exported yet. Bundles are saved in <code>~/Vault/Memory/Activity/Transport/submissions/</code>.
            </div>
            <div v-else class="wiki-fed-table-wrapper">
              <table class="wiki-fed-table">
                <thead>
                  <tr>
                    <th>Submission ID</th>
                    <th>Target</th>
                    <th>Author</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="sub in fedSubmissions" :key="sub.submission_id">
                    <td><code>{{ sub.submission_id }}</code></td>
                    <td><code>{{ sub.manifest?.rel_path }}</code></td>
                    <td>{{ sub.manifest?.author }}</td>
                    <td>{{ new Date(sub.manifest?.created_at).toLocaleString() }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <footer class="wiki-fed-modal__footer">
          <button type="button" class="usx-btn usx-btn--secondary wiki-btn wiki-btn--secondary" @click="showFederationModal = false">
            Close
          </button>
        </footer>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ucoreApi } from "../../api/client";
import { useWorkflowStore } from "../../stores/workflow";
import { useShellStore } from "../../stores/shell";
import { useSettingsStore } from "../../stores/settings";
import DocumentProperties from "../../skills/molecules/DocumentProperties.vue";
import { parseReadingDocument, containReaderKeys } from "../../utils/readingDocument";
import UIcon from "../../skills/atoms/UIcon.vue";
import { renderProseFast, sanitize } from "../../utils/markdownRenderer";
import { hydrateDiagrams } from "../../utils/diagramHydrator";

interface TreeItem {
  name: string;
  title?: string;
  path: string;
  source: string;
  is_dir: boolean;
  size?: number;
  children?: TreeItem[];
}

interface VaultGroup {
  id: string;
  name: string;
  badge: string;
  source: string;
  exists: boolean;
  items: TreeItem[];
  count: number;
}

interface HeadingItem {
  id: string;
  text: string;
  level: number;
}

const loadingTree = ref(true);
const treeError = ref("");
const loadingContent = ref(false);
const vaults = ref<VaultGroup[]>([]);

const activeSource = ref<string>("");
const activePath = ref<string>("");
const activeTitle = ref<string>("");
const rawMarkdown = ref<string>("");
const settings = useSettingsStore();
const shell = useShellStore();
const readerRoot = ref<HTMLElement | null>(null);
const libraryTitle = ref<HTMLElement | null>(null);
const libraryEntries = computed(() => vaults.value
  .find(vault => vault.source === "public")?.items
  .find(item => item.is_dir && item.source === "public" && item.path === "global-knowledge")
  ?.children ?? []);
function topicDocuments(items: TreeItem[]): TreeItem[] {
  return items.flatMap(item => item.is_dir ? topicDocuments(item.children ?? []) : [item]);
}

const libraryTopics = computed(() => libraryEntries.value.filter(item => item.is_dir).map(item => ({
  item,
  documents: topicDocuments(item.children ?? []),
  overview: item.children?.find(child => !child.is_dir && /^index\.md$/i.test(child.name))
    ?? item.children?.find(child => !child.is_dir && /^readme\.md$/i.test(child.name)),
})));
const readingDocument = computed(() => parseReadingDocument(rawMarkdown.value));
const leadingReadingHeading = computed(() => readingDocument.value.body.match(/^\s*#[ \t]+([^\r\n]+)(?:\r?\n|$)/));
const readingBody = computed(() => readingDocument.value.body.slice(leadingReadingHeading.value?.[0].length || 0));
const readingTitle = computed(() => {
  const title = readingDocument.value.frontmatter.title;
  return typeof title === "string" && title.trim()
    ? title.trim()
    : leadingReadingHeading.value?.[1].trim() || activeTitle.value;
});
const readingPills = computed(() => {
  const { topic, category, tags, difficulty, status } = readingDocument.value.frontmatter;
  return [...new Set([topic || category, ...(Array.isArray(tags) ? tags : [tags]), difficulty, status]
    .filter((value): value is string => typeof value === "string" && Boolean(value.trim())))];
});
const readingSequence = computed(() => {
  const entries: TreeItem[] = [];
  function visit(items: TreeItem[], source: string) { for (const item of items) { if (item.is_dir) visit(item.children || [], item.source || source); else entries.push({ ...item, source: item.source || source }); } }
  for (const vault of vaults.value) visit(vault.items, vault.source);
  const parent = activePath.value.split('/').slice(0, -1).join('/');
  return entries.filter(item => item.source === activeSource.value && (activeSource.value === 'manual' || item.path.split('/').slice(0, -1).join('/') === parent));
});
const readingPosition = computed(() => readingSequence.value.findIndex(item => item.path === activePath.value));
function navigateArticle(offset: number) { const item = readingSequence.value[readingPosition.value + offset]; if (item) void openArticle(item.source, item.path); }
function readingKeydown(event: KeyboardEvent) { if (showSearchModal.value || showFederationModal.value || showSubmissionModal.value || showDiffModal.value) return; containReaderKeys(event, readerRoot.value, zenMode.value, () => { zenMode.value = false; }); }


const zenMode = ref(false);
const showProperties = ref(false), showContents = ref(false);

function browseFiles() {
  shell.setSidebarMode("vault");
  shell.setSidebarOpen(true);
}

// ── Word count and Reading Time ──────────────────────────────────────
const wordCount = computed(() => {
  if (!rawMarkdown.value) return 0;
  return readingDocument.value.body.trim().split(/\s+/).filter(Boolean).length;
});

const estimatedMinutes = computed(() => {
  if (wordCount.value === 0) return 0;
  return Math.ceil(wordCount.value / 200);
});

function sourceLabel(src: string): string {
  switch (src) {
    case "vault":
      return "Personal Vault (~/Vault)";
    case "shared":
      return "Shared Vault (~/Shared)";
    case "public":
      return "Public Knowledge (~/Public)";
    case "manual":
      return "uCode Beginner Curriculum";
    case "sonic":
      return "Sonic Hardware Rebirth";
    default:
      return src;
  }
}

// ── Headings & TOC Extraction ─────────────────────────────────────────
const headings = computed<HeadingItem[]>(() => {
  if (!rawMarkdown.value) return [];
  const list: HeadingItem[] = [];
  const lines = readingBody.value.split("\n");

  for (const line of lines) {
    const match = line.match(/^(#{1,3})\s+(.+)$/);
    if (match) {
      const level = match[1].length;
      const text = match[2].trim().replace(/[#*_`]/g, "");
      const id = text
        .toLowerCase()
        .replace(/[^\w\s-]/g, "")
        .replace(/\s+/g, "-");
      list.push({ id, text, level });
    }
  }
  return list;
});

function scrollToHeading(id: string) {
  const el = document.getElementById(id);
  if (el) {
    el.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

// ── Markdown Transformation & External Link Neutralization ────────────
const wikiProseRef = ref<HTMLElement | null>(null);

const renderedHtml = computed(() => {
  if (!rawMarkdown.value) return "";

  let processed = readingBody.value;

  // 1. Transform internal [[WikiLink]] syntax to clickable local links
  processed = processed.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, target, alias) => {
    const label = alias || target;
    return `[${label}](#wiki:${encodeURIComponent(target)})`;
  });

  // 2. Parse Markdown via unified renderer (supports callouts, diagrams, charts, math)
  const rawHtml = renderProseFast(processed);

  // 3. Post-process HTML to:
  //    a) Add IDs to headings for TOC navigation
  //    b) Convert external URLs into offline citation chips
  const doc = new DOMParser().parseFromString(rawHtml, "text/html");

  // Headings
  doc.querySelectorAll("h1, h2, h3").forEach((h) => {
    const text = h.textContent?.trim() || "";
    const id = text
      .toLowerCase()
      .replace(/[^\w\s-]/g, "")
      .replace(/\s+/g, "-");
    h.setAttribute("id", id);
  });

  // Neutralize External Links & Style Internal Wiki Links
  doc.querySelectorAll("a").forEach((a) => {
    const href = a.getAttribute("href") || "";

    if (href.startsWith("#wiki:")) {
      a.classList.add("wiki-internal-link");
      a.setAttribute("data-wiki-target", decodeURIComponent(href.slice(6)));
    } else if (relativeArticlePath(href)) {
      a.classList.add("wiki-internal-link");
    } else if (href.startsWith("http://") || href.startsWith("https://")) {
      // Create static offline citation chip
      try {
        const parsedUrl = new URL(href);
        const domain = parsedUrl.hostname.replace(/^www\./, "");
        const span = document.createElement("span");
        span.className = "offline-citation-chip";
        span.title = `External Citation: ${href}`;
        span.innerHTML = `<span class="chip-icon">🔗</span><span class="chip-domain">${domain}</span><span class="chip-tag">offline citation</span>`;
        a.replaceWith(span);
      } catch {
        const span = document.createElement("span");
        span.className = "offline-citation-chip";
        span.textContent = `[Citation: ${href}]`;
        a.replaceWith(span);
      }
    }
  });

  return sanitize(doc.body.innerHTML);
});

// Hydrate diagrams and charts whenever rendered wiki content changes
watch(renderedHtml, async () => {
  await nextTick();
  if (wikiProseRef.value) {
    await hydrateDiagrams(wikiProseRef.value);
  }
}, { immediate: true });

// ── Internal Link Click Interception ──────────────────────────────────
function handleProseClick(event: MouseEvent) {
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const target = (event.target as HTMLElement).closest("a");
  if (!target) return;

  const wikiTarget = target.getAttribute("data-wiki-target");
  if (wikiTarget) {
    event.preventDefault();
    findAndOpenWikiTarget(wikiTarget);
    return;
  }

  const href = target.getAttribute("href") || "";
  const path = relativeArticlePath(href.replace(/\.html$/i, ".md"));
  if (!path) return;
  event.preventDefault();

  for (const vault of vaults.value) {
    const item = searchTreeForPath(vault.items, activeSource.value, path);
    if (item) {
      void openArticle(item.source, item.path, showingCanonOnly.value);
      return;
    }
  }
}

function relativeArticlePath(href: string): string | null {
  if (!/^(?:[^:/?#\\]+\/)*[^:/?#\\]+\.md$/i.test(href)) return null;
  const parts = activePath.value.split("/").slice(0, -1);
  try {
    for (const encoded of href.split("/")) {
      const part = decodeURIComponent(encoded);
      if (/[/\\\u0000]/.test(part)) return null;
      if (part === ".") continue;
      if (part === "..") {
        if (!parts.length) return null;
        parts.pop();
      } else {
        parts.push(part);
      }
    }
  } catch {
    return null;
  }
  return parts.join("/");
}

function searchTreeForPath(items: TreeItem[], source: string, path: string): TreeItem | null {
  for (const item of items) {
    if (!item.is_dir && item.source === source && item.path === path) return item;
    if (item.children) {
      const found = searchTreeForPath(item.children, source, path);
      if (found) return found;
    }
  }
  return null;
}

function findAndOpenWikiTarget(name: string) {
  const cleanName = name.toLowerCase().trim();
  for (const vault of vaults.value) {
    const item = searchTreeForName(vault.items, cleanName);
    if (item) {
      openArticle(item.source, item.path);
      return;
    }
  }
}

function searchTreeForName(items: TreeItem[], name: string): TreeItem | null {
  for (const item of items) {
    if (!item.is_dir) {
      if (
        item.name.toLowerCase().includes(name) ||
        (item.title && item.title.toLowerCase().includes(name))
      ) {
        return item;
      }
    }
    if (item.children) {
      const found = searchTreeForName(item.children, name);
      if (found) return found;
    }
  }
  return null;
}

// ── API Actions ───────────────────────────────────────────────────────
async function loadTree() {
  loadingTree.value = true;
  treeError.value = "";
  try {
    const resp = await fetch("/api/docs/wiki/tree");
    if (!resp.ok) throw new Error(`Library request returned ${resp.status}`);
    const data = await resp.json();
    vaults.value = data.vaults || [];
  } catch (err) {
    treeError.value = "Could not load the Global Knowledge index. Refresh the library to retry.";
    console.error("Failed to load multi-vault tree:", err);
  } finally {
    loadingTree.value = false;
  }
}

interface ActiveOverlayInfo {
  is_overlaid: boolean;
  effective_layer: number | null;
  effective_layer_name: string | null;
  canon_exists: boolean;
  has_diff: boolean;
  diff_from_canon: string;
  diff_stats: { additions: number; deletions: number };
  rel_path: string;
}

const activeOverlay = ref<ActiveOverlayInfo | null>(null);
const showingCanonOnly = ref(false);
const revertingOverlay = ref(false);
const customizingOverlay = ref(false);

const showDiffModal = ref(false);
const showSubmissionModal = ref(false);
const showFederationModal = ref(false);

const fedSummary = ref<any>(null);
const fedOverlays = ref<any[]>([]);
const fedSubmissions = ref<any[]>([]);
const loadingFed = ref(false);

const submissionAuthor = ref("sovereign-user");
const submissionNotes = ref("");
const submissionType = ref("canonical_patch");
const preflightResult = ref<any>(null);
const packagingSubmission = ref(false);
const submissionSuccess = ref<any>(null);

const formattedDiffLines = computed(() => {
  if (!activeOverlay.value || !activeOverlay.value.diff_from_canon) {
    return [];
  }
  const lines = activeOverlay.value.diff_from_canon.split("\n");
  return lines.map((line, idx) => {
    let type = "diff-ctx";
    if (line.startsWith("+") && !line.startsWith("+++")) type = "diff-add";
    else if (line.startsWith("-") && !line.startsWith("---")) type = "diff-del";
    else if (line.startsWith("@@")) type = "diff-hdr";
    return {
      num: idx + 1,
      type,
      content: line,
    };
  });
});

function layerChipClass(layer: number | null, isOverlaid: boolean) {
  if (isOverlaid) return "wiki-chip--overlaid";
  if (layer === 0) return "wiki-chip--canon";
  if (layer === 1) return "wiki-chip--community";
  if (layer === 2) return "wiki-chip--personal";
  return "";
}

function layerIcon(layer: number | null) {
  if (layer === 0) return "verified";
  if (layer === 1) return "groups";
  if (layer === 2) return "person";
  return "description";
}

function layerBadgeLabel(layer: number | null, isOverlaid: boolean) {
  if (isOverlaid && layer === 2) return "Personal Overlay";
  if (isOverlaid && layer === 1) return "Community Overlay";
  if (layer === 0) return "Base Canon";
  if (layer === 1) return "Community";
  if (layer === 2) return "Personal";
  return "Document";
}

const router = useRouter();
const route = useRoute();
const selectedTopic = computed(() => libraryTopics.value.find(topic => topic.item.path === route.query.topic));
const activeTopic = computed(() => activeSource.value === "public" && activePath.value
  ? libraryTopics.value.find(topic => activePath.value.startsWith(topic.item.path + "/"))
  : selectedTopic.value);
const workflow = useWorkflowStore();
const documentLoaded = ref(false);

async function openInEditor() {
  const filename = activePath.value.split("/").pop() || "Untitled.md";
  if (activeSource.value === "vault") {
    await router.push({ path: "/workflow", query: { tab: "editor", file: `/${activePath.value}` } });
    return;
  }
  const path = `virtual/copy/${activeSource.value}/${activePath.value}`;
  workflow.selectFile({ id: path, path, filename, extension: "md", binder: "", content: rawMarkdown.value, readOnly: false });
  workflow.setEditorMode("code");
  await router.push({ path: "/workflow", query: { tab: "editor" } });
}

let documentRequest = 0;

function articleLocation(source: string, path: string, canonical = false) {
  return { query: { ...route.query, tab: "wiki", topic: undefined, source, article: path, canonical: canonical ? "true" : undefined } };
}

function topicLocation(topic: typeof libraryTopics.value[number]) {
  if (topic.overview) return articleLocation(topic.overview.source, topic.overview.path);
  return { query: { ...route.query, tab: "wiki", topic: topic.item.path, source: undefined, article: undefined, canonical: undefined } };
}

function openArticle(source: string, path: string, canonical = false) {
  return router.push(articleLocation(source, path, canonical));
}

function clearArticle() {
  ++documentRequest;
  activePath.value = "";
  activeSource.value = "";
  activeTitle.value = "";
  rawMarkdown.value = "";
  activeOverlay.value = null;
  loadingContent.value = false;
  documentLoaded.value = false;
  showingCanonOnly.value = false;
}

async function openLibraryIndex() {
  await router.push({ query: { ...route.query, topic: undefined, source: undefined, article: undefined, canonical: undefined } });
  await nextTick();
  readerRoot.value?.querySelector(".wiki-content")?.scrollTo({ top: 0 });
  libraryTitle.value?.focus();
}

watch(() => route.query.topic, async () => {
  await nextTick();
  readerRoot.value?.querySelector(".wiki-content")?.scrollTo?.({ top: 0 });
});

watch(() => [route.query.source, route.query.article, route.query.canonical], ([source, path, canonical]) => {
  if (typeof source === "string" && typeof path === "string" && path) {
    void selectDocument(source, path, canonical === "true");
  } else {
    clearArticle();
  }
}, { immediate: true });

async function selectDocument(
  source: string,
  path: string,
  forceCanon: boolean = false
) {
  const request = ++documentRequest;
  activeSource.value = source;
  activePath.value = path;
  activeTitle.value = path.split("/").pop() || "Untitled";
  loadingContent.value = true;
  documentLoaded.value = false;
  rawMarkdown.value = "";
  activeOverlay.value = null;
  showingCanonOnly.value = forceCanon;

  try {
    const url = `/api/docs/content?source=${encodeURIComponent(source)}&path=${encodeURIComponent(path)}${forceCanon ? "&canonical=true" : ""}`;
    const resp = await fetch(url);
    if (resp.ok) {
      const data = await resp.json();
      if (request !== documentRequest) return;
      if (data.error || data.is_dir) {
        rawMarkdown.value = "# Unable to load document";
        activeOverlay.value = null;
        return;
      }
      activeTitle.value = data.title || activeTitle.value;
      rawMarkdown.value = data.content || "";
      documentLoaded.value = true;
      activeOverlay.value = data.overlay || null;
    } else if (request === documentRequest) {
      rawMarkdown.value = `# Unable to load document\n\nPath: \`${path}\``;
      activeOverlay.value = null;
    }
  } catch (err) {
    if (request !== documentRequest) return;
    rawMarkdown.value = `# Network Error\n\nCould not fetch document \`${path}\`.`;
    activeOverlay.value = null;
  } finally {
    if (request === documentRequest) {
      loadingContent.value = false;
      await nextTick();
      if (request === documentRequest) readerRoot.value?.querySelector('.wiki-content')?.scrollTo({ top: 0 });
    }
  }
}

async function toggleCanonOnly() {
  const nextState = !showingCanonOnly.value;
  await openArticle(activeSource.value, activePath.value, nextState);
}

function openDiffModal() {
  showDiffModal.value = true;
}

async function customizeInVault() {
  if (!activeOverlay.value) return;
  customizingOverlay.value = true;
  try {
    const resp = await fetch("/api/knowledge/federation/overlay", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        path: activeOverlay.value.rel_path,
        content: rawMarkdown.value,
        layer: 2,
      }),
    });
    if (resp.ok) {
      const data = await resp.json();
      activeOverlay.value = data.overlay || activeOverlay.value;
      activeSource.value = "vault";
    }
  } catch (err) {
    console.error("Customize error:", err);
  } finally {
    customizingOverlay.value = false;
  }
}

async function confirmRevertToCanon() {
  if (!activeOverlay.value) return;
  if (!confirm(`Revert personal changes for "${activeTitle.value}" and restore pristine canonical baseline?`)) {
    return;
  }
  revertingOverlay.value = true;
  try {
    const resp = await fetch("/api/knowledge/federation/revert", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        path: activeOverlay.value.rel_path,
        layer: 2,
      }),
    });
    if (resp.ok) {
      const data = await resp.json();
      activeOverlay.value = data.resolved || null;
      await selectDocument(activeSource.value, activePath.value);
    }
  } catch (err) {
    console.error("Revert error:", err);
  } finally {
    revertingOverlay.value = false;
  }
}

async function runPreflight() {
  if (!activeOverlay.value) return;
  try {
    const resp = await fetch("/api/knowledge/federation/preflight", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        content: rawMarkdown.value,
        path: activeOverlay.value.rel_path,
      }),
    });
    if (resp.ok) {
      preflightResult.value = await resp.json();
    }
  } catch (err) {
    console.error("Preflight check error:", err);
  }
}

async function openSubmissionModal() {
  showSubmissionModal.value = true;
  submissionSuccess.value = null;
  submissionNotes.value = "";
  await runPreflight();
}

async function submitPackage() {
  if (!activeOverlay.value) return;
  packagingSubmission.value = true;
  try {
    const resp = await fetch("/api/knowledge/federation/export-submission", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        path: activeOverlay.value.rel_path,
        author: submissionAuthor.value,
        notes: submissionNotes.value,
        submission_type: submissionType.value,
      }),
    });
    if (resp.ok) {
      const data = await resp.json();
      submissionSuccess.value = data.package;
    } else {
      const err = await resp.json();
      alert(`Submission export failed: ${err.error || "Unknown error"}`);
    }
  } catch (err) {
    console.error("Submission export error:", err);
  } finally {
    packagingSubmission.value = false;
  }
}

async function openFederationOverviewModal() {
  showFederationModal.value = true;
  loadingFed.value = true;
  try {
    const [summaryResp, overlaysResp, subsResp] = await Promise.all([
      fetch("/api/knowledge/federation/summary"),
      fetch("/api/knowledge/federation/overlays"),
      fetch("/api/knowledge/federation/submissions"),
    ]);
    if (summaryResp.ok) fedSummary.value = await summaryResp.json();
    if (overlaysResp.ok) {
      const oData = await overlaysResp.json();
      fedOverlays.value = oData.overlays || [];
    }
    if (subsResp.ok) {
      const sData = await subsResp.json();
      fedSubmissions.value = sData.submissions || [];
    }
  } catch (err) {
    console.error("Load federation data error:", err);
  } finally {
    loadingFed.value = false;
  }
}

const showSearchModal = ref(false);
const searchQuery = ref("");
const searchZone = ref<"all" | "personal" | "public" | "manuals" | "shared">("all");
interface LibrarySearchResult {
  id: string;
  type: string;
  title: string;
  source: string;
  reader_source: string | null;
  relative_path: string | null;
  preview?: string;
  modified_at?: string;
}

const librarySourceLabels: Record<string, string> = {
  user: "~/Vault",
  shared: "~/Shared",
  public: "~/Public",
  manual: "uCode Manual",
  sonic: "Sonic Screwdriver",
};
const readerSources = new Set(["vault", "shared", "public", "manual", "sonic"]);
const searchSources = { all: undefined, personal: "user", public: "public", manuals: "manual", shared: "shared" };

const searchResults = ref<LibrarySearchResult[]>([]);
const searchError = ref("");
const indexStatus = ref("Local index");
let searchRequest = 0;
let indexStatusRequest = 0;
const searching = ref(false);
const selectedResultIndex = ref(0);
const searchInputRef = ref<HTMLInputElement | null>(null);

let debounceTimer: ReturnType<typeof setTimeout> | null = null;

function openSearchModal() {
  showSearchModal.value = true;
  selectedResultIndex.value = 0;
  void refreshIndexStatus();
  void runSearch();
  nextTick(() => {
    searchInputRef.value?.focus();
  });
}

function closeSearchModal() {
  showSearchModal.value = false;
}

function setSearchZone(zone: "all" | "personal" | "public" | "manuals" | "shared") {
  searchZone.value = zone;
  runSearch();
}

function runQuickSearch(query: string) {
  searchQuery.value = query;
}

function navigateResults(delta: number) {
  if (searchResults.value.length === 0) return;
  const newIndex = selectedResultIndex.value + delta;
  if (newIndex >= 0 && newIndex < searchResults.value.length) {
    selectedResultIndex.value = newIndex;
  }
}

function selectCurrentResult() {
  if (searchResults.value.length > 0 && selectedResultIndex.value < searchResults.value.length) {
    chooseSearchResult(searchResults.value[selectedResultIndex.value]);
  }
}

function canOpenSearchResult(item: LibrarySearchResult): boolean {
  return item.type === "file"
    && readerSources.has(item.reader_source || "")
    && !!item.relative_path
    && item.relative_path.split("/").every((segment) => !!segment && segment !== "." && segment !== "..")
    && !item.relative_path.includes("\\");
}

function chooseSearchResult(item: LibrarySearchResult) {
  if (!canOpenSearchResult(item) || !item.reader_source || !item.relative_path) return;
  closeSearchModal();
  void openArticle(item.reader_source, item.relative_path);
}

async function refreshIndexStatus() {
  const request = ++indexStatusRequest;
  indexStatus.value = "Local index";
  try {
    const result = await ucoreApi.library.stats();
    if (request !== indexStatusRequest || !result.ok) return;
    const stats = result.data as { status?: string; last_build?: string | null };
    if (stats?.status === "not-built") {
      indexStatus.value = "Local index has not been built";
    } else if (stats?.last_build) {
      const built = new Date(stats.last_build);
      if (!Number.isNaN(built.getTime())) indexStatus.value = `Index built ${built.toLocaleString()}`;
    }
  } catch {
    // Index status is supplemental. Search remains available.
  }
}

async function runSearch() {
  const request = ++searchRequest;
  const q = searchQuery.value.trim();
  searchResults.value = [];
  searchError.value = "";
  searching.value = !!q;
  if (!q) return;

  try {
    const result = await ucoreApi.library.search(q, searchSources[searchZone.value], 25);
    if (request !== searchRequest) return;
    if (!result.ok) throw new Error("Library search unavailable");
    const data = result.data as { results?: LibrarySearchResult[] };
    searchResults.value = Array.isArray(data?.results) ? data.results : [];
    selectedResultIndex.value = 0;
  } catch {
    if (request === searchRequest) searchError.value = "Could not search the local library. Try again.";
  } finally {
    if (request === searchRequest) searching.value = false;
  }
}

watch(searchQuery, () => {
  ++searchRequest;
  searchResults.value = [];
  searchError.value = "";
  searching.value = !!searchQuery.value.trim();
  if (debounceTimer) clearTimeout(debounceTimer);
  debounceTimer = setTimeout(runSearch, 150);
});

function onKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    if (showSearchModal.value) {
      closeSearchModal();
    } else {
      openSearchModal();
    }
  } else if (e.key === "Escape" && showSearchModal.value) {
    closeSearchModal();
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeydown);
  document.addEventListener("keydown", readingKeydown);
  loadTree();
});

onUnmounted(() => {
  ++searchRequest;
  ++indexStatusRequest;
  if (debounceTimer) clearTimeout(debounceTimer);
  window.removeEventListener("keydown", onKeydown);
  document.removeEventListener("keydown", readingKeydown);
});
</script>

<style scoped>
.wiki-document-heading { display: flex; align-items: center; gap: var(--usx-spacing-sm); }
.wiki-document-heading h1 { flex: 1; min-inline-size: 0; overflow-x: auto; white-space: nowrap; margin: 0; }

.local-wiki-reader {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--usx-color-background, var(--usx-color-background));
  color: var(--usx-color-on-surface, var(--usx-color-on-surface));
  font-family: inherit;
}

/* ── Typography Modes ──────────────────────────────────────────────── */
.wiki-prose {
  font-family: var(--usx-font-family-reading, var(--usx-font-family-serif));
}

/* ── Top Toolbar ───────────────────────────────────────────────────── */
.wiki-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 16px;
  background: var(--usx-color-surface, var(--usx-color-surface));
  border-bottom: 1px solid var(--usx-color-border, var(--usx-color-border));
  gap: 16px;
}

.wiki-toolbar__left,
.wiki-toolbar__right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.wiki-toolbar__center {
  flex: 1;
  text-align: center;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.wiki-meta__title {
  font-weight: 600;
  margin-right: 10px;
  color: var(--usx-color-primary, var(--usx-color-primary));
}

.wiki-meta__reading-time {
  font-size: 12px;
  color: var(--usx-color-on-surface-muted);
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.wiki-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  font-size: 12px;
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.wiki-btn:hover {
  background: var(--usx-color-surface-hover);
}

.wiki-btn--active {
  background: var(--usx-color-primary-hover);
  color: var(--usx-color-on-surface);
  border-color: var(--usx-color-primary);
}

.wiki-btn--primary {
  background: var(--usx-color-success);
  color: var(--usx-color-on-surface);
  border-color: var(--usx-color-success-hover);
  padding: 8px 16px;
  font-size: 14px;
}

.wiki-btn--primary:hover {
  background: var(--usx-color-success-hover);
}

.wiki-font-toggle {
  display: inline-flex;
  border: 1px solid var(--usx-color-border);
  border-radius: 4px;
  overflow: hidden;
}

.wiki-btn--toggle {
  border: none;
  border-radius: 0;
}

.wiki-search-box {
  display: inline-flex;
  align-items: center;
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border);
  border-radius: 4px;
  padding: 2px 8px;
  gap: 6px;
}

.wiki-search-input {
  background: transparent;
  border: none;
  color: var(--usx-color-on-surface);
  font-size: 12px;
  width: 160px;
  outline: none;
}

.wiki-search-clear {
  background: transparent;
  border: none;
  color: var(--usx-color-on-surface-muted);
  cursor: pointer;
  display: flex;
  align-items: center;
}

/* ── Main Layout ───────────────────────────────────────────────────── */
.wiki-body {
  display: flex;
  flex: 1;
  overflow: hidden;
}

.wiki-sidebar {
  display: block;
  box-sizing: border-box;
  flex: 0 0 clamp(8rem, 29%, 16rem);
  min-width: 0;
  overflow: auto;
  overflow-wrap: normal;
  padding: var(--usx-spacing-xs);
  border-inline-end: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface);
  font-size: var(--usx-font-size-sm);
}

.wiki-sidebar ul {
  display: block;
  list-style: none;
  margin: var(--usx-spacing-xs) 0;
  padding: 0;
}

.wiki-sidebar li {
  display: block;
  margin: 0;
  padding: 0;
}

.wiki-sidebar a,
.wiki-sidebar button.usx-btn {
  display: block;
  box-sizing: border-box;
  width: 100%;
  min-height: var(--usx-touch-min);
  padding: var(--usx-spacing-xs);
  margin: 0;
  color: inherit;
  text-align: start;
  white-space: normal;
}

.wiki-sidebar a {
  display: flex;
  align-items: center;
}

.wiki-sidebar a[aria-current] {
  color: var(--usx-color-primary);
  background: var(--usx-color-surface-variant);
}

.wiki-sidebar__home {
  font-weight: var(--usx-font-weight-semibold);
}

.wiki-content {
  flex: 1;
  overflow-y: auto;
  padding: 32px 48px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.local-wiki-reader--zen .wiki-content {
  padding: 48px 64px;
}

.wiki-article {
  width: 100%;
  max-width: 760px;
}

.wiki-article__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 24px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--usx-color-border-light);
}

.wiki-breadcrumb {
  font-size: 12px;
  color: var(--usx-color-on-surface-muted);
}

.wiki-breadcrumb__sep {
  margin: 0 6px;
  color: var(--usx-color-on-surface-muted);
}

.wiki-chip--offline {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 2px 8px;
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 12px;
  color: var(--usx-color-success);
}

.wiki-chip--canon {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 2px 8px;
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-primary) 30%, transparent);
  border-radius: 12px;
  color: var(--usx-color-primary);
}

.wiki-chip--community {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 2px 8px;
  background: color-mix(in srgb, var(--usx-color-accent) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-accent) 30%, transparent);
  border-radius: 12px;
  color: var(--usx-color-accent);
}

.wiki-chip--personal {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 2px 8px;
  background: color-mix(in srgb, var(--usx-color-warning) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-warning) 30%, transparent);
  border-radius: 12px;
  color: var(--usx-color-warning);
}

.wiki-chip--overlaid {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 2px 8px;
  background: color-mix(in srgb, var(--usx-color-warning) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-warning) 30%, transparent);
  border-radius: 12px;
  color: var(--usx-color-warning);
}

/* ── Knowledge Federation Action Strip ────────────────────────────── */
.wiki-federation-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
  padding: 8px 12px;
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  gap: 8px;
}

.wiki-fed-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.wiki-btn--xs {
  font-size: 11px;
  padding: 4px 10px;
  gap: 4px;
  height: 28px;
}

.wiki-btn--diff {
  background: color-mix(in srgb, var(--usx-color-primary) 12%, transparent);
  border-color: var(--usx-color-primary);
  color: var(--usx-color-primary);
}

.wiki-btn--revert {
  background: color-mix(in srgb, var(--usx-color-danger) 10%, transparent);
  border-color: color-mix(in srgb, var(--usx-color-danger) 40%, transparent);
  color: var(--usx-color-danger);
}

.wiki-btn--fork {
  background: color-mix(in srgb, var(--usx-color-success-hover) 12%, transparent);
  border-color: var(--usx-color-success-hover);
  color: var(--usx-color-success);
}

.wiki-btn--export {
  background: color-mix(in srgb, var(--usx-color-warning) 12%, transparent);
  border-color: var(--usx-color-warning);
  color: var(--usx-color-warning);
}

.wiki-btn--ghost {
  background: transparent;
  border-color: var(--usx-color-border);
  color: var(--usx-color-on-surface-muted);
}

.wiki-fed-diff-stats {
  font-family: var(--usx-font-family-mono, monospace);
  font-size: 10px;
  background: color-mix(in srgb, var(--usx-color-scrim) 30%, transparent);
  padding: 1px 5px;
  border-radius: 4px;
  margin-left: 4px;
}

/* ── Federation Modals ────────────────────────────────────────────── */
.wiki-fed-modal {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 12px;
  width: 100%;
  max-width: 680px;
  box-shadow: 0 16px 36px color-mix(in srgb, var(--usx-color-scrim) 40%, transparent);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  max-height: 85vh;
}

.wiki-fed-modal--wide {
  max-width: 860px;
}

.wiki-fed-modal__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  border-bottom: 1px solid var(--usx-color-border);
  background: var(--usx-color-background);
}

.wiki-fed-modal__title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.wiki-fed-modal__icon {
  color: var(--usx-color-primary);
}

.wiki-fed-modal__title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--usx-color-on-surface);
}

.wiki-fed-modal__body {
  padding: 18px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.wiki-fed-modal__footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 18px;
  border-top: 1px solid var(--usx-color-border);
  background: var(--usx-color-background);
}

.wiki-fed-diff-meta {
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border-light);
  border-radius: 6px;
  padding: 10px 14px;
  font-size: 12px;
  color: var(--usx-color-on-surface-muted);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.wiki-fed-diff-viewer {
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  font-family: var(--usx-font-family-mono, monospace);
  font-size: 12px;
  line-height: 1.5;
  overflow-x: auto;
  max-height: 400px;
}

.wiki-diff-line {
  display: flex;
  padding: 1px 8px;
}

.wiki-diff-line-num {
  width: 32px;
  color: var(--usx-color-on-surface-muted);
  user-select: none;
  text-align: right;
  padding-right: 8px;
}

.wiki-diff-line-content {
  white-space: pre-wrap;
  word-break: break-all;
}

.wiki-diff-line.diff-add {
  background: color-mix(in srgb, var(--usx-color-success-hover) 15%, transparent);
  color: var(--usx-color-success);
}

.wiki-diff-line.diff-del {
  background: color-mix(in srgb, var(--usx-color-danger) 15%, transparent);
  color: var(--usx-color-danger);
}

.wiki-diff-line.diff-hdr {
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
  color: var(--usx-color-primary);
  font-weight: 600;
}

/* Submission form styles */
.wiki-fed-modal__desc {
  font-size: 13px;
  color: var(--usx-color-on-surface-muted);
  margin: 0;
}

.wiki-form-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.wiki-form-group label {
  font-size: 12px;
  font-weight: 500;
  color: var(--usx-color-on-surface);
}

.wiki-input, .wiki-textarea {
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  padding: 8px 12px;
  color: var(--usx-color-on-surface);
  font-size: 13px;
  outline: none;
}

.wiki-input--readonly {
  color: var(--usx-color-on-surface-muted);
  font-family: var(--usx-font-family-mono, monospace);
  background: var(--usx-color-surface);
}

.wiki-preflight-panel {
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.wiki-preflight-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--usx-color-on-surface);
}

.wiki-status-tag {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 4px;
  text-transform: uppercase;
  font-weight: 700;
}

.tag--pass {
  background: color-mix(in srgb, var(--usx-color-success-hover) 20%, transparent);
  color: var(--usx-color-success);
  border: 1px solid var(--usx-color-success-hover);
}

.tag--fail {
  background: color-mix(in srgb, var(--usx-color-danger) 20%, transparent);
  color: var(--usx-color-danger);
  border: 1px solid var(--usx-color-danger-hover);
}

.wiki-check-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.check--ok {
  color: var(--usx-color-success);
}

.check--fail {
  color: var(--usx-color-danger);
}

.check--warn {
  color: var(--usx-color-warning);
}

.wiki-preflight-errors {
  margin-top: 6px;
  padding: 8px;
  background: color-mix(in srgb, var(--usx-color-danger) 10%, transparent);
  border-radius: 4px;
  font-size: 12px;
  color: var(--usx-color-danger);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.wiki-submission-success {
  padding: 16px;
  background: color-mix(in srgb, var(--usx-color-success-hover) 10%, transparent);
  border: 1px solid var(--usx-color-success-hover);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.wiki-success-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--usx-color-success);
  display: flex;
  align-items: center;
  gap: 8px;
}

.wiki-checksum-row {
  display: flex;
  gap: 8px;
  font-size: 11px;
  color: var(--usx-color-on-surface-muted);
}

/* 3-Tier Grid */
.wiki-fed-tier-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.wiki-fed-tier-card {
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border);
  border-radius: 8px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.tier-card__header {
  display: flex;
  align-items: center;
  gap: 6px;
}

.tier-card__header h4 {
  margin: 0;
  font-size: 13px;
  color: var(--usx-color-on-surface);
}

.tier-badge {
  font-size: 10px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 4px;
}

.tier--personal .tier-badge {
  background: color-mix(in srgb, var(--usx-color-warning) 20%, transparent);
  color: var(--usx-color-warning);
}

.tier--community .tier-badge {
  background: color-mix(in srgb, var(--usx-color-accent) 20%, transparent);
  color: var(--usx-color-accent);
}

.tier--canon .tier-badge {
  background: color-mix(in srgb, var(--usx-color-primary) 20%, transparent);
  color: var(--usx-color-primary);
}

.tier-path code {
  font-size: 11px;
  color: var(--usx-color-on-surface-muted);
}

.tier-stat {
  display: flex;
  align-items: baseline;
  gap: 4px;
  margin: 4px 0;
}

.stat-number {
  font-size: 22px;
  font-weight: 700;
  color: var(--usx-color-on-surface);
}

.stat-label {
  font-size: 11px;
  color: var(--usx-color-on-surface-muted);
}

.tier-desc {
  font-size: 11px;
  color: var(--usx-color-on-surface-muted);
  line-height: 1.4;
  margin: 0;
}

.wiki-fed-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.wiki-fed-section-title {
  margin: 0;
  font-size: 13px;
  color: var(--usx-color-on-surface);
  font-weight: 600;
}

.wiki-fed-empty {
  font-size: 12px;
  color: var(--usx-color-on-surface-muted);
  font-style: italic;
  padding: 8px 0;
}

.wiki-fed-table-wrapper {
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  overflow: hidden;
}

.wiki-fed-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.wiki-fed-table th {
  background: var(--usx-color-background);
  padding: 8px 12px;
  text-align: left;
  color: var(--usx-color-on-surface-muted);
  font-weight: 500;
  border-bottom: 1px solid var(--usx-color-border);
}

.wiki-fed-table td {
  padding: 8px 12px;
  border-bottom: 1px solid var(--usx-color-border-light);
  color: var(--usx-color-on-surface);
}

.wiki-tag--overlaid {
  color: var(--usx-color-warning);
  font-size: 11px;
}

.wiki-tag--new {
  color: var(--usx-color-success);
  font-size: 11px;
}

.wiki-muted-text {
  color: var(--usx-color-on-surface-muted);
  font-size: 11px;
}

/* ── Table of Contents ─────────────────────────────────────────────── */
.wiki-toc {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  padding: 16px 20px;
  margin-bottom: 32px;
}

.wiki-toc__title {
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  color: var(--usx-color-on-surface-muted);
  margin-bottom: 10px;
  display: flex;
  align-items: center;
  gap: 6px;
}

.wiki-toc__list {
  list-style: none;
  padding: 0;
  margin: 0;
}

.wiki-toc__item {
  font-size: 13px;
  margin: 4px 0;
}

.wiki-toc__item--l1 {
  font-weight: 600;
}

.wiki-toc__item--l2 {
  padding-left: 14px;
}

.wiki-toc__item--l3 {
  padding-left: 28px;
  font-size: 12px;
  color: var(--usx-color-on-surface-muted);
}

.wiki-toc__item a {
  color: var(--usx-color-primary);
  text-decoration: none;
}

.wiki-toc__item a:hover {
  text-decoration: underline;
}

/* ── Prose Typography & 70ch Optimal Measure ───────────────────────── */
.prose-measure {
  max-width: 72ch;
  line-height: 1.75;
  font-size: 16px;
}

:deep(.wiki-prose h1) {
  font-size: 2rem;
  margin-top: 2rem;
  margin-bottom: 1rem;
  border-bottom: 1px solid var(--usx-color-border);
  padding-bottom: 0.3em;
  color: var(--usx-color-on-surface);
}

:deep(.wiki-prose h2) {
  font-size: 1.5rem;
  margin-top: 1.8rem;
  margin-bottom: 0.8rem;
  border-bottom: 1px solid var(--usx-color-border-light);
  padding-bottom: 0.3em;
  color: var(--usx-color-on-surface);
}

:deep(.wiki-prose h3) {
  font-size: 1.25rem;
  margin-top: 1.4rem;
  margin-bottom: 0.6rem;
  color: var(--usx-color-on-surface);
}

:deep(.wiki-prose p) {
  margin-top: 0;
  margin-bottom: 1.2rem;
  color: var(--usx-color-on-surface);
}

:deep(.wiki-prose pre) {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 6px;
  padding: 16px;
  overflow-x: auto;
  font-family: "Berkeley Mono", Menlo, Consolas, monospace;
  font-size: 13px;
  margin-bottom: 1.2rem;
}

:deep(.wiki-prose code) {
  background: color-mix(in srgb, var(--usx-color-on-surface-muted) 20%, transparent);
  padding: 0.2em 0.4em;
  border-radius: 4px;
  font-size: 85%;
  font-family: "Berkeley Mono", Menlo, Consolas, monospace;
}

/* ── Internal Wiki Links ───────────────────────────────────────────── */
:deep(.wiki-internal-link) {
  color: var(--usx-color-primary);
  text-decoration: none;
  border-bottom: 1px dashed var(--usx-color-primary);
  cursor: pointer;
}

:deep(.wiki-internal-link:hover) {
  color: var(--usx-color-primary);
  border-bottom-style: solid;
}

/* ── Static Offline Citation Chips (Preventing Live Web Navigation) ── */
:deep(.offline-citation-chip) {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: var(--usx-color-surface-variant);
  border: 1px solid var(--usx-color-border);
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 11px;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  color: var(--usx-color-on-surface-muted);
  margin: 0 3px;
  vertical-align: baseline;
  user-select: all;
}

:deep(.offline-citation-chip .chip-icon) {
  font-size: 10px;
}

:deep(.offline-citation-chip .chip-domain) {
  color: var(--usx-color-on-surface);
  font-weight: 500;
}

:deep(.offline-citation-chip .chip-tag) {
  font-size: 9px;
  text-transform: uppercase;
  color: var(--usx-color-warning);
  background: color-mix(in srgb, var(--usx-color-warning) 10%, transparent);
  padding: 0 4px;
  border-radius: 2px;
}

.wiki-library-index {
  box-sizing: border-box;
  inline-size: min(100%, 72ch);
  overflow-wrap: anywhere;
  padding: var(--usx-spacing-md);
  margin-inline: auto;
}

.wiki-library-index h1 {
  margin: 0 0 var(--usx-spacing-md);
}

.wiki-index-browse {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  margin: 0 0 var(--usx-spacing-md);
}
.wiki-library-index h2 {
  margin: 0 0 var(--usx-spacing-sm);
}
.wiki-index-topics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 10rem), 1fr));
  gap: var(--usx-spacing-sm) var(--usx-spacing-md);
  margin: 0;
  padding-inline-start: 1.25rem;
}

.wiki-loading-content {
  padding: 24px;
  text-align: center;
  color: var(--usx-color-on-surface-muted);
  font-size: 13px;
}

/* ── Search Trigger & Sidebar Tree Filter ────────────────────────── */
.wiki-search-trigger {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: var(--usx-color-surface-variant, var(--usx-color-surface));
  color: var(--usx-color-on-surface-muted, var(--usx-color-on-surface-muted));
  border: 1px solid var(--usx-color-border, var(--usx-color-border));
  border-radius: 6px;
  padding: 4px 10px;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.wiki-search-trigger:hover {
  background: var(--usx-color-surface, var(--usx-color-surface-variant));
  border-color: var(--usx-color-primary);
  color: var(--usx-color-on-surface, var(--usx-color-on-surface));
}

.wiki-search-trigger__text {
  font-size: 12px;
}

.wiki-kbd {
  display: inline-block;
  padding: 1px 5px;
  font-size: 10px;
  font-family: inherit;
  font-weight: 600;
  color: var(--usx-color-on-surface-muted);
  background: color-mix(in srgb, var(--usx-color-on-surface) 8%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-on-surface) 15%, transparent);
  border-radius: 4px;
}

/* ── Offline Search Modal (Cmd+K) ────────────────────────────────── */
.wiki-modal-backdrop {
  position: fixed;
  inset: 0;
  background: color-mix(in srgb, var(--usx-color-scrim) 65%, transparent);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding-top: 80px;
  z-index: 1000;
}

.wiki-search-modal {
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: 12px;
  width: 100%;
  max-width: 680px;
  box-shadow: 0 16px 36px color-mix(in srgb, var(--usx-color-scrim) 40%, transparent);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.wiki-search-modal__header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--usx-color-border);
  background: var(--usx-color-background);
}

.wiki-search-modal__icon {
  color: var(--usx-color-primary);
  font-size: 20px;
}

.wiki-search-modal__input {
  flex: 1;
  background: transparent;
  border: none;
  color: var(--usx-color-on-surface);
  font-size: 16px;
  outline: none;
}

.wiki-search-modal__filters {
  display: flex;
  gap: 6px;
  padding: 8px 16px;
  background: var(--usx-color-background);
  border-bottom: 1px solid var(--usx-color-border-light);
  overflow-x: auto;
}

.wiki-filter-pill {
  background: transparent;
  border: 1px solid transparent;
  color: var(--usx-color-on-surface-muted);
  border-radius: 14px;
  padding: 3px 10px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.15s ease;
}

.wiki-filter-pill:hover {
  background: color-mix(in srgb, var(--usx-color-on-surface) 5%, transparent);
  color: var(--usx-color-on-surface);
}

.wiki-filter-pill--active {
  background: color-mix(in srgb, var(--usx-color-info) 15%, transparent);
  border-color: color-mix(in srgb, var(--usx-color-info) 40%, transparent);
  color: var(--usx-color-info);
  font-weight: 600;
}

.wiki-search-modal__results {
  max-height: 420px;
  min-height: 180px;
  overflow-y: auto;
  padding: 8px 0;
}

.wiki-search-loading,
.wiki-search-empty,
.wiki-search-hint {
  padding: 32px 24px;
  text-align: center;
  color: var(--usx-color-on-surface-muted);
}

.wiki-search-empty p {
  margin: 8px 0 4px;
  color: var(--usx-color-on-surface);
  font-size: 14px;
}

.wiki-search-hint p {
  margin-bottom: 12px;
  font-size: 13px;
  color: var(--usx-color-on-surface-muted);
  line-height: 1.5;
}

.wiki-search-quick-tags {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  flex-wrap: wrap;
}

.quick-tag {
  background: var(--usx-color-surface-variant);
  border: 1px solid var(--usx-color-border);
  color: var(--usx-color-primary);
  border-radius: 4px;
  padding: 2px 8px;
  font-size: 11px;
  cursor: pointer;
}

.quick-tag:hover {
  background: color-mix(in srgb, var(--usx-color-info) 15%, transparent);
}

.wiki-results-list {
  list-style: none;
  padding: 0;
  margin: 0;
}

.wiki-result-item {
  padding: 10px 18px;
  border-bottom: 1px solid color-mix(in srgb, var(--usx-color-on-surface) 4%, transparent);
  transition: background 0.12s ease;
}

.wiki-result-open {
  display: grid;
  width: 100%;
  gap: 4px;
  text-align: left;
  white-space: normal;
}

.wiki-result-item:hover,
.wiki-result-item--selected {
  background: color-mix(in srgb, var(--usx-color-info) 10%, transparent);
}

.wiki-result-item__top {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.wiki-result-item__title {
  font-weight: 600;
  color: var(--usx-color-on-surface);
  font-size: 14px;
}

.wiki-result-item__badge {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface-muted);
  border: 1px solid var(--usx-color-border);
  text-transform: uppercase;
}

.wiki-result-item__snippet {
  margin: 0;
  font-size: 12px;
  color: var(--usx-color-on-surface-muted);
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.wiki-result-item__meta {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--usx-color-on-surface-muted);
}

.wiki-result-item__path {
  font-family: monospace;
}

.wiki-search-modal__footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 18px;
  background: var(--usx-color-background);
  border-top: 1px solid var(--usx-color-border);
  font-size: 11px;
  color: var(--usx-color-on-surface-muted);
}

.footer-left {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--usx-color-success);
}

.footer-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.wiki-kbd-mini {
  display: inline-block;
  padding: 1px 4px;
  font-size: 9px;
  font-family: inherit;
  font-weight: 600;
  background: color-mix(in srgb, var(--usx-color-on-surface) 8%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-on-surface) 12%, transparent);
  border-radius: 3px;
  margin-right: 4px;
}
</style>

<style scoped>
.local-wiki-reader--zen { position: fixed; inset: 0; z-index: 1000; width: 100%; height: 100%; background: var(--usx-color-background); }
.wiki-toolbar { flex-wrap: wrap; font-family: var(--usx-font-family-sans, Inter, sans-serif); }
.wiki-reading-nav { display: flex; align-items: center; gap: var(--usx-spacing-xs); white-space: nowrap; font-size: var(--usx-font-size-sm); }
.wiki-reading-nav .usx-btn { padding: var(--usx-spacing-xs); }
.wiki-prose { max-width: 72ch; line-height: 1.7; text-align: left; }

.wiki-toolbar { display: flex; align-items: center; flex-wrap: nowrap; box-sizing: border-box; height: 44px; min-height: 44px; flex-shrink: 0; gap: 8px; margin: 0; padding: 6px 8px; font-size: var(--usx-font-size-sm); line-height: 1; }
.wiki-toolbar__left, .wiki-toolbar__right, .wiki-reading-nav, .wiki-font-toggle { display: inline-flex; align-items: center; flex: 0 0 auto; gap: 4px; min-height: 0; height: 32px; margin: 0; padding: 0; border: 0; border-radius: 0; background: transparent; box-shadow: none; }
.wiki-toolbar__center { flex: 1 1 auto; min-width: 0; margin: 0; padding: 0; overflow: hidden; }
.wiki-meta { min-width: 0; margin: 0; padding: 0; }
.wiki-meta__title { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: inherit; line-height: 1.3; }
.wiki-meta__reading-time { display: none; }
.wiki-toolbar button.usx-btn { display: inline-flex; align-items: center; justify-content: center; flex: 0 0 auto; gap: 4px; box-sizing: border-box; height: 32px; min-height: 32px; margin: 0; padding: 0 8px; border: 0; border-radius: var(--usx-radius-sm); background: transparent; color: var(--usx-color-on-surface-muted); box-shadow: none; font: inherit; line-height: 1; white-space: nowrap; }
.wiki-toolbar button.usx-btn:hover { background: var(--usx-color-surface-variant); }
.wiki-toolbar button.wiki-btn--active { background: var(--usx-color-surface-variant); color: var(--usx-color-primary); }
.wiki-toolbar button:focus-visible { outline: 2px solid var(--usx-color-primary); outline-offset: -2px; }
.wiki-toolbar :deep(.u-icon) { width: 18px; height: 18px; font-size: 18px; line-height: 1; }
.wiki-toolbar .wiki-kbd { margin: 0; padding: 2px 4px; font-size: var(--usx-font-size-xs); line-height: 1; }
@media (max-width: 60rem) { .wiki-toolbar .wiki-btn__text, .wiki-search-trigger__text, .wiki-toolbar .wiki-kbd { display: none; } }
@media (max-width: 30rem) { .wiki-toolbar { gap: 4px; } .wiki-toolbar__center { display: none; } .wiki-toolbar__right { margin-left: auto; } .wiki-toolbar button.usx-btn { padding-inline: 5px; } }

.wiki-content { min-width: 0; padding: 0; }
.wiki-content .wiki-article { box-sizing: border-box; width: 100%; max-width: none; margin: 0; border-radius: 0; padding: var(--usx-spacing-md); }

.wiki-toc ul, .wiki-toc ol, .wiki-toc li { list-style: none; }
.wiki-toc li::marker { content: ""; }

.wiki-reader-actions { position: relative; margin: 0; padding: 0; border: 0; }
.wiki-reader-actions summary { list-style: none; display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; min-height: 32px; padding: 0; margin: 0; border: 0; }
.wiki-reader-actions summary::-webkit-details-marker { display: none; }
.wiki-reader-actions__menu { position: absolute; top: 100%; right: 0; width: min(18rem, 70vw); padding: 8px; background: var(--usx-color-surface); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-sm); box-shadow: var(--usx-shadow-lg); z-index: var(--usx-z-index-dropdown, 100); }
.wiki-reader-actions__menu .wiki-federation-toolbar, .wiki-reader-actions__menu .wiki-fed-actions { display: grid; gap: 4px; padding: 0; margin: 0; border: 0; background: transparent; }
.wiki-reader-actions__menu .usx-btn { width: 100%; height: auto; min-height: 32px; justify-content: flex-start; text-align: left; padding: 6px 8px; white-space: normal; }
.wiki-toolbar__right > .wiki-btn { width: 32px; padding: 0; justify-content: center; }
.wiki-toolbar [aria-pressed="true"] { color: var(--usx-color-primary); }
</style>
