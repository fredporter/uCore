<template>
  <div
    class="surface"
    :class="{
      'surface--tab-nav-vertical': shell.tabOrientation === 'vertical',
    }"
  >
    <SurfaceTabNav
      v-model="activeTab"
      :tabs="visibleSystemTabs"
      :orientation="shell.tabOrientation"
      @toggle-orientation="shell.toggleTabOrientation()"
    />
    <div class="surface__content">
      <div v-if="currentTab === 'preferences'" class="settings-grid">
        <section v-if="!showLocalModels" class="system-panel settings-card" aria-labelledby="preferences-heading">
          <div class="settings-heading"><h2 id="preferences-heading" class="surface__panel-title">Settings</h2><button class="usx-btn" @click="router.push('/setup')">User Setup Story</button></div>
          <div class="system-settings-form">
            <fieldset class="preferences-fields">
              <legend>Appearance</legend>
              <label class="settings-row settings-row--stacked settings-row--checkbox">
                <input type="checkbox" :checked="preferences.advancedView" @change="preferences.setAdvancedView(($event.target as HTMLInputElement).checked)" />
                <span>Show Advanced <code class="variable-code">$ADVANCED_VIEW</code></span>
                <small>Show advanced settings, diagnostics, configuration and administration options.</small>
              </label>
              <label class="settings-row settings-row--stacked">
                <span>Color scheme <code class="variable-code">$THEME_MODE</code></span>
                <USelectChevron>
                  <select :value="preferences.themeMode" @change="preferences.setThemeMode(($event.target as HTMLSelectElement).value as 'light' | 'dark' | 'auto')">
                    <option value="dark">Dark</option>
                    <option value="light">Light</option>
                    <option value="auto">Automatic</option>
                  </select>
                </USelectChevron>
                <small>Choose color scheme or follow system preference.</small>
              </label>
              <label class="settings-row settings-row--stacked">
                <span>Interface font</span>
                <USelectChevron>
                  <select :value="preferences.fontStyle" @change="preferences.setFontStyle(($event.target as HTMLSelectElement).value as FontStyle)">
                    <option value="inter">Inter</option>
                    <option value="system">System sans</option>
                    <option value="mono">Monospace</option>
                  </select>
                </USelectChevron>
              </label>
              <label class="settings-row settings-row--stacked">
                <span>Reading font <code class="variable-code">$READING_FONT</code></span>
                <USelectChevron>
                  <select :value="preferences.readingFont" @change="preferences.setReadingFont(($event.target as HTMLSelectElement).value as ReadingFont)">
                    <option value="serif">Serif</option>
                    <option value="sans">Sans</option>
                    <option value="mono">Mono</option>
                  </select>
                </USelectChevron>
                <small>Font family for standalone readers.</small>
              </label>
              <label class="settings-row settings-row--stacked">
                <span>Terminology pack <code class="variable-code">$TERMINOLOGY</code></span>
                <USelectChevron>
                  <select v-model="preferences.terminologyPack">
                    <option v-for="(label, pack) in terminologyPacks" :key="pack" :value="pack">{{ label }}</option>
                  </select>
                </USelectChevron>
                <small>Terminology set for UI labels.</small>
              </label>
              <label class="settings-row settings-row--stacked">
                <span>Text size <code class="variable-code">$FONT_SIZE</code></span>
                <input type="number" min="12" max="24" :value="preferences.fontSize" @change="preferences.setFontSize(Number(($event.target as HTMLInputElement).value))" />
                <small>Base font size in pixels (12-24).</small>
              </label>
            </fieldset>
            <RouterLink class="usx-btn" to="/system?tab=preferences&section=ollama-models">
              <UIcon name="storage" aria-hidden="true" /> Ollama model library
            </RouterLink>
          </div>
          <p v-if="preferences.syncError" role="status">{{ preferences.syncError }} · Settings are kept on this device.</p>
        </section>
        <div class="system-panel" :class="showLocalModels ? 'settings-card--wide' : 'settings-card'">
          <LocalAssistantPanel settings-only :models-only="showLocalModels" />
        </div>
        <section v-if="!showLocalModels" class="system-readiness system-panel settings-card" aria-labelledby="readiness-heading">
          <div class="system-readiness-head">
            <h2 id="readiness-heading" class="surface__panel-title">Capability Readiness</h2>
            <div class="readiness-status">
              <UBadge v-if="readinessLoading" type="info" size="sm"
                >checking</UBadge
              >
              <UBadge v-else-if="readinessError" type="warning" size="sm"
                >unavailable</UBadge
              >
              <UBadge
                v-else-if="readinessBlockedCount > 0"
                type="warning"
                size="sm"
                >repair required</UBadge
              >
              <UBadge v-else type="info" size="sm">ready</UBadge>
              <button type="button" class="usx-btn settings-icon-button" aria-label="Re-check readiness"
                title="Re-check readiness" :disabled="readinessLoading || repairingOpenRouter" @click="refreshReadiness">
                <UIcon name="refresh" aria-hidden="true" />
              </button>
            </div>
          </div>

          <p class="system-muted-copy" v-if="readinessLoading">
            Running startup preflight snapshot...
          </p>
          <p class="system-muted-copy" v-else-if="readinessError">
            {{ readinessError }}
          </p>

          <div v-else-if="readinessSnapshot" class="system-readiness-summary">
            <span>Checked: {{ readinessSnapshot.count }}</span>
            <span>Blocked: {{ readinessBlockedCount }}</span>
          </div>

          <ul
            v-if="!readinessLoading && blockedCapabilities.length > 0"
            class="system-readiness-list"
          >
            <li
              v-for="cap in blockedCapabilities.slice(0, 4)"
              :key="cap.capability"
              class="system-readiness-item"
            >
              <span class="system-readiness-cap">{{ cap.capability }}</span>
              <span class="system-readiness-action">
                {{
                  cap.repair?.[0]?.action ||
                  "Complete repair steps and re-check."
                }}
              </span>
            </li>
          </ul>

          <div class="system-readiness-summary">
            <span>Ollama: {{ checkingOllama ? "checking" : ollama?.online ? `online · ${ollama.models.length} installed models` : "unavailable" }}</span>
            <span>OpenRouter (optional): {{ openRouterReadiness?.ready ? "configured" : openRouterReadiness ? "setup needed" : "not checked" }}</span>
          </div>
          <p class="system-muted-copy">Provider checks report host availability and configuration. They do not verify uCode+ inference.</p>
          <form class="readiness-repair" @submit.prevent="saveOpenRouterModel">
            <label for="openrouter-model">OpenRouter model</label>
            <USelectChevron>
              <select id="openrouter-model" v-model="openRouterModel" :disabled="loadingOpenRouterModel || repairingOpenRouter">
                <option :value="FREE_OPENROUTER_MODEL">Auto select · openrouter/free</option>
                <option v-if="savedOpenRouterModel && savedOpenRouterModel !== FREE_OPENROUTER_MODEL && !openRouterModels.some(model => model.id === savedOpenRouterModel)" :value="savedOpenRouterModel">
                  {{ savedOpenRouterModel }} (saved)
                </option>
                <optgroup v-if="openRouterModels.length" label="Manual selection">
                  <option v-for="model in openRouterModels" :key="model.id" :value="model.id">{{ model.id }}{{ model.cost ? ` · ${model.cost}` : '' }}</option>
                </optgroup>
              </select>
            </USelectChevron>
            <button class="usx-btn settings-icon-button" type="submit" aria-label="Save model and re-check readiness"
              title="Save model and re-check readiness" :disabled="loadingOpenRouterModel || repairingOpenRouter">
              <UIcon name="save" aria-hidden="true" />
            </button>
            <p v-if="openRouterModelsError" class="system-muted-copy" role="status">{{ openRouterModelsError }}</p>
            <p v-if="openRouterRepairError" role="alert">{{ openRouterRepairError }}</p>
          </form>
        </section>
        <template v-if="showAdvancedSettings && !showLocalModels">
          <section class="system-panel settings-card" aria-labelledby="device-settings-heading">
            <h2 id="device-settings-heading" class="surface__panel-title">Device</h2>
            <p v-if="installVariablesError" class="system-muted-copy" role="status">{{ installVariablesError }}</p>
            <button v-if="installVariablesError" type="button" class="usx-btn" :disabled="loadingInstallVariables" @click="fetchVariables">
              <UIcon name="refresh" /> Retry device details
            </button>
            <div class="system-settings-form">
              <div v-if="installVariables.hostname" class="settings-row"><span>Hostname</span><output>{{ installVariables.hostname }}</output></div>
              <div v-if="installVariables.platform" class="settings-row"><span>Platform</span><output>{{ installVariables.platform }}</output></div>
              <div class="settings-row"><span>Timezone</span><output>{{ deviceTimezone }}</output></div>
            </div>
            <button type="button" class="usx-btn" @click="activeTab = 'identity'"><UIcon name="person" />Profiles</button>

          </section>
          <section class="system-panel settings-card" aria-labelledby="vault-paths-heading">
            <div class="settings-heading">
              <h2 id="vault-paths-heading" class="surface__panel-title">Vault Paths</h2>
              <button type="button" class="usx-btn settings-icon-button" aria-label="Reload vault paths"
                title="Reload vault paths" :disabled="loadingVaultPaths || savingVaultPaths" @click="fetchVaultPaths">
                <UIcon name="refresh" aria-hidden="true" />
              </button>
            </div>
            <p class="system-muted-copy">Configure the personal, shared, and public content roots. Changes are applied when uCore restarts.</p>
            <p v-if="vaultPathsError" class="profile-error" role="alert">{{ vaultPathsError }}</p>
            <div class="system-settings-form">
              <label class="settings-row settings-row--stacked"><span>Personal vault</span><input v-model="vaultPaths.user" :disabled="loadingVaultPaths || savingVaultPaths" autocomplete="off" /></label>
              <label class="settings-row settings-row--stacked"><span>Shared vault root</span><input v-model="vaultPaths.shared" :disabled="loadingVaultPaths || savingVaultPaths" autocomplete="off" /></label>
              <label class="settings-row settings-row--stacked"><span>Public vault root</span><input v-model="vaultPaths.public" :disabled="loadingVaultPaths || savingVaultPaths" autocomplete="off" /></label>
            </div>
            <p v-if="vaultEnvironmentOverrides.length" class="system-muted-copy">Environment override{{ vaultEnvironmentOverrides.length === 1 ? '' : 's' }} active: {{ vaultEnvironmentOverrides.join(', ') }}. Those values take precedence after restart.</p>
            <p v-if="vaultPathsSaved" class="system-muted-copy" role="status">{{ vaultPathsSaved }}</p>
            <div class="profile-card-actions">
              <button type="button" class="usx-btn" :disabled="loadingVaultPaths || savingVaultPaths" @click="resetVaultPaths"><UIcon name="restart_alt" /> Reset form</button>
              <button type="button" class="usx-btn" :disabled="loadingVaultPaths || savingVaultPaths" @click="saveVaultPaths"><UIcon name="save" /> {{ savingVaultPaths ? 'Saving…' : 'Save vault paths' }}</button>
            </div>
          </section>
          <section class="system-panel settings-card" aria-labelledby="ollama-status-heading">
            <div class="settings-heading">
              <h2 id="ollama-status-heading" class="surface__panel-title">Ollama</h2>
              <button type="button" class="usx-btn settings-icon-button" aria-label="Check Ollama"
                title="Check Ollama" :disabled="checkingOllama" @click="fetchOllamaStatus">
                <UIcon name="refresh" aria-hidden="true" />
              </button>
            </div>
            <p class="system-muted-copy" role="status">{{ checkingOllama ? 'Checking Ollama…' : ollama?.online ? 'Running locally' : 'Ollama is unavailable' }}</p>
            <p v-if="ollama?.online" class="system-muted-copy">{{ ollama.models.length }} models installed</p>
            <div class="ollama-model-field">
              <label class="settings-row settings-row--stacked">
                <span id="ollama-model-picker-label">Browse installed model</span>
                <USelectChevron>
                  <select aria-labelledby="ollama-model-picker-label"
                    :disabled="checkingOllama || !ollama?.online || !ollama.models.length"
                    @change="openOllamaModel(($event.target as HTMLSelectElement).value)">
                    <option value="" selected disabled>Choose a model</option>
                    <option v-for="model in ollama?.models" :key="model.name" :value="model.name">{{ model.name }}</option>
                  </select>
                </USelectChevron>
              </label>
            </div>
          </section>

        </template>
        <template v-if="showSecretStore">
          <section id="secret-store" class="system-panel settings-card" aria-labelledby="secret-store-heading">
            <h2 id="secret-store-heading" class="surface__panel-title">Secret Store</h2>
            <p class="system-muted-copy">
              Encrypted secret storage. Values are masked by default.
            </p>
            <h4 class="system-section-title">GitHub integration token</h4>
            <p class="system-muted-copy">{{ loadingSecrets ? 'Loading credentials…' : secrets.some(secret => secret.key === 'GITHUB_TOKEN') ? 'GitHub token stored. Connection status is unverified.' : 'Add a token for uCore integrations.' }}</p>
            <p class="system-muted-copy">Git pushes use the credentials configured in your development environment.</p>
            <p v-if="secretSaveError" class="system-muted-copy" role="alert">{{ secretSaveError }}</p>
            <p v-if="secretSaved" class="system-muted-copy" role="status">{{ secretSaved }}</p>
            <button type="button" class="usx-btn" @click="newSecretKey = 'GITHUB_TOKEN'; newSecretValue = ''; showAddSecret = true"><UIcon name="key" />Set GitHub token</button>
            <p class="system-muted-copy">GitHub Actions uses the uCore host’s GitHub CLI session. Check it on the host with <code>gh auth status</code>.</p>
            <button
              type="button"
              class="usx-btn"
              :aria-expanded="showGitHubActions"
              aria-controls="github-actions-settings"
              @click="toggleGitHubActions"
            >
              {{ showGitHubActions ? 'Hide GitHub Actions' : 'Show GitHub Actions' }}
            </button>
            <div id="github-actions-settings" v-show="showGitHubActions">
              <GitHubCIPanel v-if="showGitHubActions" />
            </div>
            <div class="system-secrets-actions">
              <button class="system-action-btn" @click="showAddSecret = true">
                + Add Secret
              </button>
              <button class="system-action-btn" @click="importSecretsFromEnv">
                ↳ Import from Env
              </button>
            </div>
            <div v-if="showAddSecret" class="system-add-secret-form">
              <input
                v-model="newSecretKey"
                placeholder="SECRET_NAME"
                class="system-var-input"
              />
              <input
                v-model="newSecretValue"
                placeholder="secret value"
                type="password"
                class="system-var-input"
              />
              <button class="system-save-btn" :disabled="savingSecret || !newSecretKey.trim() || !newSecretValue.trim()" @click="addSecret">{{ savingSecret ? 'Saving…' : 'Save' }}</button>
              <button class="system-edit-btn" @click="showAddSecret = false">
                Cancel
              </button>
            </div>
            <div v-if="loadingSecrets" class="system-loading">
              Loading secrets...
            </div>
            <div v-else class="system-table-wrap">
              <table class="system-table">
                <thead>
                  <tr>
                    <th>Key</th>
                    <th>Value</th>
                    <th>Scope</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="secret in secrets" :key="secret.key">
                    <td>
                      <span class="system-secret-key">{{ secret.key }}</span>
                    </td>
                    <td>
                      <span class="system-secret-value">{{
                        revealingSecret === secret.key ? secret.value : "••••••••"
                      }}</span>
                    </td>
                    <td>
                      <UBadge type="info" size="sm">{{ secret.scope }}</UBadge>
                    </td>
                    <td class="system-secret-actions">
                      <button
                        class="system-edit-btn"
                        @click="toggleRevealSecret(secret.key)"
                      >
                        Reveal
                      </button>
                      <button
                        class="system-delete-btn"
                        @click="deleteSecret(secret.key)"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

        </template>
      </div>
      <div v-if="currentTab === 'skills'" class="system-panel system-tab-shell">
        <SkillsSettingsPanel />
        <details class="system-skill-tools"><summary>Skill tools</summary><WorkflowSkillsPanel /></details>
      </div>
      <div v-if="currentTab === 'advanced'" class="system-panel system-tab-shell">
        <AdvancedToolsPanel />
      </div>
      <LocalAssistantPanel v-if="currentTab === 'assistant'" />
      <div v-if="currentTab === 'interests'" class="system-panel system-tab-shell">
        <InterestsSettingsPanel />
      </div>
      <ConnectionSettingsPanel v-if="currentTab === 'connections'" feeds />
      <SocialConnectPanel v-if="currentTab === 'social-connect'" />
      <!-- Pages Browser -->
      <div v-if="currentTab === 'pages'" class="system-panel system-tab-shell">
        <h3 class="surface__panel-title">System Pages</h3>
        <p class="system-muted-copy">Browse S-pages.</p>

        <div class="system-pages-grid">
          <button
            v-for="page in allPages"
            :key="page.id"
            class="system-page-card"
            type="button"
            @click="navigateToPage(page.id)"
          >
            <UIcon :name="page.icon" />
            <span class="system-page-id">{{ page.id }}</span>
            <span class="system-page-title">{{ page.title }}</span>
          </button>
        </div>
        <p v-if="allPages.length === 0" class="system-muted-copy">
          No pages found.
        </p>

        <div class="system-runtime-redirect surface__panel">
          <h4 class="system-section-title">Runtime Operations</h4>
          <p class="system-muted-copy">
            Check service health and logs in Server.
          </p>
          <div class="system-runtime-actions">
            <button
              class="usx-btn system-action-btn"
              @click="goTo('/server')"
            >
              Open Server Overview
            </button>
            <button
              class="usx-btn system-action-btn"
              @click="goTo('/server?tab=services')"
            >
              Open Server Services
            </button>
            <button
              class="usx-btn system-action-btn"
              @click="goTo('/snackbar?tab=automation')"
            >
              Open Snackbar Routines
            </button>
          </div>
        </div>
      </div>

      <!-- User Settings & Identity -->
      <div
        v-if="currentTab === 'identity'"
        class="settings-grid profile-grid"
      >
        <section class="system-panel settings-card" aria-labelledby="profile-card-heading">
          <h2 id="profile-card-heading" class="surface__panel-title">Profile</h2>
          <div class="system-settings-form">
            <div class="settings-row"><label for="profile-name">Username</label><input id="profile-name" type="text" v-model="userSettings.displayName" /></div>
            <div v-if="canRenameDevice" class="settings-row"><label for="profile-device-name">Device name</label><input id="profile-device-name" type="text" v-model="userSettings.deviceName" :placeholder="installationName" maxlength="100" /></div>
            <div class="settings-row">
              <label for="profile-role">Role</label>
              <select id="profile-role" v-model="userSettings.publishingRole" :disabled="!identityStore.canGrantRevoke">
                <option v-for="role in ROLE_OPTIONS" :key="role" :value="role.toLowerCase()">{{ role }}</option>
              </select>
            </div>
            <div class="settings-row"><label>Location</label><output>{{ profileLocation || 'Set in Setup Story' }}</output></div>
            <div v-if="identityStore.identity?.user_id" class="settings-row"><span>User UID</span><output class="profile-id">{{ identityStore.identity.user_id }}</output></div>
            <div v-if="identityStore.profiles.length>1" class="settings-row"><label for="profile-switch">Switch profile</label><select id="profile-switch" :value="identityStore.activeProfileId" @change="identityStore.switchProfile(($event.target as HTMLSelectElement).value)"><option v-for="profile in identityStore.profiles" :key="profile.id" :value="profile.id">{{ profile.name }}</option></select></div>
            <div class="settings-row">
              <label>Authentication</label>
              <div class="profile-auth-row">
                <span class="profile-auth-status" :class="identityStore.authenticated ? 'profile-auth-status--signed-in' : 'profile-auth-status--signed-out'">
                  {{ identityStore.authenticated ? 'Signed in' : 'Signed out' }}
                </span>
                <button
                  v-if="identityStore.authenticated"
                  type="button"
                  class="usx-btn usx-btn--secondary"
                  @click="identityStore.logout()"
                >
                  Log Out
                </button>
                <button
                  v-else
                  type="button"
                  class="usx-btn usx-btn--primary"
                  @click="identityStore.login('default')"
                >
                  Log In
                </button>
              </div>
            </div>
            <div class="settings-row">
              <label for="profile-email">Email</label>
              <input
                id="profile-email"
                type="email"
                v-model="userSettings.email"
                placeholder="user@example.com"
              />
            </div>
          </div>
          <p v-if="profileError" role="alert" class="profile-error">{{ profileError }}</p>
          <p v-if="profileSaved" role="status">Profile saved.</p>
          <div class="profile-card-actions">
            <button
              class="usx-btn system-save-settings-btn"
              :disabled="savingProfile || !identityStore.authenticated"
              @click="saveUserSettings(false)"
            >{{ savingProfile ? "Saving…" : "Save Profile" }}</button>
            <button
              class="usx-btn system-save-settings-btn"
              :disabled="savingProfile || !identityStore.authenticated"
              @click="saveUserSettings(true)"
            >
              <UIcon name="arrow_forward" />{{ savingProfile ? "Saving…" : "Save and Open Setup Story" }}
            </button>
          </div>
        </section>
        <section class="system-panel settings-card" aria-labelledby="installation-card-heading">
          <div class="settings-heading">
            <h2 id="installation-card-heading" class="surface__panel-title">Installation</h2>
            <button type="button" class="usx-btn" :disabled="loadingMachineHealth" @click="refreshInstallation">
              <UIcon name="refresh" aria-hidden="true" /> Refresh
            </button>
          </div>
          <dl class="installation-details">
            <dt>Devicename</dt><dd>{{ installationName || (loadingInstallVariables ? 'Loading…' : 'Unavailable') }}</dd>
            <template v-if="identityStore.identity?.install_id">
              <dt>Device UID:</dt><dd>{{ identityStore.identity.install_id }}</dd>
            </template>
            <dt>Device timezone</dt><dd>{{ deviceTimezone }}</dd>
            <dt>Platform</dt><dd>{{ machineHealth?.platform || installVariables.platform || 'Unavailable' }} {{ installVariables.platform_release }}</dd>
            <dt>Architecture</dt><dd>{{ machineHealth?.machine || installVariables.architecture || 'Unavailable' }}</dd>
            <template v-if="machineHealth?.version">
              <dt>uCore version</dt><dd>{{ machineHealth.version }}</dd>
            </template>
          </dl>
          <h3 class="system-section-title">System health</h3>
          <p v-if="loadingMachineHealth && !machineHealth" class="system-muted-copy" role="status">Checking system health…</p>
          <p v-if="machineHealthError" class="system-muted-copy" role="status">{{ machineHealthError }}</p>
          <dl v-if="machineHealth" class="installation-details">
            <dt>uCore service</dt><dd>{{ machineHealth.services?.ucore === 'running' ? 'Running' : 'Unknown' }}</dd>
            <dt>Ollama service</dt><dd>{{ machineHealth.services?.ollama === 'running' ? 'Running' : machineHealth.services?.ollama === 'stopped' ? 'Stopped' : 'Unknown' }}</dd>
            <dt>CPU load</dt><dd>{{ cpuLoad }}</dd>
            <dt>Active memory</dt><dd>{{ activeMemory }}</dd>
            <dt>Disk available</dt><dd>{{ machineHealth.resources?.disk?.free || 'Unavailable' }}</dd>
          </dl>
        </section>
        <template v-if="identityStore.authenticated">
          <OAuthSettingsPanel purpose="gmail" class="system-panel settings-card settings-card--oauth" />
          <OAuthSettingsPanel purpose="workspace" class="system-panel settings-card settings-card--oauth" />
          <section class="system-panel settings-card" aria-labelledby="github-profile-heading">
            <h2 id="github-profile-heading" class="surface__panel-title">GitHub</h2>
            <a class="usx-btn" href="https://github.com/login" target="_blank" rel="noopener noreferrer">
              <UIcon name="open_in_new" aria-hidden="true" /> Sign in to GitHub
            </a>
            <p class="system-muted-copy">For Git and Actions on this device, sign in on the host with <code>gh auth login</code>.</p>
            <p class="system-muted-copy">{{ loadingSecrets ? 'Checking API token…' : secrets.some(secret => secret.key === 'GITHUB_TOKEN') ? 'API token stored in Secret Store.' : 'Add an API token for uCore integrations.' }}</p>
            <form @submit.prevent="saveGitHubProfileToken">
              <label for="profile-github-token">GitHub API token</label>
              <div class="profile-card-actions">
                <input id="profile-github-token" v-model="profileGitHubToken" type="password" autocomplete="new-password" />
                <button type="submit" class="usx-btn" :disabled="savingSecret || !profileGitHubToken.trim()">
                  <UIcon name="key" aria-hidden="true" /> Save token
                </button>
              </div>
            </form>
            <p v-if="secretSaveError" class="system-muted-copy" role="alert">{{ secretSaveError }}</p>
            <p v-if="secretSaved" class="system-muted-copy" role="status">{{ secretSaved }}</p>
            <a class="usx-btn" href="https://github.com/settings/keys" target="_blank" rel="noopener noreferrer">
              <UIcon name="key" aria-hidden="true" /> Manage SSH keys
            </a>
          </section>
        </template>
        <section v-if="identityStore.authenticated" class="system-panel settings-card" aria-labelledby="google-editors-heading">
          <h2 id="google-editors-heading" class="surface__panel-title">Google editors</h2>
          <p class="system-muted-copy">{{ editorAccount || 'Connect a Google account' }}</p>
          <RouterLink class="usx-btn" to="/system?tab=connections"><UIcon name="link" /> Manage Google OAuth</RouterLink>
          <div>
            <p>Sign into your Google account in the browser. To install a web app, open it and use your browser’s install or add-to-dock command.</p>
            <a v-for="app in googleEditors" :key="app.path" class="usx-btn"
              :href="`https://docs.google.com/${app.path}/?authuser=${encodeURIComponent(editorAccount || userSettings.email)}`"
              target="_blank" rel="noopener noreferrer"><UIcon name="open_in_new" /> {{ app.label }}</a>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<script lang="ts">
