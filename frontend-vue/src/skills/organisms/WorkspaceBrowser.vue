<template>
  <nav class="workspace-browser" :class="`workspace-browser--${mode}`" aria-label="Workspace browser">
    <header v-if="showHeader" class="workspace-browser__header">
      <h2 class="workspace-browser__title">{{ title }}</h2>
      <slot name="header-actions" />
    </header>

    <div v-if="loading" class="workspace-browser__loading">
      <USpinner :size="24" /> Loading…
    </div>

    <div v-else-if="error" class="workspace-browser__error">
      <UIcon name="mdi:alert-circle-outline" /> {{ error }}
      <UButton size="sm" @click="loadData">Retry</UButton>
    </div>

    <template v-else>
      <section v-if="items.length === 0" class="workspace-browser__empty">
        <UIcon :name="emptyIcon" />
        <p>{{ emptyMessage }}</p>
        <slot name="empty-actions" />
      </section>

      <section v-else class="workspace-browser__list" role="tree" aria-label="Workspace items">
        <WorkspaceBrowserNode
          v-for="item in items"
          :key="item.id"
          :item="item"
          :mode="mode"
          :selected-path="selectedPath"
          :expanded-paths="expandedPaths"
          @select="onItemSelect"
          @toggle="onItemToggle"
          @action="onItemAction"
        />
      </section>
    </template>

    <slot name="footer" />
  </nav>
</template>

<script setup lang="ts">
/**
 * @component WorkspaceBrowser
 * @description Unified workspace/file browser organism. Supports multiple modes:
 * - 'vault': User/Shared/Public vault file tree (markdown files)
 * - 'binders': Workflow binders with missions/tasks
 * - 'docs': Documentation sidebar with outline
 * - 'knowledge': Global Knowledge topic browser
 * @category skills/organisms
 */
import { ref, computed, onMounted, watch } from "vue";
import UIcon from "../atoms/UIcon.vue";
import UButton from "../atoms/UButton.vue";
import USpinner from "../atoms/USpinner.vue";
import WorkspaceBrowserNode from "../molecules/WorkspaceBrowserNode.vue";
import { useWorkflowStore } from "../../stores/workflow";
import { useShellStore } from "../../stores/shell";
import { ucoreApi } from "../../api/client";
import type { FileEntry } from "../../types/filepicker";

export type BrowserMode = "vault" | "binders" | "docs" | "knowledge";

export interface WorkspaceBrowserItem {
  id: string;
  type: "folder" | "file" | "binder" | "topic" | "doc";
  name: string;
  path: string;
  depth?: number;
  children?: WorkspaceBrowserItem[];
  metadata?: Record<string, unknown>;
  active?: boolean;
}

interface Props {
  mode: BrowserMode;
  title?: string;
  showHeader?: boolean;
  selectedPath?: string;
  expandedPaths?: string[];
  filter?: string;
}

const props = withDefaults(defineProps<Props>(), {
  mode: "vault" as BrowserMode,
  showHeader: true,
  expandedPaths: () => [],
  filter: "",
});

const emit = defineEmits<{
  select: [item: WorkspaceBrowserItem];
  toggle: [path: string];
  action: [action: string, item: WorkspaceBrowserItem];
  refresh: [];
}>();

const wf = useWorkflowStore();
const shell = useShellStore();

const loading = ref(false);
const error = ref<string | null>(null);
const items = ref<WorkspaceBrowserItem[]>([]);
const localExpandedPaths = ref<Set<string>>(new Set(props.expandedPaths));

const title = computed(() => {
  if (props.title) return props.title;
  switch (props.mode) {
    case "vault": return "Vault";
    case "binders": return "Binders";
    case "docs": return "Documentation";
    case "knowledge": return "Global Knowledge";
  }
});

const emptyIcon = computed(() => {
  switch (props.mode) {
    case "vault": return "mdi:file-document-outline";
    case "binders": return "mdi:book-outline";
    case "docs": return "description";
    case "knowledge": return "auto_stories";
  }
});

