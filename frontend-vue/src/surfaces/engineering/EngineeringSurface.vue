<template>
  <div class="engineering-surface" :class="{ 'engineering-surface--vertical': shell.tabOrientation === 'vertical' }">
    <SurfaceTabNav
      v-model="engineeringTab"
      :tabs="tabs"
      :orientation="shell.tabOrientation"
      aria-label="Engineering"
      @toggle-orientation="shell.toggleTabOrientation()"
    />
    <div class="engineering-content" :class="{ 'engineering-content--tools': engineeringTab === 'tools' }">
      <RecipeGallerySurface
        v-if="engineeringTab === 'recipes' || engineeringTab === 'grid-recipes'"
        :lane="engineeringTab === 'grid-recipes' ? 'gridcore' : 'usx'"
      />
      <ApprovalsPanel v-else-if="engineeringTab === 'approvals'" />
      <template v-else>
          <header class="doc-engineering-heading">
            <h1>Developer tools</h1>
            <p>Develop uDOS in VS Code. Open the shared workspace from macOS Terminal.</p>
            <p class="doc-engineering-note">Development stays external: VS Code with Copilot or Cline, and Cline CLI in Terminal. The tools below support that setup the way an editor extension would — uCore hosts surfaces and services, it is not an IDE.</p>
          </header>

          <div class="doc-health-strip">
            <div class="doc-health-item">
              <span class="doc-health-label">Sites API</span>
              <UBadge size="sm" :type="statusType(apiStatus.sites)">
                {{ statusText(apiStatus.sites) }}
              </UBadge>
            </div>
            <div class="doc-health-item">
              <span class="doc-health-label">Knowledge API</span>
              <UBadge size="sm" :type="statusType(apiStatus.knowledge)">
                {{ statusText(apiStatus.knowledge) }}
              </UBadge>
            </div>
            <div class="doc-health-item">
              <span class="doc-health-label">Courses API</span>
              <UBadge size="sm" :type="statusType(apiStatus.courses)">
                {{ statusText(apiStatus.courses) }}
              </UBadge>
            </div>
            <div class="doc-health-item">
              <span class="doc-health-label">Export API</span>
              <UBadge size="sm" :type="statusType(apiStatus.export)">
                {{ statusText(apiStatus.export) }}
              </UBadge>
            </div>
          </div>

          <!-- Developer & Engineering Tooling Content -->
          <section class="doc-developer-section" aria-label="Developer tools">
            <div class="doc-tool-grid">
              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="computer" />
                  <h4>VS Code and GitHub Copilot</h4>
                </div>
                <p>Use Copilot inline suggestions and Chat for quick edits, small fixes, and focused explanations.</p>
                <div><code>code ~/Code/uDOS.code-workspace</code></div>
              </div>

              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="code" />
                  <h4>Cline in VS Code and Cline CLI</h4>
                </div>
                <p>Use scoped development rounds in either client. Review the plan, keep approvals bounded, and verify with repository checks.</p>
                <div><code>cline --cwd ~/Code -p "plan this change"</code></div>
                <div class="doc-tool-card-actions">
                  <button class="usx-btn" type="button" :disabled="kanban.busy" @click="ensureKanban(true)">
                    <UIcon name="launch" /> {{ kanban.running ? "Open Kanban" : "Start & open" }}
                  </button>
                  <a class="usx-btn" href="http://127.0.0.1:3484/ucode" target="_blank" rel="noopener noreferrer"><UIcon name="view_kanban" /> Roadmap</a>
                </div>
                <div class="doc-kanban-monitor" role="status" aria-live="polite">
                  <UBadge size="sm" :type="kanban.running ? 'success' : 'error'">
                    {{ kanban.running ? "Online" : "Offline" }}
                  </UBadge>
                  <span>Supervisor {{ kanban.launchdLoaded ? "loaded" : "not loaded" }}</span>
                  <button class="usx-btn" type="button" :disabled="kanban.busy" @click="probeKanban">
                    <UIcon name="refresh" /> Refresh
                  </button>
                </div>
                <p v-if="kanban.message" class="doc-engineering-note">{{ kanban.message }}</p>
                <ol v-if="kanban.phase !== 'idle'" class="doc-kanban-steps" data-testid="kanban-launch-status" aria-live="polite">
                  <li v-for="step in kanbanSteps" :key="step.key" :data-state="stepState(step.key)">
                    <span v-if="stepState(step.key) === 'active'" class="doc-kanban-spinner" aria-hidden="true"></span>
                    <UIcon v-else :name="stepState(step.key) === 'done' ? 'check_circle' : stepState(step.key) === 'failed' ? 'error' : 'radio_button_unchecked'" />
                    {{ step.label }}
                  </li>
                </ol>
              </div>

              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="terminal" />
                  <h4>Command launcher</h4>
                </div>
                <p>Select reviewed Engineering commands with ucdev, or active-profile personal workflows with ucusr. uFlow owns personal workflows and run receipts.</p>
                <div><code>uc · ucdev · ucusr</code></div>
              </div>

              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="hub" />
                  <h4>Model Context Protocol (MCP)</h4>
                </div>
                <p>Connect approved tools through uCore service contracts and the active profile’s permissions.</p>
              </div>

              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="screenshot" />
                  <h4>Visual review</h4>
                </div>
                <p>Review surfaces in Safari at desktop and narrow widths, and capture the same routes through Playwright WebKit for a repeatable record.</p>
                <div><code>ucdev · check-visual</code></div>
              </div>

              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="article" />
                  <h4>Obsidian Baseline Authoring</h4>
                </div>
                <p>Obsidian is the primary user authoring standard for notes, binders, and canvases. Filesystem authority with zero database lock-in.</p>
                <div><code>~/Vault · ~/Shared · ~/Public</code></div>
              </div>

              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="build" />
                  <h4>Engineering toolchain</h4>
                </div>
                <p>Editor adjuncts for the external workflow: Node 22+, pnpm, Cline CLI, Cline Kanban, fzf, Playwright and mkcert. The check reports what is present before anything is installed.</p>
                <div><code>ucdev · check-toolchain</code></div>
              </div>

              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="devices" />
                  <h4>Standalone web app</h4>
                </div>
                <p>Run the installer to start local HTTPS and open uCore in Safari. Choose File → Add to Dock and keep the HTTPS instance running while using the app.</p>
                <div><code>bash scripts/enable-engineering-https.sh install</code></div>
              </div>

              <div class="doc-tool-card">
                <div class="doc-tool-card-heading">
                  <UIcon name="description" />
                  <h4>Toolchain guide</h4>
                </div>
                <p>External-dev only: per-tool purpose, version floor, verification and removal, plus the Safari installer, icon and service worker.</p>
                <div><code>uCore/docs/ENGINEERING_TOOLCHAIN.md</code></div>
              </div>
            </div>

            <div class="doc-section">
              <h4 class="doc-section-title">Workspace storage</h4>
              <ul class="doc-storage-list">
                  <li><strong>Repository Source:</strong> All repos belong under <code>~/Code/&lt;repo&gt;</code>.</li>
                  <li><strong>Mutable State:</strong> Owned by <code>UDOS_HOME</code> (default <code>~/Code/.udos</code>). Never write state directly to <code>$HOME</code>.</li>
                  <li><strong>User Documents:</strong> Pure UTF-8 markdown in <code>~/Vault</code>, <code>~/Shared</code>, and <code>~/Public</code>.</li>
                  <li><strong>Validation:</strong> Run <code>python3 scripts/check_home_path_policy.py</code> before committing path changes.</li>
              </ul>
            </div>
          </section>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, reactive, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useShellStore } from "../../stores/shell";