import type { TabDef } from "../../skills/molecules/SurfaceTabNav.vue";

export const SYSTEM_TABS: TabDef[] = [
  { id: "preferences", label: "Settings", icon: "tune" },
  { id: "interests", label: "Interests", icon: "interests" },
  { id: "connections", label: "Feeds", icon: "rss_feed" },
  { id: "skills", label: "Skills", icon: "extension" },
  { id: "advanced", label: "Advanced tools", icon: "hub" },
  { id: "assistant", label: "Assistant", icon: "chat" },
  { id: "pages", label: "Pages", icon: "dashboard" },
  { id: "identity", label: "Profiles", icon: "person" },
  { id: "social-connect", label: "uSocial", icon: "share" },
];
</script>

<script setup lang="ts">
import { computed, ref, reactive, watch, onMounted } from "vue";
import SkillsSettingsPanel from "./SkillsSettingsPanel.vue";
import AdvancedToolsPanel from "./AdvancedToolsPanel.vue";
import LocalAssistantPanel from "../snackbar/panels/LocalAssistantPanel.vue";
import WorkflowSkillsPanel from "../workflow/panels/WorkflowSkillsPanel.vue";
import GitHubCIPanel from "./GitHubCIPanel.vue";
import OAuthSettingsPanel from "./OAuthSettingsPanel.vue";
import { useRouter, useRoute } from "vue-router";
import { terminologyPacks, useSettingsStore, type FontStyle, type ReadingFont } from "../../stores/settings";
import { useShellStore } from "../../stores/shell";
import { useIdentityStore, ROLE_OPTIONS } from "../../stores/identity";
import { SNACKBAR_BASE, UCORE_BASE } from "../../api/base";
import {
  getCapabilitiesReadiness,
  type CapabilityReadinessSnapshot,
  type CapabilityPreflightResult,
} from "../../api/preflight";
import ConnectionSettingsPanel from "./ConnectionSettingsPanel.vue";
import InterestsSettingsPanel from "./InterestsSettingsPanel.vue";
import SocialConnectPanel from "./SocialConnectPanel.vue";
import UIcon from "../../skills/atoms/UIcon.vue";
import USelectChevron from "../../skills/atoms/USelectChevron.vue";
import UBadge from "../../skills/atoms/UBadge.vue";
import SurfaceTabNav from "../../skills/molecules/SurfaceTabNav.vue";

