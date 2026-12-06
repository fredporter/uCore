<template>
  <div class="workspace-browser-node" :style="{ '--depth': item.depth || 0 }">
    <button
      v-if="item.type === 'folder' || item.type === 'topic' || (item.type === 'binder' && item.children && item.children.length)"
      class="workspace-browser-node__folder"
      @click="toggle"
      :aria-expanded="isExpanded"
      :aria-controls="`${item.id}-children`"
    >
      <UIcon
        :name="isExpanded ? 'expand_more' : 'chevron_right'"
        class="workspace-browser-node__chevron"
      />
      <UIcon
        v-if="item.type === 'binder'"
        name="book"
        class="workspace-browser-node__icon"
      />
      <UIcon
        v-else-if="item.type === 'topic'"
        name="folder"
        class="workspace-browser-node__icon"
      />
      <UIcon
        v-else
        name="folder"
        class="workspace-browser-node__icon"
      />
      <span class="workspace-browser-node__name">{{ item.name }}</span>
      <span v-if="item.metadata?.fileCount" class="workspace-browser-node__count">{{ item.metadata.fileCount }}</span>
      <span v-else-if="item.metadata?.taskCount" class="workspace-browser-node__count">{{ item.metadata.taskCount }}</span>
    </button>

    <div
      v-else
      class="workspace-browser-node__item"
      :class="{
        'workspace-browser-node__item--active': item.active,
        'workspace-browser-node__item--readonly': item.metadata?.file?.is_readonly,
      }"
      @click="select"
      @dblclick="open"
    >
      <UIcon
        v-if="item.metadata?.file"
        :name="getFileIcon(item.metadata.file.extension, item.metadata.file.filename)"
        class="workspace-browser-node__icon"
      />
      <UIcon
        v-else-if="item.type === 'doc'"
        name="description"
        class="workspace-browser-node__icon"
      />
      <UIcon
        v-else-if="item.type === 'binder'"
        name="book"
        class="workspace-browser-node__icon"
      />
      <span class="workspace-browser-node__name" :title="item.name">{{ item.name }}</span>
      <span v-if="item.metadata?.state" class="workspace-browser-node__badge">{{ item.metadata.state }}</span>
      <button
        v-if="item.type === 'file' && !props.reader"
        class="workspace-browser-node__action"
        title="Open prose"
        @click.stop="openMode('prose')"
      >
        <UIcon name="notes" />
      </button>
      <button
        v-if="item.type === 'file' && !props.reader"
        class="workspace-browser-node__action"
        title="Open code"
        @click.stop="openMode('code')"
      >
        <UIcon name="code" />
      </button>
    </div>

    <div
      v-if="isExpanded && item.children && item.children.length"
      :id="`${item.id}-children`"
      class="workspace-browser-node__children"
    >
      <WorkspaceBrowserNode
        v-for="child in item.children"
        :key="child.id"
        :item="child"
        :mode="mode"
        :selected-path="selectedPath"
        :expanded-paths="expandedPaths"
        @select="onChildSelect"
        @toggle="onChildToggle"
        @action="onChildAction"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import UIcon from "../atoms/UIcon.vue";
import type { WorkspaceBrowserItem } from "../organisms/WorkspaceBrowser.vue";

interface FileEntry {
  path: string;
  filename: string;
  extension?: string;
  title?: string;
  is_readonly?: boolean;
}

interface Props {
  item: WorkspaceBrowserItem & { metadata?: { file?: FileEntry; fileCount?: number; taskCount?: number; state?: string; source?: string } };
  mode: "vault" | "binders" | "docs" | "knowledge";
  selectedPath?: string;
  expandedPaths: Set<string>;
  reader?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
  reader: false,
});

const emit = defineEmits<{
  select: [item: WorkspaceBrowserItem];
  toggle: [path: string];
  action: [action: string, item: WorkspaceBrowserItem];
}>();

const isExpanded = computed(() => props.expandedPaths.has(props.item.path));

function toggle() {
  emit("toggle", props.item.path);
}

function select() {
  emit("select", props.item);
}

function open() {
  emit("action", "open", props.item);
}

function openMode(mode: "prose" | "code") {
  emit("action", `open-${mode}`, props.item);
}

function onChildSelect(item: WorkspaceBrowserItem) {
  emit("select", item);
}

function onChildToggle(path: string) {
  emit("toggle", path);
}

function onChildAction(action: string, item: WorkspaceBrowserItem) {
  emit("action", action, item);
}

function getFileIcon(ext: string | undefined, filename?: string): string {
  if (!ext) return "mdi:file-document-outline";
  if (
    ext === "ipynb" ||
    (filename && (filename.endsWith(".notebook.md") || filename.toLowerCase().includes("notebook")))
  ) {
    return "auto_stories";
  }
  const iconMap: Record<string, string> = {
    md: "description",
    ts: "mdi:language-typescript",
    tsx: "mdi:language-typescript",
    vue: "mdi:vuejs",
    json: "mdi:code-json",
    yaml: "mdi:file-code",
    yml: "mdi:file-code",
    py: "mdi:language-python",
    js: "mdi:language-javascript",
    jsx: "mdi:language-javascript",
    css: "mdi:language-css3",
    html: "mdi:language-html5",
    txt: "mdi:text",
    csv: "mdi:file-delimited",
    toml: "mdi:file-cog",
    env: "mdi:key-variant",
    sh: "mdi:console",
    svg: "mdi:svg",
    png: "mdi:file-image",
    jpg: "mdi:file-image",
    jpeg: "mdi:file-image",
    gif: "mdi:file-image",
    pdf: "mdi:file-pdf",
    doc: "mdi:file-word",
    docx: "mdi:file-word",
    xls: "mdi:file-excel",
    xlsx: "mdi:file-excel",
  };
  return iconMap[ext] || "mdi:file-document-outline";
}
</script>

<style scoped>
.workspace-browser-node {
  display: flex;
  flex-direction: column;
  gap: 0;
}

.workspace-browser-node__folder,
.workspace-browser-node__item {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-radius: var(--usx-radius-sm);
  cursor: pointer;
  min-height: 28px;
  color: var(--usx-color-on-surface);
  font-size: var(--usx-font-size-sm);
}

.workspace-browser-node__folder:hover,
.workspace-browser-node__item:hover {
  background: var(--usx-color-surface-hover);
}

.workspace-browser-node__item--active {
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
  color: var(--usx-color-primary);
}

.workspace-browser-node__item--readonly {
  opacity: 0.6;
}

.workspace-browser-node__chevron {
  font-size: 16px;
  color: var(--usx-color-on-surface-muted);
  flex-shrink: 0;
}

.workspace-browser-node__icon {
  font-size: 16px;
  color: var(--usx-color-primary);
  flex-shrink: 0;
}

.workspace-browser-node__name {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.workspace-browser-node__count,
.workspace-browser-node__badge {
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
  padding: 1px 4px;
  border-radius: var(--usx-radius-full);
  background: var(--usx-color-surface-variant);
}

.workspace-browser-node__action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: none;
  background: transparent;
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-on-surface-muted);
  cursor: pointer;
}

.workspace-browser-node__action:hover {
  background: var(--usx-color-surface-hover);
  color: var(--usx-color-primary);
}

.workspace-browser-node__children {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding-inline-start: 16px;
}
</style>
