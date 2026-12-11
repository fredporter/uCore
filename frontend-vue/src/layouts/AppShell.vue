<template>
  <div v-if="isStandalone" class="app-shell app-shell--standalone">
    <SurfaceErrorBoundary>
      <router-view />
    </SurfaceErrorBoundary>
  </div>
  <div v-else ref="shellEl" class="app-shell" :class="{ 'sidebar-open': globalSidebarOpen }">
    <GlobalToolbar
      :chat-mode="shell.chatMode"
      :sidebar-open="globalSidebarOpen"
      @toggle-chat="shell.toggleChat"
      @toggle-sidebar="handleGlobalSidebarToggle"
    />
    <div v-if="runtimeWarning" class="app-runtime-warning" role="status">
      <div class="app-runtime-warning__message">{{ runtimeWarning }}</div>
      <div class="app-runtime-warning__actions">
        <button class="app-runtime-warning__btn" @click="reloadPage">
          Reload
        </button>
        <button class="app-runtime-warning__btn" @click="dismissRuntimeWarning">
          Dismiss
        </button>
      </div>
    </div>
    <div v-if="pwa.backendAvailable === false" class="app-offline-indicator" role="status">Local backend unavailable — queued workspace saves will retry when it returns</div>
    <div v-else-if="pwa.backendAvailable === true && !pwa.online" class="app-offline-indicator" role="status">Internet offline — your local workspace is available</div>
    <div class="app-workspace">
    <div
      class="app-body"
      :class="{
        'app-body--tabs-first':
          globalSidebarOpen && shell.tabOrientation === 'vertical',
        'app-body--tabs-top':
          globalSidebarOpen && shell.tabOrientation === 'horizontal',
      }"
    >
      <aside v-if="globalSidebarOpen" class="app-sidebar">
        <FilepickerSidebar
          :reader="isKnowledgeReader"
          @file-select="handleFileSelect"
          @new-file="handleNewFile"
        />
      </aside>
      <main class="app-main">
        <div v-if="officeFile" class="surface__panel">
          <OfficeFileActions :key="officeFile.path" v-bind="officeFile" @imported="openImportedDeck" />
          <button class="usx-btn" @click="officeFile = null">Close file actions</button>
        </div>
        <RecoverySurface v-if="runtimeWarning && route.matched.length === 0" unavailable @retry="reloadPage" />
        <SurfaceErrorBoundary v-else>
          <router-view />
        </SurfaceErrorBoundary>
      </main>
    </div>
    </div>
    <!-- Snackbar Host -->
    <SnackbarHost />
    <!-- Overlay Layer: chat bubble, toasts, alerts, popups, stories -->
    <OverlayLayer />
    <div v-if="pwa.canInstall || pwa.installMessage" class="app-install-banner" role="status">
      <span>{{ pwa.installMessage || "Install uCore for faster offline access." }}</span>
      <button v-if="pwa.canInstall" type="button" :disabled="pwa.installing" @click="installPwa">
        {{ pwa.installing ? "Opening…" : "Install" }}
      </button>
      <button type="button" @click="pwa.dismissInstall">Not now</button>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * @component AppShell
 * @description Root layout — toolbar + sidebar + router-view + snackbar + overlay.
 * Replaces RootLayout + SurfaceShellContext from React.
 * @category layouts
 */
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { useShellStore } from "../stores/shell";
import { useSettingsStore } from "../stores/settings";
import { useIdentityStore } from "../stores/identity";
import { useChatStore } from "../stores/chat";
import { usePwa } from "../composables/usePwa";
import { useSwipe } from "../composables/useSwipe";
import { useToast } from "../composables/useToast";
import { useWorkspaceStore } from "../stores/workspace";
import { useWorkflowStore } from "../stores/workflow";
import { useRouter, useRoute } from "vue-router";
import SurfaceErrorBoundary from "./SurfaceErrorBoundary.vue";
import RecoverySurface from "../surfaces/recovery/RecoverySurface.vue";
import GlobalToolbar from "../skills/organisms/GlobalToolbar.vue";
import FilepickerSidebar from "../skills/molecules/FilepickerSidebar.vue";
import SnackbarHost from "../skills/molecules/SnackbarHost.vue";
import OverlayLayer from "../skills/organisms/OverlayLayer.vue";
import { UCORE_BASE } from "../api/base";
import { ucoreApi } from "../api/client";
import OfficeFileActions from "../skills/molecules/editor/OfficeFileActions.vue";
import { officeEditor } from "../utils/officeFiles";
import type { FileEntry } from "../types/filepicker";