const API_BASE = SNACKBAR_BASE;
const route = useRoute();
const router = useRouter();
const shell = useShellStore();
const identityStore = useIdentityStore();
const preferences = useSettingsStore();
// K09: admin surfaces are capability-gated, never display-gated. The
// ``pages`` (Wizard workspace) tab requires the server-granted
// manage_applications capability; ``advancedView`` remains a display
// preference only and grants nothing (a Knight toggling Advanced sees no
// Wizard tab; a Wizard in calm view loses nothing). The K13
// ``advanced`` catalogue tab is visible to every authenticated profile
// (labels are information; each row's owning action keeps its own
// server gate), again independent of ``advancedView``.
const visibleSystemTabs = computed(() => SYSTEM_TABS.filter((tab) => {
  if (tab.id === 'pages') return identityStore.canManageSystem && identityStore.capabilities.manage_applications;
  return true;
}));

const LEGACY_SYSTEM_TABS: Record<string, string> = {
  "user-settings": "identity",
};
const currentTab = computed(() => {
  const routeTab = String(route.query.tab || "");
  const tab = LEGACY_SYSTEM_TABS[routeTab] || routeTab;
  return visibleSystemTabs.value.some(item => item.id === tab) ? tab : "preferences";
});
// Advanced *detail* (diagnostics/configuration display) still follows the
// display preference; no authority derives from it. Real actions inside
// remain server-enforced regardless of what is displayed.
const showAdvancedSettings = computed(() => currentTab.value === "preferences" && preferences.advancedView);
const showLocalModels = computed(() =>
  route.query.section === "ollama-models" || route.hash === "#ollama-model-library",
);
// Secret Store display follows the Advanced preference, but the section is
// only mounted for system-capable (Wizard) profiles (K09): a Knight with
// Advanced on sees detail, never the admin secret surface.
const showSecretStore = computed(() =>
  currentTab.value === "preferences" && !showLocalModels.value &&
  identityStore.canManageSystem &&
  (preferences.advancedView || route.hash === "#secret-store"),
);
function openOllamaModel(model: string) {
  if (model) void router.push({ path: "/system", query: { tab: "preferences", section: "ollama-models", model } });
}
const showGitHubActions = computed(() => route.query.provider === "github");
function toggleGitHubActions() {
  void router.replace({
    query: { ...route.query, provider: showGitHubActions.value ? undefined : "github" },
    hash: route.hash,
  });
}

