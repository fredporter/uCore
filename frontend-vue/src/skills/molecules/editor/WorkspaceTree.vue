<template>
  <div class="workspace-tree">
    <!-- Header with new-file / new-folder buttons -->
    <div class="workspace-tree__header">
      <span class="workspace-tree__heading">Files</span>
      <div class="workspace-tree__actions">
        <button
          class="workspace-tree__action-btn"
          title="New file"
          @click="promptCreate('file')"
        >
          <UIcon name="note_add" />
        </button>
        <button
          class="workspace-tree__action-btn"
          title="New folder"
          @click="promptCreate('folder')"
        >
          <UIcon name="create_new_folder" />
        </button>
      </div>
    </div>

    <OfficeFileActions v-if="officeFile && destination" :key="officeFile.path" :path="officeFile.path"
      :filename="officeFile.name" :editor="destination" @imported="openImported" />
    <!-- Breadcrumb when file is selected -->
    <div v-if="ws.breadcrumb.length > 0" class="workspace-tree__breadcrumb">
      <span
        v-for="(crumb, i) in ws.breadcrumb"
        :key="i"
        class="workspace-tree__crumb"
      >
        <span v-if="i > 0" class="workspace-tree__crumb-sep">/</span>
        {{ crumb }}
      </span>
    </div>

    <!-- Tree -->
    <label class="workspace-tree__search">
      <UIcon name="search" :size="18" />
      <input v-model="query" type="search" placeholder="Filter files" aria-label="Filter workspace files" />
    </label>
    <div class="workspace-tree__list" role="tree" @dragover.prevent @drop.prevent="dropAtRoot">
      <p v-if="ws.loading" class="workspace-tree__state">Loading…</p>
      <p v-else-if="ws.error" class="workspace-tree__state">{{ ws.error }}</p>
      <WorkspaceTreeNode
        v-for="node in filteredTree"
        :key="node.id"
        :node="node"
        :depth="0"
        :selected-id="ws.selectedId"
        :expanded-ids="ws.expandedIds"
        @select="openFile"
        @toggle="ws.toggleFolder"
        @delete="ws.deleteNode"
        @rename="handleRename"
        @move="handleMove"
        @move-to="({ id, parent }) => ws.moveNode(id, parent)"
        @create="handleCreate"
      />
    </div>

    <!-- Inline create dialog -->
    <div v-if="createDialog.visible" class="workspace-tree__create-dialog">
      <UIcon :name="createDialog.type === 'file' ? 'note_add' : 'folder'" />
      <input
        ref="createInputEl"
        v-model="createDialog.name"
        class="workspace-tree__create-input"
        :placeholder="
          createDialog.type === 'file' ? 'filename.md' : 'Folder name'
        "
        @keydown.enter="confirmCreate"
        @keydown.escape="cancelCreate"
        @blur="cancelCreate"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, nextTick } from "vue";
import { useWorkspaceStore, type FileNode } from "../../../stores/workspace";
import OfficeFileActions from "./OfficeFileActions.vue";
import { officeEditor } from "../../../utils/officeFiles";
import WorkspaceTreeNode from "./WorkspaceTreeNode.vue";
import UIcon from "../../atoms/UIcon.vue";

const ws = useWorkspaceStore();
const officeFile = ref<FileNode | null>(null);
const destination = computed(() => officeFile.value && officeEditor(officeFile.value.name));

async function openFile(node: FileNode) {
  officeFile.value = officeEditor(node.name) ? node : null;
  if (!officeFile.value) await ws.selectFile(node);
}

async function openImported(file: { path: string; name: string }) {
  await ws.loadTree();
  await openFile({ ...file, id: file.path, type: "file", extension: "md" });
}

const createInputEl = ref<HTMLInputElement | null>(null);
const query = ref("");
const filteredTree = computed(() => filterNodes(ws.tree, query.value.trim().toLowerCase()));

function filterNodes(nodes: FileNode[], term: string): FileNode[] {
  if (!term) return nodes;
  return nodes.flatMap((node) => {
    const children = filterNodes(node.children || [], term);
    return node.name.toLowerCase().includes(term) || children.length
      ? [{ ...node, children }]
      : [];
  });
}

const createDialog = ref<{
  visible: boolean;
  type: "file" | "folder";
  parentPath: string;
  name: string;
}>({ visible: false, type: "file", parentPath: "/", name: "" });

async function promptCreate(type: "file" | "folder", parentPath = "/") {
  createDialog.value = { visible: true, type, parentPath, name: "" };
  await nextTick();
  createInputEl.value?.focus();
}