const emptyMessage = computed(() => {
  switch (props.mode) {
    case "vault": return "No files in this vault";
    case "binders": return "No binders yet";
    case "docs": return "Documentation sources are unavailable";
    case "knowledge": return "The Global Knowledge collection is unavailable";
  }
});

async function loadData() {
  loading.value = true;
  error.value = null;
  try {
    switch (props.mode) {
      case "vault":
        await fetchVault();
        break;
      case "binders":
        await fetchBinders();
        break;
      case "docs":
        await fetchDocs();
        break;
      case "knowledge":
        await fetchKnowledge();
        break;
    }
  } catch (e: any) {
    error.value = e.message || "Failed to load";
    items.value = [];
  } finally {
    loading.value = false;
  }
}

async function fetchVault() {
  const targets = ["user", "shared", "public"];
  const results: FileEntry[] = [];
  const pageSize = 500;
  
  for (const source of targets) {
    for (let offset = 0; ; offset += pageSize) {
      const res = await ucoreApi.library.search("*", source, pageSize, offset);
      if (!res.ok) throw new Error("Could not load the library index.");
      const page = ((res.data as { results?: FileEntry[] })?.results || []);
      if (page.length === 0) break;
      results.push(...page);
      if (page.length < pageSize) break;
    }
  }
  
  const markdownFiles = results.filter(f => String(f.extension || "").toLowerCase() === "md");
  items.value = buildTreeItems(markdownFiles);
}

function buildTreeItems(files: FileEntry[]): WorkspaceBrowserItem[] {
  const bySource = new Map<string, FileEntry[]>();
  for (const f of files) {
    const key = f.source || "user";
    if (!bySource.has(key)) bySource.set(key, []);
    bySource.get(key)!.push(f);
  }
  
  const result: WorkspaceBrowserItem[] = [];
  for (const [source, sourceFiles] of bySource) {
    result.push({
      id: `source:${source}`,
      type: "folder",
      name: source === "user" ? "User Vault" : source === "shared" ? "Shared Vaults" : "Public Knowledge",
      path: source,
      depth: 0,
      children: buildFileTree(sourceFiles, source),
      metadata: { source },
    });
  }
  return result;
}

function buildFileTree(files: FileEntry[], source: string): WorkspaceBrowserItem[] {
  const root = commonRoot(files.map(f => f.path));
  const folders = new Map<string, { path: string; name: string; parent: string; depth: number; fileCount: number }>();
  const childFolders = new Map<string, Set<string>>();
  const childFiles = new Map<string, FileEntry[]>();

  for (const file of files) {
    const rel = relPath(file, root);
    const parts = rel.split("/").filter(Boolean);
    const folderParts = parts.length > 1 ? parts.slice(0, -1) : [];
    let parent = "";
    for (let i = 0; i < folderParts.length; i++) {
      const segment = folderParts[i];
      const path = parent ? `${parent}/${segment}` : segment;
      if (!folders.has(path)) {
        folders.set(path, { path, name: segment, parent, depth: i, fileCount: 0 });
      }
      folders.get(path)!.fileCount += 1;
      if (!childFolders.has(parent)) childFolders.set(parent, new Set());
      childFolders.get(parent)!.add(path);
      parent = path;
    }
    if (!childFiles.has(parent)) childFiles.set(parent, []);
    childFiles.get(parent)!.push(file);
  }

  const result: WorkspaceBrowserItem[] = [];
  const walk = (parent: string, depth: number) => {
    const folderIds = Array.from(childFolders.get(parent) || []).sort();
    for (const folderId of folderIds) {
      const folder = folders.get(folderId);
      if (!folder) continue;
      result.push({
        id: `folder:${source}:${folder.path}`,
        type: "folder",
        name: folder.name,
        path: folder.path,
        depth,
        children: [],
        metadata: { source, diskPath: root ? `${root}/${folder.path}` : folder.path },
      });
      walk(folder.path, depth + 1);
    }
    const filesAtLevel = (childFiles.get(parent) || []).sort((a, b) => a.filename.localeCompare(b.filename));
    for (const file of filesAtLevel) {
      result.push({
        id: `file:${file.path}`,
        type: "file",
        name: file.title || file.filename.replace(/\.md$/i, ""),
        path: file.path,
        depth,
        metadata: { source, file },
      });
    }
  };
  walk("", 1);
  return result;
}

