<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import MarkdownEditor from "../../skills/molecules/editor/MarkdownEditor.vue";
import DiffEditorPanel from "../../skills/molecules/editor/DiffEditorPanel.vue";

/**
 * Embedded document editor for uEngineering repo-tracked card files.
 * Speaks the "udoc" postMessage protocol with the host page:
 *   parent -> iframe  { type: "udoc:load", content, before, changed, editable, version, ... }
 *   iframe -> parent  { type: "udoc:ready" } then { type: "udoc:save", version, body }
 * Editing happens here; persistence stays with the uEngineering host.
 */

interface DocPayload {
  board?: string;
  card?: string;
  path?: string;
  content?: string;
  before?: string;
  changed?: boolean;
  editable?: boolean;
  review?: boolean;
  version?: string;
}

const payload = ref<DocPayload>({});
const body = ref("");
const loaded = ref(false);

const editable = computed(() => payload.value.editable === true);

function post(message: Record<string, unknown>): void {
  window.parent.postMessage(message, "*");
}

function save(): void {
  post({ type: "udoc:save", version: payload.value.version ?? "", body: body.value });
}

function onMessage(event: MessageEvent): void {
  if (event.source !== window.parent) return;
  const data = (event.data ?? {}) as DocPayload & { type?: string };
  if (data.type !== "udoc:load") return;
  payload.value = data;
  body.value = data.content ?? "";
  loaded.value = true;
}

function onKeydown(event: KeyboardEvent): void {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    if (editable.value) save();
  }
}

onMounted(() => {
  window.addEventListener("message", onMessage);
  document.addEventListener("keydown", onKeydown);
  post({ type: "udoc:ready" });
});

onBeforeUnmount(() => {
  window.removeEventListener("message", onMessage);
  document.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <div class="embedded-doc-editor">
    <header class="embedded-doc-editor__bar">
      <span class="embedded-doc-editor__path">{{ payload.path || "Document" }}</span>
      <span v-if="payload.changed" class="embedded-doc-editor__badge">diff tracked</span>
      <button v-if="editable" type="button" class="embedded-doc-editor__save" @click="save">Save</button>
    </header>
    <main v-if="loaded" class="embedded-doc-editor__body">
      <MarkdownEditor
        v-model="body"
        :read-only="!editable"
        edit-mode="prose"
      />
      <DiffEditorPanel
        v-if="payload.changed"
        :original="payload.before ?? ''"
        :modified="body"
        status="modified"
        :has-repository-diff="true"
        @update:modified="body = $event"
      />
    </main>
    <p v-else class="embedded-doc-editor__waiting">Waiting for the document…</p>
  </div>
</template>

<style scoped>
.embedded-doc-editor {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface);
  font-family: var(--usx-font-family-sans);
}
.embedded-doc-editor__bar {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border-bottom: 1px solid var(--usx-color-border);
  flex-shrink: 0;
}
.embedded-doc-editor__path {
  font-weight: var(--usx-font-weight-semibold);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}
.embedded-doc-editor__badge {
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
}
.embedded-doc-editor__save {
  cursor: pointer;
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-primary);
  color: var(--usx-color-on-primary);
  padding: var(--usx-spacing-xs) var(--usx-spacing-md);
  font-family: inherit;
}
.embedded-doc-editor__body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.embedded-doc-editor__waiting {
  padding: var(--usx-spacing-lg);
  color: var(--usx-color-on-surface-muted);
}
</style>