function confirmCreate() {
  const { type, parentPath, name } = createDialog.value;
  if (!name.trim()) return cancelCreate();

  const safeName = type === "file" && !name.includes(".") ? `${name}.md` : name;
  if (type === "file") {
    ws.createFile(parentPath, safeName);
  } else {
    ws.createFolder(parentPath, safeName);
  }
  cancelCreate();
}

function cancelCreate() {
  createDialog.value.visible = false;
}

function handleRename(node: FileNode) {
  const newName = window.prompt("Rename:", node.name);
  if (newName && newName.trim() && newName !== node.name) {
    ws.renameNode(node.id, newName.trim());
  }
}

function handleMove(node: FileNode) {
  const parent = window.prompt("Move to folder path (use / for workspace root):", "/");
  if (parent !== null) void ws.moveNode(node.id, parent.trim());
}

function dropAtRoot(event: DragEvent) {
  if ((event.target as HTMLElement).closest(".tree-node--folder")) return;
  const id = event.dataTransfer?.getData("application/x-ucore-workspace-node");
  if (id) void ws.moveNode(id, "/");
}

function handleCreate(payload: {
  type: "file" | "folder";
  parentPath: string;
}) {
  promptCreate(payload.type, payload.parentPath);
}
</script>

<style scoped>
.workspace-tree {
  display: flex;
  flex-direction: column;
  height: 100%;
  background-color: var(--usx-color-surface-variant);
  border-right: 1px solid var(--usx-color-border);
  overflow: hidden;
}

/* ─── Header ──────────────────────────────────────────────────── */

.workspace-tree__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border-bottom: 1px solid var(--usx-color-border);
  flex-shrink: 0;
}

.workspace-tree__heading {
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-semibold);
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--usx-color-on-surface-muted);
}

.workspace-tree__actions {
  display: flex;
  gap: var(--usx-spacing-xs);
}

.workspace-tree__action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--usx-control-size-sm);
  height: var(--usx-control-size-sm);
  border: none;
  background: transparent;
  cursor: pointer;
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-on-surface-muted);
  transition: all 120ms ease;
  font-size: var(--usx-icon-size);
}

.workspace-tree__action-btn:hover {
  background-color: var(--usx-color-border);
  color: var(--usx-color-on-surface);
}

/* ─── Breadcrumb ──────────────────────────────────────────────── */

.workspace-tree__breadcrumb {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
  padding: var(--usx-spacing-xs) var(--usx-spacing-md);
  border-bottom: 1px solid var(--usx-color-border);
  background-color: var(--usx-color-background);
  flex-shrink: 0;
}

.workspace-tree__crumb {
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
}

.workspace-tree__crumb:last-child {
  color: var(--usx-color-primary);
  font-weight: var(--usx-font-weight-medium);
}

.workspace-tree__crumb-sep {
  margin-right: 2px;
  opacity: 0.5;
}

/* ─── List ────────────────────────────────────────────────────── */

.workspace-tree__list {
  flex: 1;
  overflow-y: auto;
  padding: var(--usx-spacing-xs) 0;
}

.workspace-tree__search {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  min-height: var(--usx-control-size-sm);
  padding: 0 var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-icon-size);
  margin: 0;
}

.workspace-tree__search input {
  width: 100%;
  min-width: 0;
  height: auto;
  min-height: 0;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  color: var(--usx-color-on-surface);
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
  line-height: var(--usx-line-height-normal);
  outline: 0;
}

.workspace-tree__state {
  margin: var(--usx-spacing-sm);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-xs);
}

.workspace-tree__list::-webkit-scrollbar {
  width: 4px;
}

.workspace-tree__list::-webkit-scrollbar-thumb {
  background-color: var(--usx-color-border);
  border-radius: 2px;
}

/* ─── Create dialog ───────────────────────────────────────────── */

.workspace-tree__create-dialog {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-xs) var(--usx-spacing-md);
  border-top: 1px solid var(--usx-color-border);
  background-color: var(--usx-color-surface);
  flex-shrink: 0;
}

.workspace-tree__create-input {
  flex: 1;
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border: 1px solid var(--usx-color-primary);
  border-radius: var(--usx-radius-sm);
  background-color: var(--usx-color-background);
  color: var(--usx-color-on-surface);
  font-size: var(--usx-font-size-sm);
  font-family: var(--usx-font-family-sans);
  outline: none;
}
</style>