const activeTab = computed({
  get: () => currentTab.value,
  set: (tab) => {
    if (route.query.tab === tab) return;
    const query = { ...route.query };
    if (tab !== "preferences" && query.provider === "github") delete query.provider;
    if (tab !== "preferences" && query.section === "ollama-models") {
      delete query.section;
      delete query.model;
    }
    void router.replace({ query: { ...query, tab } });

  },
});

// ── Pages ────────────────────────────────────────────────────────
const LOCAL_FALLBACK_PAGES = [
  { id: "S100", title: "Page Not Found", icon: "search_off" },
  { id: "S101", title: "Server Offline", icon: "cloud_off" },
  { id: "S300", title: "Internal Server Error", icon: "error" },
  { id: "S310", title: "Clipboard Full History", icon: "content_paste" },
  { id: "S320", title: "Access Restricted", icon: "lock" },
  { id: "S330", title: "Configuration Missing", icon: "settings" },
  { id: "S340", title: "Dependency Unavailable", icon: "link_off" },
  { id: "S500", title: "Service Crash Recovery", icon: "bug_report" },
  { id: "S600", title: "Help and Recovery", icon: "help" },
];
const allPages = ref<Array<{ id: string; title: string; icon: string }>>([]);
const readinessSnapshot = ref<CapabilityReadinessSnapshot | null>(null);
const readinessLoading = ref(false);
const readinessError = ref("");

