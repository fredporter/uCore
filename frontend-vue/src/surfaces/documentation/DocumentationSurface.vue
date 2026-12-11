<template>
  <div
    class="documentation-surface"
    :class="{
      'surface--tab-nav-vertical': shell.tabOrientation === 'vertical',
    }"
  >
    <SurfaceTabNav
      class="documentation-tab-nav"
      v-model="activeTab"
      :tabs="TABS"
      :orientation="shell.tabOrientation"
      @toggle-orientation="shell.toggleTabOrientation()"
    />
    <div class="documentation-content-inner" :class="{ 'documentation-content-inner--reader': activeTab === 'wiki', 'documentation-content-inner--docs': activeTab === 'udos' }">
      <!-- 1. Local Wikipedia Tab (Default Serene View) -->
      <div v-if="activeTab === 'wiki'" class="doc-wiki-wrapper">
        <LocalWikiReader />
      </div>

      <!-- 2. Learning Curriculum Tab -->
      <div v-else-if="activeTab === 'learning'" class="doc-learning-wrapper">
        <LearningPanel :active-path="viewingDoc?.path" @open="onLearningOpen" @catalog="readingQueue = $event" />
      </div>

      <div v-else-if="activeTab === 'udos'" class="doc-docs-layout">
        <DocumentationSidebar
          :groups="docsGroups"
          :active="docsSelection"
          :outline="docsOutline"
          :loading="docsTreeLoading"
          :error="docsTreeError"
          @overview="openDocsOverview"
          @select="openDocumentation"
          @outline="scrollDocsOutline"
          @refresh="ensureDocsTree"
        />
        <div ref="docsScroll" class="docs-main">
          <div v-if="docsLoading" class="doc-loading">
            <UIcon name="sync" /> Loading...
          </div>
          <DocumentArticle v-else :content="docsContent" @navigate="openRelativeDocumentation" />
        </div>
      </div>

    </div>

    <transition name="doc-sidepanel">
      <DocumentReaderDrawer
        v-if="viewingDoc"
        :doc="viewingDoc"
        :queue="readingQueue"
        :position="readingPosition"
        :source-label="readerSourceLabel"
        :loading="docLoading"
        @close="closeReader"
        @navigate="navigateReading"
        @open-item="openReaderItem"
        @open-relative="openRelativeDocument"
      />
    </transition>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, nextTick, onMounted, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import DocumentArticle from "../../skills/molecules/DocumentArticle.vue";
import DocumentReaderDrawer from "../../skills/molecules/DocumentReaderDrawer.vue";
import { useShellStore } from "../../stores/shell";
import { useVaultPathsStore } from "../../stores/vaultPaths";
import UIcon from "../../skills/atoms/UIcon.vue";
import SurfaceTabNav from "../../skills/molecules/SurfaceTabNav.vue";
import LearningPanel from "./panels/LearningPanel.vue";
import LocalWikiReader from "./LocalWikiReader.vue";
import DocumentationSidebar from "./panels/DocumentationSidebar.vue";
import {
  buildDocumentationGroups,
  extractDocumentOutline,
  resolveRelativeDocPath,
  type DocumentationSelection,
  type DocumentationVault,
} from "./documentationNav";

import udosDocumentation from "../../../../docs/UDOS_DOCUMENTATION.md?raw";

const shell = useShellStore();
const vaultPaths = useVaultPathsStore();
onMounted(() => void vaultPaths.load());
const route = useRoute();
const router = useRouter();

const TABS = [
  { id: "wiki", label: "Knowledge", icon: "auto_stories" },
  { id: "learning", label: "uCode", icon: "school" },
  { id: "udos", label: "Documentation", icon: "description" },
];
const VALID_DOC_TABS = new Set(TABS.map((tab) => tab.id));
const routeTab = String(route.query.tab || "");

function normalizeDocTab(tab: string): string {
  if (tab === "guide" || tab === "knowledge") return "wiki";
  if (tab === "ucode") tab = "learning";
  if (VALID_DOC_TABS.has(tab)) return tab;
  return "wiki";
}