const shell = useShellStore();
const workflow = useWorkflowStore();
const router = useRouter();
const route = useRoute();
const officeFile = ref<{ path: string; filename: string; editor: NonNullable<ReturnType<typeof officeEditor>> } | null>(null);
const runtimeWarning = ref("");
const identity = useIdentityStore();
const chat = useChatStore();
const pwa = reactive(usePwa());
const workspace = useWorkspaceStore();
watch(() => pwa.backendAvailable, (available) => {
  if (available) void workspace.flushSaveQueue();
});
const { toast } = useToast();
const shellEl = ref<HTMLElement | null>(null);
useSwipe(shellEl, { right: () => shell.setSidebarOpen(true), left: () => shell.setSidebarOpen(false) });
const RUNTIME_WARNING_KEY = "ucore.runtime.warning";
const isKnowledgeReader = computed(() => ["/documentation", "/docs"].includes(route.path) && (!route.query.tab || ["wiki", "knowledge", "guide"].includes(String(route.query.tab))));
const isStandalone = computed(
  () => route.meta.layout === "standalone" || route.path.startsWith("/p/")
    || route.query.embed === "uengineering",
);
const globalSidebarOpen = computed(
  () => shell.sidebarOpen && !isStandalone.value,
);

// Initialize settings store to apply persisted theme (dark mode default)
const settings = useSettingsStore();

function syncRuntimeWarningFromSession() {
  if (typeof window === "undefined") return;
  runtimeWarning.value = window.sessionStorage.getItem(RUNTIME_WARNING_KEY) || "";
}

function onRuntimeWarningEvent(event: Event) {
  const detail = (event as CustomEvent<{ message?: string }>).detail;
  runtimeWarning.value = String(detail?.message || "").trim();
}

function dismissRuntimeWarning() {
  runtimeWarning.value = "";
  if (typeof window !== "undefined") {
    window.sessionStorage.removeItem(RUNTIME_WARNING_KEY);
  }
}

function reloadPage() {
  window.location.reload();
}

async function installPwa() {
  if (await pwa.install()) toast("uCore installed", "success");
}

onMounted(() => {
  void identity.load();
  void settings.initialize();
  void chat.restoreHistory();
  syncRuntimeWarningFromSession();
  if (typeof window !== "undefined") {
    window.addEventListener("ucore:runtime-warning", onRuntimeWarningEvent as EventListener);
  }
});

onBeforeUnmount(() => {
  if (typeof window !== "undefined") {
    window.removeEventListener("ucore:runtime-warning", onRuntimeWarningEvent as EventListener);
  }
});

function handleGlobalSidebarToggle() {
  if (route.name === "vault-records" && !globalSidebarOpen.value) {
    shell.setSidebarMode("vault");
  }
  shell.toggleSidebar();
}

async function handleFileSelect(file: FileEntry, openEditor = false) {
  if (isKnowledgeReader.value && !openEditor && file.relative_path && file.reader_source) {
    await router.push({ query: {
      ...route.query, tab: "wiki", source: file.reader_source, article: file.relative_path, canonical: undefined,
    } });
    return;
  }
  officeFile.value = null;
  const editor = officeEditor(file.filename);
  if (editor) {
    if (file.source !== "user") {
      toast("Copy this file into the User Vault to edit or import it.", "warning");
      return;
    }
    officeFile.value = { path: file.path, filename: file.filename, editor };
    return;
  }
  let content = file.preview || "";
  let path = file.path;
  let version: string | undefined;
  let loaded = false;
  try {
    if (file.source === "user" && !file.is_readonly) {
      const response = await fetch(`${UCORE_BASE}/api/editor/files?source=user&path=${encodeURIComponent(file.path)}`, { signal: AbortSignal.timeout(8000) });
      if (!response.ok) throw new Error("Could not open the workspace file");
      const data = await response.json();
      content = data.content;
      path = data.path;
      version = data.version;
      loaded = true;
    } else {
      const response = await ucoreApi.library.file(file.path);
      if (response.ok && (response.data as any)?.content !== undefined) {
        content = String((response.data as any).content);
        loaded = true;
      }
    }
  } catch {
    toast("Could not load the full file. Showing a read-only preview.", "warning");
  }
  workflow.selectFile({
    id: file.id || path, path, filename: file.filename, extension: file.extension,
    binder: file.binder || "", content, version,
    readOnly: Boolean(file.is_readonly) || file.source !== "user" || !loaded,
  });
  await router.push({ path: "/workflow", query: { tab: "editor", file: path } });
}