const blockedCapabilities = computed<CapabilityPreflightResult[]>(() => {
  return (readinessSnapshot.value?.capabilities || []).filter(
    (cap) => !cap.ready && cap.capability !== "llm.openrouter",
  );
});

const openRouterReadiness = computed(() => readinessSnapshot.value?.capabilities.find(cap => cap.capability === "llm.openrouter"));

const readinessBlockedCount = computed(() => blockedCapabilities.value.length);

function navigateToPage(pageId: string) {
  router.push(`/system/${pageId.toLowerCase()}`);
}

function goTo(path: string) {
  router.push(path);
}

// ── Variables ────────────────────────────────────────────────────
const installVariables = ref<Record<string, string>>({});
const installationName = computed(() => identityStore.identity?.device_name ||
  installVariables.value.hostname?.trim().replace(/\.local$/i, ""));
// K09: device administration follows the server capability, not a raw role string.
const canRenameDevice = computed(() => identityStore.canManageSystem);
interface MachineHealth {
  platform?: string;
  machine?: string;
  version?: string;
  services?: { ucore?: string; ollama?: string };
  resources?: {
    cpu_count?: number;
    cpu_load_1m?: number;
    memory_active_mb?: number;
    disk?: { free?: string };
  };
}
const machineHealth = ref<MachineHealth | null>(null);
const machineHealthError = ref("");
const loadingMachineHealth = ref(false);
const cpuLoad = computed(() => {
  const resources = machineHealth.value?.resources;
  if (resources?.cpu_load_1m == null) return "Unavailable";
  return `${resources.cpu_load_1m.toFixed(2)} (1 min)${resources.cpu_count ? ` · ${resources.cpu_count} logical cores` : ""}`;
});
const activeMemory = computed(() => {
  const memory = machineHealth.value?.resources?.memory_active_mb;
  return memory != null && memory > 0 ? `${(memory / 1024).toFixed(1)} GiB` : "Unavailable";
});
const installVariablesError = ref("");
const loadingInstallVariables = ref(false);
type VaultPathKey = "user" | "shared" | "public";
type VaultPathConfiguration = {
  effective: Record<VaultPathKey, string>;
  persisted: Partial<Record<VaultPathKey, string>>;
  defaults: Record<VaultPathKey, string>;
  environment_overrides: Record<VaultPathKey, string | null>;
  restart_required: boolean;
};
const vaultPaths = reactive<Record<VaultPathKey, string>>({ user: "", shared: "", public: "" });
const vaultPathDefaults = ref<Record<VaultPathKey, string> | null>(null);
const vaultEnvironmentOverrides = ref<string[]>([]);
const loadingVaultPaths = ref(false);
const savingVaultPaths = ref(false);
const vaultPathsError = ref("");
const vaultPathsSaved = ref("");
const ollama = ref<{ online: boolean; models: { name: string }[] } | null>(null);
const checkingOllama = ref(false);

// ── Secrets ──────────────────────────────────────────────────────
interface SecretItem {
  key: string;
  scope: string;
  value: string;
}
const secrets = ref<SecretItem[]>([]);
const loadingSecrets = ref(true);
const revealingSecret = ref<string | null>(null);
const showAddSecret = ref(false);
const newSecretKey = ref("");
const newSecretValue = ref("");
const savingSecret = ref(false);
const secretSaveError = ref("");
const secretSaved = ref("");

function toggleRevealSecret(key: string) {
  if (revealingSecret.value === key) {
    revealingSecret.value = null;
  } else {
    revealingSecret.value = key;
  }
}