const activeTab = ref(normalizeDocTab(routeTab));

if (routeTab === "publish") {
  router.replace({ path: "/workflow", query: { tab: "publish" } });
}

watch(activeTab, (tab) => {
  if (routeTab !== "publish" && route.query.tab !== tab) {
    router.replace({ query: { ...route.query, tab } });
  }
}, { immediate: true });

watch(
  () => route.query.tab,
  (tab) => {
    const normalized = normalizeDocTab(String(tab || "wiki"));
    if (String(tab || "") === "publish") {
      router.replace({ path: "/workflow", query: { tab: "publish" } });
      return;
    }
    activeTab.value = normalized;
  },
);

interface ReadingReference { title?: string; name: string; source?: string; path: string }
const readingQueue = ref<ReadingReference[]>([]);
let readerOpener: HTMLElement | null = null;
const readingPosition = computed(() => readingQueue.value.findIndex(item => item.path === viewingDoc.value?.path && (item.source || "learning") === viewingDoc.value?.source));

function closeReader() {
  ++readerRequest;
  docLoading.value = false;
  viewingDoc.value = null;
  void nextTick(() => readerOpener?.focus());
}

function navigateReading(offset: number) {
  const item = readingQueue.value[readingPosition.value + offset];
  if (item) void openDoc(item.source || "learning", item.path, item.title || item.name);
}

function openReaderItem(item: { name: string; path: string; is_dir: boolean }) {
  if (!viewingDoc.value) return;
  void openDoc(viewingDoc.value.source, item.path, item.name);
}

function readerLabel(source: string): string {
  switch (source) {
    case "learning":
    case "manual":
      return "uCode User Guide";
    case "ucore-docs":
      return "uCore Documentation";
    case "ucode-docs":
      return "uCode Documentation";
    case "ucode-plus-docs":
      return "uCode+ Documentation";
    case "sonic":
      return "Sonic Hardware Revival";
    case "vault":
      return `Personal Vault (${vaultPaths.effective.user})`;
    case "shared":
      return `Shared Vaults (${vaultPaths.effective.shared})`;
    case "public":
      return `Public Knowledge (${vaultPaths.effective.public})`;
    default:
      return source;
  }
}

function openRelativeDocument(href: string) {
  if (!viewingDoc.value) return;
  const path = resolveRelativeDocPath(viewingDoc.value.path, href);
  if (!path) return;
  void openDoc(viewingDoc.value.source, path, path.split("/").pop() || "Document");
}

const viewingDoc = ref<{
  title: string;
  content: string;
  source: string;
  path: string;
  listing?: { name: string; path: string; is_dir: boolean }[];
} | null>(null);
const docLoading = ref(false);
let readerRequest = 0;
const readerSourceLabel = computed(() => viewingDoc.value ? readerLabel(viewingDoc.value.source) : "");
async function openDoc(source: string, path: string, title: string) {
  const request = ++readerRequest;
  viewingDoc.value = { title, content: "", source, path };
  docLoading.value = true;
  try {
    const res = await fetch(
      `/api/docs/content?source=${encodeURIComponent(source)}&path=${encodeURIComponent(path)}`,
      { signal: AbortSignal.timeout(8000) },
    );
    if (res.ok) {
      const data = await res.json();
      if (request !== readerRequest) return;
      if (data.listing?.some((item: any) => !item.is_dir)) readingQueue.value = data.listing.filter((item: any) => !item.is_dir).map((item: any) => ({ ...item, source }));
      viewingDoc.value = {
        title: data.title || title,
        content: data.content || "",
        source,
        path,
        listing: data.listing,
      };
    } else if (request === readerRequest) {
      viewingDoc.value = { title, content: "Unable to load document.", source, path };
    }
  } catch {
    if (request !== readerRequest) return;
    viewingDoc.value = { title, content: "Unable to load document.", source, path };
  } finally {
    if (request === readerRequest) docLoading.value = false;
  }
}

function onLearningOpen(course: {
  name: string;
  path: string;
  source?: string;
  title?: string;
}) {
  readerOpener = document.activeElement as HTMLElement;
  void openDoc(course.source || "learning", course.path, course.title || course.name);
}