async function openImportedDeck(file: { path: string; name: string }) {
  try {
    await workflow.openVaultDocument(file.path, file.name, "");
    officeFile.value = null;
    await router.push({ path: "/workflow", query: { tab: "editor", file: file.path } });
    void workspace.loadTree();
  } catch (error) {
    toast(error instanceof Error ? error.message : "Could not open the imported deck.", "warning");
  }
}

async function handleNewFile(binderId: string) {
  const binder = binderId.trim();
  const titleInput = window.prompt(
    "New markdown document title",
    "Untitled Note",
  );
  if (titleInput === null) {
    return;
  }
  const title = titleInput.trim() || "Untitled Note";
  const safeStem =
    title
      .replace(/[^a-zA-Z0-9._ -]+/g, "-")
      .replace(/\s+/g, " ")
      .trim() || "untitled-note";

  const initialContent = `# ${title}\n\n`;
  const create = await ucoreApi.userWorkflow.importMarkdown({
    content: initialContent,
    source_format: "markdown",
    title,
    vault_layer: "user",
    ...(binder ? { binder, require_existing_binder: true } : { relative_dir: "Sandbox" }),
    filename: `${safeStem}.md`,
    metadata: {
      imported_from: "filepicker.new-file",
    },
  });

  if (!create.ok || !(create.data as any)?.path) {
    window.alert("Failed to create the document.");
    return;
  }

  const path = String((create.data as any).path);
  const filename = path.split("/").pop() || `${title}.md`;
  let content = initialContent;
  try {
    const fileRes = await ucoreApi.library.file(path);
    if (fileRes.ok && (fileRes.data as any)?.content !== undefined) {
      content = String((fileRes.data as any).content || initialContent);
    }
  } catch {
    // Keep initial content fallback when file API is unavailable.
  }

  workflow.selectFile({
    id: path,
    path,
    filename,
    extension: "md",
    binder,
    content,
    readOnly: false,
  });
  await router.push({ path: "/workflow", query: { tab: "editor", file: path } });
}
</script>

<style scoped>
.app-offline-indicator {
  padding: var(--usx-spacing-xs) var(--usx-spacing-md);
  background: var(--usx-color-warning);
  color: var(--usx-color-on-warning);
  text-align: center;
  font-size: var(--usx-font-size-sm);
}
.app-install-banner {
  position: fixed;
  z-index: var(--usx-z-index-toast);
  inset-inline: var(--usx-spacing-md);
  bottom: var(--usx-spacing-md);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  background: var(--usx-color-surface);
  box-shadow: var(--usx-shadow-lg);
}
@media (max-width: 40rem) {
  .app-install-banner { align-items: stretch; flex-direction: column; }
  .app-install-banner button { min-height: var(--usx-touch-min); }
}
</style>

<style scoped>
.app-shell {
  display: flex;
  flex-direction: column;
  height: 100vh;
  width: 100vw;
  overflow: hidden;
  margin: 0;
  padding: 0;
}

.app-shell--standalone {
  height: 100dvh;
  width: 100vw;
  overflow: hidden;
}

.app-body {
  display: flex;
  flex: 1;
  overflow: hidden;
  min-height: 0;
}