import UIcon from "../../skills/atoms/UIcon.vue";
import UBadge from "../../skills/atoms/UBadge.vue";
import SurfaceTabNav from "../../skills/molecules/SurfaceTabNav.vue";

const RecipeGallerySurface = defineAsyncComponent(async () => (await import("../recipes/RecipeGallerySurface.vue")).default);
const ApprovalsPanel = defineAsyncComponent(async () => (await import("./panels/ApprovalsPanel.vue")).default);
const shell = useShellStore();
const route = useRoute();
const router = useRouter();
const tabs = [
  { id: "tools", label: "Tools", icon: "terminal_prompt" },
  { id: "recipes", label: "Prose Recipes", icon: "article" },
  { id: "grid-recipes", label: "Grid Recipes", icon: "grid_inverse" },
  { id: "approvals", label: "Approvals", icon: "check_box" },
];
const engineeringTab = computed({
  get: () => {
    const section = route.query.section;
    return section === "recipes" || section === "grid-recipes" || section === "approvals"
      ? section
      : "tools";
  },
  set: (tab: string) => {
    void router.replace({ query: { ...route.query, section: tab === "tools" ? undefined : tab }, hash: route.hash });
  },
});

type ApiStatus = "pending" | "ok" | "error";
const apiStatus = reactive<Record<"sites" | "knowledge" | "courses" | "export", ApiStatus>>({
  sites: "pending",
  knowledge: "pending",
  courses: "pending",
  export: "pending",
});
type KanbanPhase = "idle" | "checking" | "starting" | "ready" | "failed";
const kanban = reactive({ running: false, launchdLoaded: false, busy: false, message: "Checking Kanban…", phase: "idle" as KanbanPhase });
const kanbanSteps = [
  { key: "checking", label: "Checking the board" },
  { key: "starting", label: "Starting Kanban" },
  { key: "ready", label: "Opening the board" },
] as const;
const kanbanOrder: KanbanPhase[] = ["checking", "starting", "ready"];