// ─── Documentation browser ──────────────────────────────────────────
const docsTree = ref<DocumentationVault[]>([]);
const docsTreeLoading = ref(false);
const docsTreeError = ref("");
const docsLoading = ref(false);
const docsContent = ref(udosDocumentation);
const docsSelection = ref<DocumentationSelection | null>(null);
const docsScroll = ref<HTMLElement | null>(null);
let docsTreeRequest = 0;
let docsRequest = 0;

const docsGroups = computed(() => buildDocumentationGroups(docsTree.value));
const docsOutline = computed(() => extractDocumentOutline(docsContent.value));

async function ensureDocsTree() {
  if (docsTree.value.length || docsTreeLoading.value) return;
  const request = ++docsTreeRequest;
  docsTreeLoading.value = true;
  docsTreeError.value = "";
  try {
    const res = await fetch("/api/docs/wiki/tree");
    if (!res.ok) throw new Error(`Documentation tree returned ${res.status}`);
    const data = await res.json();
    if (request === docsTreeRequest) docsTree.value = data.vaults ?? [];
  } catch {
    if (request === docsTreeRequest) {
      docsTree.value = [];
      docsTreeError.value = "Documentation sources are unavailable. Refresh to retry.";
    }
  } finally {
    if (request === docsTreeRequest) docsTreeLoading.value = false;
  }
}

function openDocsOverview(updateRoute = true) {
  ++docsRequest;
  docsSelection.value = null;
  docsLoading.value = false;
  docsContent.value = udosDocumentation;
  if (updateRoute && (route.query.source || route.query.path)) {
    router.replace({ query: { ...route.query, tab: "udos", source: undefined, path: undefined } });
  }
  void nextTick(() => docsScroll.value?.scrollTo?.({ top: 0 }));
}

async function applyDocumentation(selection: DocumentationSelection | null, updateRoute = true) {
  if (!selection) {
    openDocsOverview(updateRoute);
    return;
  }
  if (
    docsSelection.value?.source === selection.source &&
    docsSelection.value?.path === selection.path &&
    docsContent.value
  ) {
    return;
  }
  if (selection.source === "ucore-docs" && selection.path === "UDOS_DOCUMENTATION.md") {
    openDocsOverview(updateRoute);
    return;
  }
  docsSelection.value = selection;
  if (updateRoute && (route.query.source !== selection.source || route.query.path !== selection.path)) {
    router.replace({
      query: { ...route.query, tab: "udos", source: selection.source, path: selection.path },
    });
  }
  const request = ++docsRequest;
  docsLoading.value = true;
  try {
    const res = await fetch(
      `/api/docs/content?source=${encodeURIComponent(selection.source)}&path=${encodeURIComponent(selection.path)}`,
      { signal: AbortSignal.timeout(8000) },
    );
    if (!res.ok) throw new Error(`Document request returned ${res.status}`);
    const data = await res.json();
    if (request !== docsRequest) return;
    docsContent.value = data.content || `# Unable to load document\n\nPath: \`${selection.path}\``;
  } catch {
    if (request === docsRequest) {
      docsContent.value = `# Unable to load document\n\nPath: \`${selection.path}\``;
    }
  } finally {
    if (request === docsRequest) docsLoading.value = false;
    await nextTick();
    docsScroll.value?.scrollTo?.({ top: 0 });
  }
}

function openDocumentation(selection: DocumentationSelection) {
  void applyDocumentation(selection, true);
}

function openRelativeDocumentation(href: string) {
  const base = docsSelection.value?.path || "UDOS_DOCUMENTATION.md";
  const path = resolveRelativeDocPath(base, href);
  if (!path) return;
  void applyDocumentation({
    source: docsSelection.value?.source || "ucore-docs",
    path,
    title: path.split("/").pop()?.replace(/\.md$/i, "") || "Document",
  });
}

function scrollDocsOutline(id: string) {
  docsScroll.value
    ?.querySelector<HTMLElement>(`#${id}`)
    ?.scrollIntoView({ behavior: "smooth", block: "start" });
}