async function addSecret() {
  const key = newSecretKey.value.trim();
  const value = newSecretValue.value.trim();
  if (!key || !value || savingSecret.value) return;
  savingSecret.value = true;
  secretSaveError.value = "";
  secretSaved.value = "";
  try {
    const res = await fetch(`${API_BASE}/api/secrets/${encodeURIComponent(key)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value }),
    });
    if (!res.ok) {
      secretSaveError.value = `The secret could not be saved (HTTP ${res.status}). Check the local service and try again.`;
      return;
    }
    const existing = secrets.value.findIndex(secret => secret.key === key);
    const updated = { key, scope: secrets.value[existing]?.scope ?? "user", value: "••••••••" };
    if (existing < 0) secrets.value.push(updated);
    else secrets.value[existing] = updated;
    newSecretKey.value = "";
    newSecretValue.value = "";
    showAddSecret.value = false;
    secretSaved.value = `${key} saved to the uCore Secret Store.`;
  } catch {
    secretSaveError.value = "The local secret service is unavailable. Check the connection and retry.";
  } finally {
    savingSecret.value = false;
  }
}

const profileGitHubToken = ref("");
async function saveGitHubProfileToken() {
  newSecretKey.value = "GITHUB_TOKEN";
  newSecretValue.value = profileGitHubToken.value;
  profileGitHubToken.value = "";
  try {
    await addSecret();
  } finally {
    newSecretKey.value = "";
    newSecretValue.value = "";
  }
}

async function deleteSecret(key: string) {
  try {
    const res = await fetch(`${API_BASE}/api/secrets/${key}`, {
      method: "DELETE",
    });
    if (res.ok) {
      secrets.value = secrets.value.filter((s) => s.key !== key);
    }
  } catch {}
}

async function importSecretsFromEnv() {
  try {
    await fetch(`${API_BASE}/api/secrets/import-env`, { method: "POST" });
    await fetchSecrets();
  } catch {}
}

// ── User Settings ────────────────────────────────────────────────
const userSettings = reactive({
  displayName: "",
  deviceName: "",
  email: "",
  publishingRole: "knight",
});

const savingProfile = ref(false);
const profileError = ref("");
const profileSaved = ref(false);
const profileLocation = ref("");
const deviceTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
const profileRole = computed(() => {
  const role = identityStore.activeProfile?.role.toLowerCase();
  if (!identityStore.authenticated || !role) return "—";
  if (role === "wizard" || role === "owner") return "Wizard";
  if (role === "sorcerer" || role === "sorceror") return "Sorcerer";
  if (["knight", "user", "guest", "developer"].includes(role)) return "Knight";
  // Device-profile strings (crypt/drone/tomb) and retired ghost preview
  // to Knight for display (K09 D5); they are never human-role labels.
  if (["crypt", "drone", "tomb", "ghost"].includes(role)) return "Knight";
  return role;
});

// Canonical lowercase option values shown by the Role selector.
const ROLE_VALUES = ROLE_OPTIONS.map((role) => role.toLowerCase());
function normalizeRole(value: string): string {
  const role = String(value || "").toLowerCase();
  if (role === "sorceror") return "sorcerer";
  if (role === "owner") return "wizard";
  if (["user", "guest", "developer"].includes(role)) return "knight";
  return ROLE_VALUES.includes(role) ? role : "knight";
}

const editorAccount = ref("");
const googleEditors = [
  { path: "document", label: "Google Docs" },
  { path: "spreadsheets", label: "Google Sheets" },
  { path: "presentation", label: "Google Slides" },
];

watch([currentTab, () => identityStore.activeProfileId], async ([tab, profile], _old, onCleanup) => {
  editorAccount.value = "";
  profileLocation.value = "";
  userSettings.displayName = identityStore.activeProfile?.name || "";
  const loadedName = userSettings.displayName;
  userSettings.deviceName = identityStore.identity?.device_name || "";
  userSettings.email = "";
  userSettings.publishingRole = normalizeRole(profileRole.value);
  if (tab !== "identity" || !profile) return;
  const request = new AbortController();
  onCleanup(() => request.abort());
  try {
    const response = await fetch(`${UCORE_BASE}/api/connections`, { signal: request.signal });
    if (!response.ok || request.signal.aborted) return;
    const state = await response.json();
    if (request.signal.aborted) return;
    const google = (state.connections || []).filter((connection: any) =>
      connection.provider === "google" && connection.config?.oauth_purpose !== "gmail" && connection.health?.account);
    editorAccount.value = google.length === 1 ? google[0].health.account : "";
    const story = state.setup_story?.responses || {};
    const variables = state.user_profile || {};
    if (userSettings.displayName === loadedName) {
      userSettings.displayName = String(state.setup?.display_name || variables.display_name || identityStore.activeProfile?.name || "").trim()
        || `user-${profile.split("-").at(-1)?.toLowerCase()}`;
    }
    if (!userSettings.email) userSettings.email = String(variables.email ?? story.email ?? state.setup?.answers?.email ?? "");
    if (variables.publishing_role) userSettings.publishingRole = normalizeRole(String(variables.publishing_role));
    profileLocation.value = [story.city ?? variables.city, story.country ?? variables.country].filter(Boolean).join(", ");
  } catch {}
}, { immediate: true });

async function saveUserSettings(openSetup: boolean) {
  if (savingProfile.value || !identityStore.authenticated) return;
  const profile = identityStore.activeProfileId;
  savingProfile.value = true;
  profileError.value = "";
  profileSaved.value = false;
  try {
    const response = await fetch(`${UCORE_BASE}/api/connections/setup`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        save_profile: true,
        display_name: userSettings.displayName,
        ...(canRenameDevice.value ? { device_name: userSettings.deviceName } : {}),
        answers: { email: userSettings.email, publishing_role: userSettings.publishingRole },
      }),
    });
    if (!response.ok) throw Error(await response.text() || "Profile could not be saved");
    if (identityStore.activeProfileId !== profile) return;
    const saved = await response.json();
    userSettings.displayName = saved.display_name || userSettings.displayName;
    await identityStore.load();
    if (identityStore.activeProfileId !== profile) return;
    profileSaved.value = true;
    if (openSetup) await router.push("/setup");
  } catch (error) {
    profileError.value = error instanceof Error ? error.message : "Profile could not be saved";
  } finally {
    savingProfile.value = false;
  }
}

// ── Data Fetching ────────────────────────────────────────────────
async function fetchPages() {
  try {
    const res = await fetch(`${API_BASE}/api/system/pages`, {
      signal: AbortSignal.timeout(3000),
    });
    if (res.ok) {
      const data = await res.json();
      const pages = data.pages || [];
      allPages.value = pages.map((p: any) => ({
        id: p.id,
        title: p.title,
        icon: p.icon || "dashboard",
      }));
      if (allPages.value.length > 0) return;
    }
  } catch {}
  allPages.value = LOCAL_FALLBACK_PAGES;
}

const FREE_OPENROUTER_MODEL = "openrouter/free";
const openRouterModel = ref(FREE_OPENROUTER_MODEL);
const savedOpenRouterModel = ref("");
const openRouterModels = ref<{ id: string; cost?: string }[]>([]);
const openRouterModelsError = ref("");
const loadingOpenRouterModel = ref(false);

async function loadOpenRouterModels(signal: AbortSignal) {
  loadingOpenRouterModel.value = true;
  openRouterModelsError.value = "";
  openRouterModels.value = [];
  savedOpenRouterModel.value = "";
  openRouterModel.value = FREE_OPENROUTER_MODEL;
  const load = async (path: string) => {
    const response = await fetch(`${UCORE_BASE}${path}`, {
      signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    });
    if (!response.ok) throw new Error(path);
    return response.json();
  };
  const [preferences, catalog] = await Promise.allSettled([
    load("/api/variables/user"),
    load("/api/models/cloud"),
  ]);
  if (signal.aborted) return;
  if (preferences.status === "fulfilled" && typeof preferences.value.openrouter_model === "string") {
    savedOpenRouterModel.value = preferences.value.openrouter_model.trim();
    openRouterModel.value = savedOpenRouterModel.value || FREE_OPENROUTER_MODEL;
  }
  if (catalog.status === "fulfilled" && Array.isArray(catalog.value.models) && !catalog.value.error) {
    openRouterModels.value = catalog.value.models.filter(
      (model: { id?: string }) => typeof model?.id === "string" && model.id !== FREE_OPENROUTER_MODEL,
    );
  }
  if (!openRouterModels.value.length) openRouterModelsError.value = "Manual model list unavailable. Auto select is still available.";
  loadingOpenRouterModel.value = false;
}

watch([currentTab, showLocalModels, () => identityStore.activeProfileId], ([tab, models], _previous, onCleanup) => {
  if (tab !== "preferences" || models) return;
  const request = new AbortController();
  onCleanup(() => request.abort());
  void loadOpenRouterModels(request.signal);
  void fetchReadiness();
  void fetchOllamaStatus();
}, { immediate: true });
const repairingOpenRouter = ref(false);
const openRouterRepairError = ref("");

async function saveOpenRouterModel() {
  const model = openRouterModel.value.trim();
  if (!model || repairingOpenRouter.value) return;
  repairingOpenRouter.value = true;
  openRouterRepairError.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/variables/user`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ openrouter_model: model }),
    });
    if (!response.ok || (await response.json()).variables?.openrouter_model !== model) {
      throw new Error("Could not save the OpenRouter model.");
    }
    savedOpenRouterModel.value = model;
    await fetchReadiness();
  } catch (error) {
    openRouterRepairError.value = error instanceof Error ? error.message : "Could not save the OpenRouter model.";
  } finally {
    repairingOpenRouter.value = false;
  }
}

function refreshReadiness() {
  void fetchReadiness();
  void fetchOllamaStatus();
}

async function fetchReadiness() {
  readinessLoading.value = true;
  readinessError.value = "";
  try {
    readinessSnapshot.value = await getCapabilitiesReadiness([
      "workflow.run",
      "knowledge.search",
      "ucode.grid",
      "developer.guided",
      "llm.openrouter",
      "identity_gateway",
      "wordpress_gateway",
    ]);
  } catch (e: any) {
    readinessSnapshot.value = null;
    const message = String(e?.message || "");
    readinessError.value = /json|http|unexpected/i.test(message)
      ? "Readiness service is unavailable. Local recovery pages remain available."
      : message || "Failed to load capability readiness snapshot";
  } finally {
    readinessLoading.value = false;
  }
}