function stepState(key: KanbanPhase): "done" | "active" | "pending" | "failed" {
  if (kanban.phase === "failed") return key === "starting" ? "failed" : kanbanOrder.indexOf(key) < 1 ? "done" : "pending";
  const current = kanbanOrder.indexOf(kanban.phase);
  const index = kanbanOrder.indexOf(key);
  if (kanban.phase === "ready") return "done";
  return index < current ? "done" : index === current ? "active" : "pending";
}

function kanbanLoadingPage(text: string): string {
  return `<!doctype html><meta charset="utf-8"><title>Kanban</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#111;color:#ddd;font:16px system-ui}div{text-align:center}i{display:block;width:32px;height:32px;margin:0 auto 16px;border:3px solid #444;border-top-color:#8ab4ff;border-radius:50%;animation:s 1s linear infinite}@keyframes s{to{transform:rotate(360deg)}}</style><div><i></i>${text}</div>`;
}
const endpoints = {
  sites: "sites",
  knowledge: "global-knowledge",
  courses: "courses",
  export: "export",
} as const;

async function probe(key: keyof typeof endpoints) {
  apiStatus[key] = "pending";
  try {
    const response = await fetch(`/api/docs/${endpoints[key]}`, { signal: AbortSignal.timeout(5000) });
    apiStatus[key] = response.ok ? "ok" : "error";
  } catch {
    apiStatus[key] = "error";
  }
}

async function probeKanban() {
  try {
    const response = await fetch("/api/engineering/kanban", { signal: AbortSignal.timeout(5000) });
    const payload = await response.json();
    kanban.running = Boolean(payload.running);
    kanban.launchdLoaded = Boolean(payload.launchd?.loaded);
    kanban.message = kanban.running ? "Board state API is healthy." : "Board is stopped; start it here or from Popcorn.";
  } catch {
    kanban.running = false;
    kanban.message = "Kanban monitor is unavailable.";
  }
}

async function ensureKanban(openWhenReady = false) {
  kanban.busy = true;
  kanban.phase = "checking";
  kanban.message = "Checking Kanban…";
  // Open the tab inside the click so popup blockers allow it, then show progress there.
  const target = openWhenReady ? window.open("", "_blank") : null;
  target?.document.write(kanbanLoadingPage("Starting Kanban…"));
  try {
    await probeKanban();
    if (!kanban.running) {
      kanban.phase = "starting";
      kanban.message = "Starting Kanban…";
    }
    const response = await fetch("/api/engineering/kanban/ensure", { method: "POST" });
    const payload = await response.json();
    kanban.running = Boolean(payload.running);
    kanban.launchdLoaded = Boolean(payload.launchd?.loaded);
    kanban.message = payload.message || (response.ok ? "Kanban is ready." : "Kanban failed to start.");
    if (response.ok && kanban.running) {
      kanban.phase = "ready";
      if (target) target.location.href = payload.url;
    } else {
      kanban.phase = "failed";
      target?.document.body.replaceChildren(document.createTextNode(kanban.message));
    }
  } catch {
    kanban.phase = "failed";
    kanban.message = "Kanban failed to start.";
    target?.document.body.replaceChildren(document.createTextNode(kanban.message));
  } finally {
    kanban.busy = false;
  }
}

watch(engineeringTab, tab => {
  if (tab === "tools") void Promise.all([
    ...(Object.keys(endpoints) as (keyof typeof endpoints)[]).map(probe),
    probeKanban(),
  ]);
}, { immediate: true });