watch(
  () => [route.query.tab, route.query.source, route.query.path],
  ([tab, source, path]) => {
    if (tab !== "udos") return;
    if (typeof source === "string" && source && typeof path === "string" && path) {
      void applyDocumentation({
        source,
        path,
        title: path.split("/").pop()?.replace(/\.md$/i, "") || "Document",
      }, false);
    } else {
      openDocsOverview(false);
    }
  },
  { immediate: true },
);

watch(activeTab, (tab) => {
  if (tab === "udos") void ensureDocsTree();
}, { immediate: true });
</script>

<style scoped>
/* ─── Surface shell (mirrors DeveloperSurface.vue) ────────────── */
.documentation-surface {
  display: flex;
  flex-direction: column;
  height: 100%;
  width: 100%;
  overflow: hidden;
}

.documentation-surface.surface--tab-nav-vertical {
  flex-direction: row;
}

.documentation-tab-nav.surface-tab-nav--vertical {
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  gap: var(--usx-spacing-xs);
}

.documentation-tab-nav.surface-tab-nav--vertical :deep(.surface-tab-nav__link) {
  display: grid;
  grid-template-columns: 1.25em minmax(0, 1fr);
  align-items: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border-radius: var(--usx-radius-sm);
}

@media (max-width: 640px) {
  .documentation-tab-nav.surface-tab-nav--vertical {
    min-width: 0;
    max-inline-size: 40%;
  }

  .documentation-tab-nav.surface-tab-nav--vertical :deep(.surface-tab-nav__link) {
    padding-inline: var(--usx-spacing-xs);
    white-space: normal;
    overflow-wrap: anywhere;
  }
}

.documentation-content-inner {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: var(--usx-spacing-xl);
  box-sizing: border-box;
}

.documentation-content {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-md);
}

/* ─── Documentation browser ───────────────────────────────────── */
.doc-docs-layout {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  overflow: hidden;
}

.docs-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  padding: clamp(var(--usx-spacing-lg), 3vw, var(--usx-spacing-2xl));
}

.documentation-content-inner--docs {
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
}

@media (max-width: 48rem) {
  .doc-docs-layout {
    flex-direction: column;
  }

  .docs-main {
    padding: var(--usx-spacing-md);
  }
}

/* ─── Loading / Empty ──────────────────────────────────────────── */
.doc-loading {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}

.doc-empty {
  padding: var(--usx-spacing-xl);
  text-align: center;
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}

/* ─── Sections ─────────────────────────────────────────────────── */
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

/* ─── Doc site hero cards ──────────────────────────────────────── */
.doc-site-grid {
  --doc-column-min: calc(var(--usx-touch-min) * 5);
  display: grid;
  grid-template-columns: repeat(
    auto-fit,
    minmax(min(100%, var(--doc-column-min)), 1fr)
  );
  gap: var(--usx-spacing-md);
  min-width: 0;
}

.doc-site-hero {
  display: flex;
  align-items: flex-start;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-lg);
  background: var(--usx-color-surface);
  border: var(--usx-border-width) solid
    color-mix(in srgb, var(--usx-color-primary) 8%, transparent);
  border-radius: var(--usx-radius-md);
  cursor: pointer;
  min-width: 0;
  transition:
    background var(--usx-transition-fast),
    border-color var(--usx-transition-fast),
    transform var(--usx-transition-fast);
}

.doc-site-hero:hover {
  background: color-mix(in srgb, var(--usx-color-primary) 4%, transparent);
  border-color: color-mix(in srgb, var(--usx-color-primary) 20%, transparent);
  transform: translateY(calc(var(--usx-spacing-1) * -1));
}

.doc-site-hero-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--usx-touch-min);
  height: var(--usx-touch-min);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-primary);
  flex-shrink: 0;
  font-size: var(--usx-icon-size-lg);
}

.doc-site-hero:hover .doc-site-hero-icon {
  background: var(--usx-color-primary-disabled);
}

.doc-site-hero-content {
  flex: 1;
  min-width: 0;
}