async function fetchMachineHealth() {
  if (loadingMachineHealth.value) return;
  loadingMachineHealth.value = true;
  machineHealthError.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/system`, { signal: AbortSignal.timeout(20000) });
    if (!response.ok) throw new Error("System health unavailable");
    machineHealth.value = await response.json();
  } catch {
    machineHealth.value = null;
    machineHealthError.value = "System health is unavailable.";
  } finally {
    loadingMachineHealth.value = false;
  }
}

function refreshInstallation() {
  void fetchVariables();
  void fetchMachineHealth();
}

async function fetchVariables() {
  if (loadingInstallVariables.value) return;
  loadingInstallVariables.value = true;
  try {
    const res = await fetch(`${API_BASE}/api/variables/install`, {
      signal: AbortSignal.timeout(3000),
    });
    if (!res.ok) throw new Error("Device details unavailable");
    const data = await res.json();
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("Invalid device details");
    installVariables.value = data;
    installVariablesError.value = "";
  } catch {
    installVariablesError.value = "Device details are unavailable. Timezone and appearance still use your current device settings.";
  } finally {
    loadingInstallVariables.value = false;
  }
}

function applyVaultPathConfiguration(configuration: VaultPathConfiguration) {
  const editable = configuration.persisted.user && configuration.persisted.shared && configuration.persisted.public
    ? configuration.persisted
    : configuration.effective;
  vaultPaths.user = editable.user || "";
  vaultPaths.shared = editable.shared || "";
  vaultPaths.public = editable.public || "";
  vaultPathDefaults.value = configuration.defaults;
  vaultEnvironmentOverrides.value = Object.entries(configuration.environment_overrides)
    .filter(([, variable]) => Boolean(variable))
    .map(([root, variable]) => `${root}: ${variable}`);
}

async function fetchVaultPaths() {
  if (loadingVaultPaths.value || savingVaultPaths.value) return;
  loadingVaultPaths.value = true;
  vaultPathsError.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/system/vault-paths`, {
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error("Vault paths are unavailable.");
    applyVaultPathConfiguration(await response.json() as VaultPathConfiguration);
  } catch (error) {
    vaultPathsError.value = error instanceof Error ? error.message : "Vault paths are unavailable.";
  } finally {
    loadingVaultPaths.value = false;
  }
}

function resetVaultPaths() {
  const defaults = vaultPathDefaults.value;
  if (!defaults) return;
  vaultPaths.user = defaults.user;
  vaultPaths.shared = defaults.shared;
  vaultPaths.public = defaults.public;
  vaultPathsSaved.value = "Form reset to the documented defaults. Save to persist them.";
}