.app-runtime-warning {
  position: fixed;
  top: calc(var(--usx-topbar-height) + var(--usx-spacing-md));
  right: var(--usx-spacing-md);
  z-index: var(--usx-z-index-notification);
  display: flex;
  align-items: flex-start;
  justify-content: flex-start;
  flex-direction: column;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  max-width: min(64ch, calc(100vw - (var(--usx-spacing-md) * 2)));
  width: max-content;
  border: var(--usx-border-width) solid var(--usx-color-warning);
  border-radius: var(--usx-radius-md);
  box-shadow: 0 var(--usx-spacing-xs) var(--usx-spacing-lg) color-mix(in srgb, var(--usx-color-on-surface) 18%, transparent);
  background: color-mix(in srgb, var(--usx-color-warning) 16%, transparent);
}

.app-runtime-warning__message {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface);
  line-height: var(--usx-line-height-normal);
  max-width: 56ch;
}

.app-runtime-warning__actions {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  align-self: flex-end;
}

.app-runtime-warning__btn {
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
  font-size: var(--usx-font-size-xs);
  cursor: pointer;
}

.app-runtime-warning__btn:hover {
  border-color: var(--usx-color-warning);
}

@media (max-width: 768px) {
  .app-runtime-warning {
    left: var(--usx-spacing-sm);
    right: var(--usx-spacing-sm);
    top: calc(var(--usx-topbar-height) + var(--usx-spacing-sm));
    width: auto;
    max-width: none;
  }

  .app-runtime-warning__actions {
    align-self: stretch;
    justify-content: flex-end;
  }
}

.app-sidebar {
  display: flex;
  flex-direction: column;
  width: var(--usx-sidebar-width);
  overflow-y: auto;
  overflow-x: hidden;
  flex-shrink: 0;
  background: var(--usx-color-surface);
  border-right: var(--usx-border-width) solid var(--usx-color-border);
}

.app-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  box-sizing: border-box;
  padding: 0;
  background: var(--usx-color-background);
  min-height: 0;
}

.app-workspace {
  display: flex;
  flex: 1;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}
.app-workspace > .app-body {
  flex: 1;
  min-width: 0;
}

/* ─── Vertical tab layout: tabs become the first column ──────────
   When the surface tab nav is in sidebar (vertical) mode AND the
   filepicker sidebar is open, hoist the surface root so the vertical
   tab nav renders as the leftmost column — before the Filepicker.
   Without this the Filepicker would stay in the first column. */
.app-body--tabs-first :deep(.app-main),
.app-body--tabs-first :deep(.surface),
.app-body--tabs-first :deep(.documentation-surface) {
  display: contents;
}

.app-sidebar {
  display: flex;
  flex-direction: column;
  order: 2;
}

.app-body--tabs-first :deep(.surface-tab-nav) {
  order: 1;
}

.app-body--tabs-first :deep(.surface__content),
.app-body--tabs-first :deep(.surface__body),
.app-body--tabs-first :deep(.documentation-content-inner) {
  order: 3;
  flex: 1;
  min-width: 0;
  min-height: 0;
  background: var(--usx-color-background);
}

/* ─── Horizontal tab layout: tabs row on top of the vault sidebar ──
   ORDER IS: Tabs, then Vault. When the surface tab nav is a top bar
   (horizontal) AND the filepicker sidebar is open, hoist the surface
   root into a grid so the tab row spans the full width ABOVE the vault
   sidebar, with content to the right of the vault. */
.app-body--tabs-top {
  display: grid;
  grid-template-columns: auto 1fr;
  grid-template-rows: auto 1fr;
  grid-template-areas:
    "tabs tabs"
    "vault content";
}

.app-body--tabs-top :deep(.app-main),
.app-body--tabs-top :deep(.surface),
.app-body--tabs-top :deep(.documentation-surface) {
  display: contents;
}

.app-sidebar {
  display: flex;
  flex-direction: column;
  grid-area: vault;
  width: clamp(11rem, 40vw, var(--usx-sidebar-width));
  min-width: 0;
  min-height: 0;
}

@media (max-width: 48rem) {
  .app-sidebar {
    width: calc(clamp(11rem, 40vw, var(--usx-sidebar-width)) * 0.6);
  }
}

.app-body--tabs-top :deep(.surface-tab-nav) {
  grid-area: tabs;
  width: 100%;
  min-height: 0;
}

.app-body--tabs-top :deep(.surface__content),
.app-body--tabs-top :deep(.surface__body),
.app-body--tabs-top :deep(.documentation-content-inner) {
  grid-area: content;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  background: var(--usx-color-background);
}
</style>