async function fetchBinders() {
  if (!wf.binders.length) await wf.fetchBinders();
  items.value = wf.binders.map(binder => ({
    id: `binder:${binder.id}`,
    type: "binder",
    name: binder.title || binder.id,
    path: binder.id,
    active: wf.activeBinderId === binder.id,
    metadata: { binder, state: binder.state || "draft_brief", taskCount: wf.tasks.filter(t => t.binder === binder.id).length },
  }));
}

async function fetchDocs() {
  items.value = [];
}

async function fetchKnowledge() {
  try {
    const res = await fetch(`${ucoreApi.baseUrl}/api/docs/wiki/tree`);
    if (!res.ok) throw new Error(`Documentation tree returned ${res.status}`);
    const data = await res.json();
    const vaults = data.vaults || [];
    const publicVault = vaults.find((v: any) => v.source === "public");
    if (publicVault) {
      items.value = buildKnowledgeItems(publicVault.items);
    }
  } catch {
    items.value = [];
  }
}

function buildKnowledgeItems(items: any[]): WorkspaceBrowserItem[] {
  const result: WorkspaceBrowserItem[] = [];
  for (const item of items) {
    if (item.is_dir) {
      result.push({
        id: `topic:${item.path}`,
        type: "topic",
        name: item.name,
        path: item.path,
        children: buildKnowledgeItems(item.children || []),
        metadata: { source: "public" },
      });
    } else {
      result.push({
        id: `doc:${item.path}`,
        type: "doc",
        name: item.title || item.name,
        path: item.path,
        metadata: { source: "public" },
      });
    }
  }
  return result;
}

function commonRoot(paths: string[]): string {
  if (paths.length === 0) return "";
  let prefix = paths[0];
  for (const p of paths) {
    let i = 0;
    while (i < prefix.length && i < p.length && prefix[i] === p[i]) i++;
    prefix = prefix.slice(0, i);
  }
  const idx = prefix.lastIndexOf("/");
  return idx > 0 ? prefix.slice(0, idx) : prefix;
}

function relPath(file: FileEntry, root: string): string {
  if (!root) return file.path;
  const p = file.path.startsWith(root) ? file.path.slice(root.length) : file.path;
  return p.replace(/^\/+/, "");
}

function onItemSelect(item: WorkspaceBrowserItem) {
  emit("select", item);
}

function onItemToggle(path: string) {
  const next = new Set(localExpandedPaths.value);
  if (next.has(path)) next.delete(path);
  else next.add(path);
  localExpandedPaths.value = next;
  emit("toggle", path);
}

function onItemAction(action: string, item: WorkspaceBrowserItem) {
  emit("action", action, item);
}

const expandedPaths = computed(() => localExpandedPaths.value);

watch(() => props.expandedPaths, (val) => {
  localExpandedPaths.value = new Set(val);
});

onMounted(loadData);
watch(() => props.mode, loadData);
</script>
<style scoped>
.workspace-browser {
  display: flex;
  flex-direction: column;
  gap: 0;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--usx-spacing-sm);
  background: var(--usx-color-surface);
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
}

.workspace-browser__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-bottom: 1px solid var(--usx-color-border);
  flex-shrink: 0;
}

.workspace-browser__title {
  margin: 0;
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-semibold);
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--usx-color-on-surface-muted);
}

.workspace-browser__loading,
.workspace-browser__error {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-lg);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}

.workspace-browser__error {
  color: var(--usx-color-danger);
}

.workspace-browser__empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-xl);
  color: var(--usx-color-on-surface-muted);
  text-align: center;
}

.workspace-browser__empty .u-icon {
  font-size: 32px;
  opacity: 0.5;
}

.workspace-browser__list {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}
</style>