async function saveVaultPaths() {
  if (savingVaultPaths.value || loadingVaultPaths.value) return;
  savingVaultPaths.value = true;
  vaultPathsError.value = "";
  vaultPathsSaved.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/system/vault-paths`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paths: { ...vaultPaths } }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Vault paths could not be saved.");
    applyVaultPathConfiguration(data as VaultPathConfiguration);
    vaultPathsSaved.value = "Vault paths saved. Restart uCore to apply them.";
  } catch (error) {
    vaultPathsError.value = error instanceof Error ? error.message : "Vault paths could not be saved.";
  } finally {
    savingVaultPaths.value = false;
  }
}

async function fetchOllamaStatus() {
  checkingOllama.value = true;
  try {
    const response = await fetch(`${UCORE_BASE}/api/ollama/status`, { signal: AbortSignal.timeout(6000) });
    if (!response.ok) throw new Error("Could not check Ollama");
    const status = await response.json();
    ollama.value = { online: !!status.online, models: Array.isArray(status.models) ? status.models : [] };
  } catch {
    ollama.value = null;
  } finally {
    checkingOllama.value = false;
  }
}

async function fetchSecrets() {
  loadingSecrets.value = true;
  try {
    const res = await fetch(`${API_BASE}/api/secrets`, {
      signal: AbortSignal.timeout(3000),
    });
    if (res.ok) {
      const data = await res.json();
      const list = data.secrets || data || [];
      secrets.value = Array.isArray(list)
        ? list.map((s: any) => ({
            key: s.key || s.name,
            scope: s.scope || "user",
            value: s.masked || "••••••••",
          }))
        : [];
    }
  } catch {}
  loadingSecrets.value = false;
}

function loadAdvancedSettings() {
  void fetchPages();
}
watch(showAdvancedSettings, visible => {
  if (!visible) return;
  void fetchVariables();
  void fetchVaultPaths();
}, { immediate: true });

watch(showSecretStore, visible => {
  if (visible) void fetchSecrets();
}, { immediate: true });

watch(currentTab, tab => {
  if (tab !== "identity") return;
  refreshInstallation();
  if (identityStore.authenticated) void fetchSecrets();
}, { immediate: true });

watch(() => preferences.advancedView, enabled => {
  if (enabled) loadAdvancedSettings();
  if (!enabled && route.query.tab !== currentTab.value) activeTab.value = currentTab.value;
});
function scrollToSecretStore() {
  if (showSecretStore.value && route.hash === "#secret-store") {
    document.getElementById("secret-store")?.scrollIntoView?.({ block: "start" });
  }
}
watch([showSecretStore, () => route.hash], scrollToSecretStore, { flush: "post" });

onMounted(async () => {
  scrollToSecretStore();
  if (String(route.query.tab || "") !== activeTab.value) {
    router.replace({ path: "/system", query: { ...route.query, tab: activeTab.value } });
  }
  await identityStore.load();
  if (preferences.advancedView) loadAdvancedSettings();
});

watch(() => identityStore.authenticated, authenticated => {
  if (authenticated && currentTab.value === "identity") void fetchSecrets();
});

</script>

<style scoped>
.settings-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 28rem), 1fr));
  align-items: start;
  gap: var(--usx-spacing-lg);
  max-width: 78rem;
  margin-inline: auto;
}
.settings-card.system-panel {
  min-width: 0;
  max-width: none;
  padding: clamp(var(--usx-spacing-md), 2vw, var(--usx-spacing-lg));
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  background: var(--usx-color-surface);
}
.profile-grid .system-settings-form > .settings-row {
  grid-template-columns: minmax(0, 8.5rem) minmax(0, 1fr);
  gap: var(--usx-spacing-sm);
}
.profile-card-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}
.installation-details {
  display: grid;
  grid-template-columns: minmax(0, 8.5rem) minmax(0, 1fr);
  gap: var(--usx-spacing-xs) var(--usx-spacing-sm);
  margin: 0;
  font-size: var(--usx-font-size-sm);
}
.installation-details dt { color: var(--usx-color-on-surface-muted); }
.installation-details dd { margin: 0; overflow-wrap: anywhere; }
.settings-card--wide {
  grid-column: 1 / -1;
}
.settings-card--oauth {
  margin-bottom: 0;
}
.settings-heading > h2 {
  margin: 0;
}
.settings-heading {
  margin-bottom: var(--usx-spacing-md);
}
.settings-card .system-settings-form > .settings-row > span {
  white-space: normal;
}
.surface__panel-title {
  margin: 0 0 var(--usx-spacing-sm);
  font-size: var(--usx-font-size-lg);
  font-weight: var(--usx-font-weight-semibold);
}
.system-muted-copy {
  margin: 0 0 var(--usx-spacing-md);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}
.system-section-title {
  margin: var(--usx-spacing-md) 0 var(--usx-spacing-xs);
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
}
.system-loading {
  padding: var(--usx-spacing-lg);
  text-align: center;
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}
.system-panel {
  width: 100%;
  max-width: 64rem;
  margin-inline: auto;
  box-sizing: border-box;
}
.system-tab-shell {
  min-width: 0;
}

/* Pages */
.system-pages-grid {
  --system-grid-column-min: calc(var(--usx-touch-min) * 4.5);
  display: grid;
  grid-template-columns: repeat(
    auto-fit,
    minmax(min(100%, var(--system-grid-column-min)), 1fr)
  );
  gap: var(--usx-spacing-sm);
  min-width: 0;
}
.system-page-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border-radius: var(--usx-radius-lg);
  cursor: pointer;
  transition:
    background var(--usx-transition-fast),
    border-color var(--usx-transition-fast),
    transform var(--usx-transition-fast);
  border: 1px solid transparent;
  color: inherit;
  font: inherit;
}
.system-page-card:hover {
  border-color: var(--usx-color-primary);
}
.system-page-id {
  font-size: var(--usx-font-size-sm);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-primary);
}
.system-page-title {
  font-size: var(--usx-font-size-sm);
  text-align: center;
  overflow-wrap: anywhere;
}

.system-runtime-redirect {
  margin-top: var(--usx-spacing-lg);
}
.system-runtime-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

.system-readiness-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
}

.system-readiness-summary {
  display: flex;
  gap: var(--usx-spacing-md);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
  margin-bottom: var(--usx-spacing-sm);
}

.system-readiness-list {
  margin: 0 0 var(--usx-spacing-sm);
  padding-left: var(--usx-spacing-lg);
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}

.system-readiness-item {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}

.system-readiness-cap {
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface);
}

.system-readiness-action {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}

/* Variables */
.system-table-wrap {
  overflow-x: auto;
  margin-bottom: var(--usx-spacing-md);
}
.system-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--usx-font-size-sm);
}
.system-table th {
  text-align: left;
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface-muted);
  padding: var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  white-space: nowrap;
}
.system-table td {
  padding: var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  vertical-align: middle;
}
.system-var-key {
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-primary);
  min-width: 14ch;
}
.system-var-value {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
  flex: 1;
}
.system-var-input {
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  background: var(--usx-color-background);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-on-surface);
  font-size: var(--usx-font-size-sm);
  flex: 1;
}

/* Secrets */
.system-secrets-actions {
  display: flex;
  gap: var(--usx-spacing-sm);
  margin-bottom: var(--usx-spacing-md);
}
.system-action-btn {
  padding: var(--usx-spacing-xs) var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-on-surface);
  cursor: pointer;
  font-size: var(--usx-font-size-sm);
}
.system-action-btn:hover {
  background: var(--usx-color-background);
}
.system-save-settings-btn {
  margin-top: var(--usx-spacing-md);
}
.system-add-secret-form {
  display: flex;
  gap: var(--usx-spacing-sm);
  margin-bottom: var(--usx-spacing-md);
  padding: var(--usx-spacing-sm);
  background: var(--usx-color-background);
  border-radius: var(--usx-radius-md);
}
.system-secret-key {
  font-size: var(--usx-font-size-sm);
  font-weight: var(--usx-font-weight-medium);
  min-width: 14ch;
}
.system-secret-value {
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
  flex: 1;
}
.system-secret-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
}

/* Buttons */
.system-edit-btn,
.system-save-btn,
.system-delete-btn {
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  background: transparent;
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  cursor: pointer;
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}
.system-edit-btn:hover,
.system-save-btn:hover {
  color: var(--usx-color-primary);
  border-color: var(--usx-color-primary);
}
.system-delete-btn:hover {
  color: var(--usx-color-danger);
  border-color: var(--usx-color-danger);
}

/* Settings */
.system-settings-form {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
  margin-bottom: var(--usx-spacing-sm);
}
.settings-row {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-sm) 0;
}
.settings-row label {
  min-width: 12ch;
  font-size: var(--usx-font-size-sm);
}
.settings-row select,
.settings-row input[type="text"],
.settings-row input[type="email"] {
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  background: var(--usx-color-background);
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-on-surface);
  font-size: var(--usx-font-size-sm);
  border: 1px solid var(--usx-color-border);
}

/* One control edge and a shared label column for ordinary preferences. */
.system-settings-form > .settings-row { display:grid; grid-template-columns:10rem minmax(0,24rem); align-items:center; gap:12px; min-height:32px; margin:0; padding:4px 0; font-size:var(--usx-font-size-sm); }
.system-settings-form > .settings-row > span { white-space:nowrap; }
:is(.system-settings-form, .preferences-fields, .ollama-model-field) > .settings-row > :is(select,input:not([type=checkbox])) { box-sizing:border-box; width:100%; height:32px; min-height:32px; margin:0; padding:4px 8px; border:1px solid var(--usx-color-border); border-radius:var(--usx-radius-sm); background:var(--usx-color-surface); color:var(--usx-color-on-surface); box-shadow:none; outline:0; font:inherit; line-height:1.2; }
:is(.system-settings-form, .preferences-fields, .ollama-model-field) > .settings-row > :is(select,input:not([type=checkbox])):focus-visible { border-color:transparent; outline:2px solid var(--usx-color-primary); outline-offset:-2px; box-shadow:none; }
.system-settings-form > .settings-row > input[type=checkbox] { justify-self:start; width:18px; height:18px; min-height:0; margin:0; accent-color:var(--usx-color-primary); box-shadow:none; }
.system-settings-form > .system-muted-copy { margin:0 0 8px; font-size:var(--usx-font-size-sm); }
@media(max-width:30rem){.system-settings-form > .settings-row {grid-template-columns:8rem minmax(0,1fr);gap:8px;}}
.preferences-fields {
  display: grid;
  min-inline-size: 0;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--usx-spacing-sm);
}
@media (max-width: 40rem) {
  .preferences-fields { grid-template-columns: minmax(0, 1fr); }
}
:is(.preferences-fields, .ollama-model-field) > .settings-row--stacked {
  display: grid;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  gap: 4px;
  padding: 0;
}
.preferences-fields > .settings-row--checkbox {
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  column-gap: var(--usx-spacing-sm);
}
.settings-row--checkbox > input[type="checkbox"] {
  inline-size: 1rem;
  block-size: 1rem;
  min-height: 0;
  margin: 0;
}
.settings-row--checkbox > small { grid-column: 2; }
:is(.preferences-fields, .ollama-model-field) > .settings-row--stacked > :is(select, input[type="number"]) {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  margin: 0;
  font: inherit;
  height: 36px;
  min-height: var(--usx-touch-min);
  padding: 8px;
}



.settings-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;}.settings-heading .usx-btn{min-height:32px;margin:0;padding:4px 8px;font-size:var(--usx-font-size-sm);}
.profile-id{overflow-wrap:anywhere;}
.profile-auth-row{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:32px;font-size:var(--usx-font-size-sm);}
.profile-auth-row .usx-btn{min-height:32px;margin:0;padding:4px 12px;font-size:var(--usx-font-size-sm);}
.profile-auth-status{font-weight:var(--usx-font-weight-semibold);font-size:inherit;}
.profile-auth-status--signed-in{color:var(--usx-color-success);}
.profile-auth-status--signed-out{color:var(--usx-color-danger);}
.profile-error{color:var(--usx-color-danger);font-size:var(--usx-font-size-sm);margin:var(--usx-spacing-xs) 0 0;}
.system-settings-form>.settings-row>output{font-size:var(--usx-font-size-sm);color:var(--usx-color-on-surface);line-height:1.4;}
.system-settings-form > .settings-row > label {
  display: flex;
  align-items: center;
  align-self: stretch;
  min-width: 0;
  margin: 0;
  padding: 0;
  line-height: 1.25;
}
.system-readiness-head { flex-wrap: wrap; }
.system-readiness-head h2 { margin: 0; }
.readiness-status { display: flex; align-items: center; gap: var(--usx-spacing-xs); }
.settings-card .settings-icon-button {
  display: inline-grid;
  place-items: center;
  width: 36px;
  min-width: 36px;
  height: 36px;
  min-height: 36px;
  margin: 0;
  padding: 0;
}
.readiness-repair {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--usx-spacing-xs);
}
.readiness-repair label {
  min-height: 0;
  margin: 0;
  font-size: var(--usx-font-size-sm);
  line-height: 1.25;
}
.readiness-repair p { grid-column: 1 / -1; }
@media (max-width: 24rem) {
  .readiness-repair { grid-template-columns: minmax(0, 1fr) auto; }
  .readiness-repair label { grid-column: 1 / -1; }
}

.variable-code {
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface-muted);
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-xs);
  padding: 0 0.25em;
  border-radius: var(--usx-radius-sm);
  margin-left: var(--usx-spacing-xs);
}
</style>