function statusType(status: ApiStatus): "success" | "warning" | "error" {
  if (status === "ok") return "success";
  if (status === "error") return "error";
  return "warning";
}

function statusText(status: ApiStatus): string {
  if (status === "ok") return "Online";
  if (status === "error") return "Offline";
  return "Checking";
}

</script>

<style scoped>
.engineering-surface {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  overflow: hidden;
}
.engineering-surface--vertical { flex-direction: row; }
.engineering-content {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  padding: 0 var(--usx-spacing-md) var(--usx-spacing-md);
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}

.engineering-content--tools {
  padding-block-start: var(--usx-spacing-sm);
  gap: var(--usx-spacing-md);
}

.doc-tool-card-actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--usx-spacing-sm);
}

.doc-tool-card-actions .usx-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--usx-spacing-xs);
  min-height: var(--usx-touch-min-sm);
  margin: 0;
  padding-inline: var(--usx-spacing-xs);
  font-size: var(--usx-font-size-sm);
  white-space: nowrap;
  text-decoration: none;
}

.doc-kanban-steps {
  display: grid;
  gap: var(--usx-spacing-xs);
  margin: var(--usx-spacing-sm) 0 0;
  padding: 0;
  list-style: none;
}
.doc-kanban-steps li {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
}
.doc-kanban-steps li[data-state="pending"] { opacity: 0.5; }
.doc-kanban-steps li[data-state="failed"] { color: var(--usx-color-error); }
.doc-kanban-spinner {
  width: 1em;
  height: 1em;
  border: 2px solid currentColor;
  border-block-start-color: transparent;
  border-radius: 50%;
  animation: doc-kanban-spin 1s linear infinite;
}
@keyframes doc-kanban-spin { to { transform: rotate(360deg); } }
.doc-kanban-monitor {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
  margin-block-start: var(--usx-spacing-sm);
}
.doc-developer-section,
.doc-engineering-heading {
  display: grid;
  gap: var(--usx-spacing-md);
  min-width: 0;
}

.doc-developer-section {
  margin: 0;
  padding: 0;
  gap: var(--usx-spacing-md);
}

.doc-engineering-heading {
  gap: var(--usx-spacing-xs);
  margin: 0;
  padding-block: var(--usx-spacing-sm);
}

.doc-engineering-heading .doc-engineering-note {
  max-width: 68ch;
}

.doc-engineering-heading h1 {
  font-size: var(--usx-font-size-xl);
}

.doc-tool-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr));
  gap: var(--usx-spacing-md);
}

.doc-tool-card,
.doc-storage-list {
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
}

.doc-tool-card {
  display: grid;
  grid-template-rows: auto 1fr auto;
  gap: var(--usx-spacing-sm);
  min-width: 0;
}

.doc-tool-card-heading {
  display: flex;
  align-items: flex-start;
  gap: var(--usx-spacing-sm);
  font-size: var(--usx-icon-size-lg);
  line-height: var(--usx-line-height-tight);
}

.doc-tool-card-heading > .u-icon {
  inline-size: 1em;
  block-size: 1lh;
  font-size: inherit;
  line-height: inherit;
}

.doc-tool-card-heading h4 {
  font-size: inherit;
  line-height: inherit;
}

.doc-engineering-heading > *,
.doc-tool-card h4,
.doc-tool-card p,
.doc-storage-list {
  margin: 0;
}

.doc-engineering-heading p,
.doc-tool-card p {
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}

.doc-tool-card code {
  font-size: var(--usx-font-size-xs);
  overflow-wrap: anywhere;
}

.doc-storage-list {
  display: grid;
  gap: var(--usx-spacing-xs);
  padding-inline-start: var(--usx-spacing-xl);
  font-size: var(--usx-font-size-sm);
  overflow-wrap: anywhere;
}

.doc-health-strip {
  --doc-column-min: calc(var(--usx-touch-min) * 3);
  display: grid;
  grid-template-columns: repeat(
    auto-fit,
    minmax(min(100%, var(--doc-column-min)), 1fr)
  );
  gap: var(--usx-spacing-sm);
  min-width: 0;
}

.doc-health-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
}

.doc-health-label {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}

.doc-section {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
}

.doc-section-title {
  margin: 0;
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface-muted);
  text-transform: uppercase;
  letter-spacing: var(--usx-letter-spacing-wide);
}

</style>