.doc-site-hero-title {
  font-size: var(--usx-font-size-lg);
  font-weight: var(--usx-font-weight-semibold);
  margin: 0 0 var(--usx-spacing-xs) 0;
  color: var(--usx-color-on-surface);
}

.doc-site-hero-desc {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
  margin: 0;
  line-height: var(--usx-line-height-tight);
}

/* ─── Knowledge cards ──────────────────────────────────────────── */
.doc-knowledge-grid {
  --doc-column-min: calc(var(--usx-touch-min) * 5);
  display: grid;
  grid-template-columns: repeat(
    auto-fit,
    minmax(min(100%, var(--doc-column-min)), 1fr)
  );
  gap: var(--usx-spacing-md);
  min-width: 0;
}

.doc-knowledge-card {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-md) var(--usx-spacing-lg);
  background: var(--usx-color-surface);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  min-width: 0;
  min-height: var(--usx-touch-min);
  cursor: pointer;
  transition:
    border-color var(--usx-transition-fast),
    transform var(--usx-transition-fast);
}

.doc-knowledge-card:hover {
  border-color: var(--usx-color-primary);
  transform: translateY(calc(var(--usx-spacing-2) * -1));
}

.doc-knowledge-card-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--usx-touch-min);
  height: var(--usx-touch-min);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-primary);
  flex-shrink: 0;
  font-size: var(--usx-icon-size-lg);
}

.doc-knowledge-card-content {
  flex: 1;
  min-width: 0;
}

.doc-knowledge-card-title {
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
  margin: 0;
  text-transform: capitalize;
}

/* ─── Viewer ────────────────────────────────────────────────────── */
.doc-viewer {
  margin-top: var(--usx-spacing-sm);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  overflow: hidden;
  flex-shrink: 0;
}

.doc-viewer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  background: var(--usx-color-surface-variant);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
}

.doc-viewer-label {
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
}

.doc-frame {
  width: 100%;
  height: calc(var(--usx-touch-min) * 10);
  border: none;
  display: block;
}

.doc-frame--tall {
  height: calc(100vh - 18rem);
  min-height: calc(var(--usx-touch-min) * 12);
}

/* ─── Publishing ────────────────────────────────────────────────── */
.doc-mono {
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 24ch;
}

.doc-export-msg {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  margin-top: var(--usx-spacing-sm);
  font-size: var(--usx-font-size-sm);
}

.doc-actions {
  display: flex;
  gap: var(--usx-spacing-sm);
  margin-top: var(--usx-spacing-sm);
}

/* ─── Repo Docs ────────────────────────────────────────────────── */
.doc-section--spaced {
  margin-top: var(--usx-spacing-xl);
}

.doc-repo-title {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
  margin: var(--usx-spacing-md) 0 var(--usx-spacing-xs);
}

.doc-repo-list {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
  margin-top: var(--usx-spacing-xs);
}

.doc-repo-row {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-xs) var(--usx-spacing-md);
  border-radius: var(--usx-radius-sm);
  font-size: var(--usx-font-size-sm);
  cursor: pointer;
  min-height: var(--usx-touch-min);
}

.doc-repo-row:hover {
  background: var(--usx-color-surface-variant);
}

.doc-repo-name {
  font-weight: var(--usx-font-weight-medium);
  flex: 1;
}

.doc-sidepanel-enter-active,
.doc-sidepanel-leave-active {
  transition: transform var(--usx-transition-slow);
}

.doc-sidepanel-enter-from,
.doc-sidepanel-leave-to {
  transform: translateX(100%);
}

.doc-wiki-wrapper {
  flex: 1;
  display: flex;
  flex-direction: column;
  height: 100%;
  width: 100%;
  overflow: hidden;
}

.doc-learning-wrapper {
  flex: 1;
  overflow-y: auto;
  padding: var(--usx-spacing-md);
}
</style>

<style scoped>
.documentation-content-inner.documentation-content-inner--reader { padding: 0; gap: 0; overflow: hidden; }
.documentation-content-inner--reader .doc-wiki-wrapper { margin: 0; padding: 0; min-height: 0; height: 100%; }
</style>
