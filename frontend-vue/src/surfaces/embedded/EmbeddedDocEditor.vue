<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watchEffect } from "vue";
import MarkdownEditor from "../../skills/molecules/editor/MarkdownEditor.vue";
import DiffEditorPanel from "../../skills/molecules/editor/DiffEditorPanel.vue";
import { renderProseFast } from "../../utils/markdownRenderer";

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
  prosePreview?: boolean;
  editTitle?: boolean;
  hostToolbar?: boolean;
  hostProse?: boolean;
  review?: boolean;
  version?: string;
}

const payload = ref<DocPayload>({});
const body = ref("");
const title = ref("");
const loaded = ref(false);

const editable = computed(() => payload.value.editable === true);
const editMode = ref<"prose" | "code">("prose");
const hasMarkdownTable = computed(() => /^\s*\|.*\|\s*\n\s*\|[ :|-]+\|\s*$/m.test(body.value));
const canSave = computed(() => editable.value
  && (payload.value.hostToolbar || !payload.value.editTitle || !!title.value.trim()));
const canSwitchMode = computed(() => editable.value && !!payload.value.prosePreview && !hasMarkdownTable.value);
const effectiveMode = computed(() => payload.value.editTitle && hasMarkdownTable.value ? "code" : editMode.value);
const previewHtml = computed(() => payload.value.prosePreview && !payload.value.hostProse ? renderProseFast(body.value) : "");

function post(message: Record<string, unknown>): void {
  window.parent.postMessage(message, "*");
}

function save(): void {
  if (!canSave.value) return;
  post({ type: "udoc:save", version: payload.value.version ?? "", body: body.value,
         ...(payload.value.editTitle && !payload.value.hostToolbar ? { title: title.value } : {}) });
}

function onMessage(event: MessageEvent): void {
  if (event.source !== window.parent) return;
  const data = (event.data ?? {}) as DocPayload & { type?: string };
  if (data.type === "udoc:request-save" && payload.value.hostToolbar) {
    save();
    return;
  }
  if (data.type === "udoc:toggle-source" && payload.value.hostToolbar && canSwitchMode.value) {
    editMode.value = editMode.value === "code" ? "prose" : "code";
    return;
  }
  if (data.type !== "udoc:load") return;
  payload.value = data;
  body.value = data.content ?? "";
  title.value = data.path ?? "";
  editMode.value = data.editTitle && hasMarkdownTable.value ? "code" : "prose";
  loaded.value = true;
}

watchEffect(() => {
  if (loaded.value && payload.value.hostToolbar) {
    post({ type: "udoc:state", mode: effectiveMode.value, canSwitchMode: canSwitchMode.value });
  }
});

watchEffect(() => {
  if (loaded.value && payload.value.hostProse) {
    post({ type: "udoc:preview", body: body.value });
  }
});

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
    <header v-if="!payload.hostToolbar" class="embedded-doc-editor__bar">
      <input v-if="editable && payload.editTitle" v-model="title" class="embedded-doc-editor__title"
        aria-label="Card title" maxlength="240" required />
      <span v-else class="embedded-doc-editor__path">{{ payload.path || "Document" }}</span>
      <span v-if="payload.changed" class="embedded-doc-editor__badge">diff tracked</span>
      <button
        v-if="canSwitchMode"
        type="button"
        class="usx-btn"
        :aria-pressed="editMode === 'code'"
        @click="editMode = editMode === 'code' ? 'prose' : 'code'"
      >Markdown source</button>
      <button v-if="editable" type="button" class="embedded-doc-editor__save" :disabled="!canSave" @click="save">Save</button>
    </header>
    <main
      v-if="loaded"
      class="embedded-doc-editor__body"
      :class="{ 'embedded-doc-editor__body--split': payload.prosePreview && !payload.hostProse }"
    >
      <MarkdownEditor
        v-model="body"
        :read-only="!editable"
        :edit-mode="effectiveMode"
      />
      <section v-if="payload.prosePreview && !payload.hostProse" class="embedded-doc-editor__preview" aria-label="Prose preview">
        <h2 class="embedded-doc-editor__preview-label">Prose preview</h2>
        <article class="usx-prose" v-html="previewHtml" />
      </section>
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
  font-size: var(--usx-font-size-base);
  line-height: var(--usx-line-height-normal);
}
.embedded-doc-editor__bar,
.embedded-doc-editor__body > :not(.embedded-doc-editor__preview) {
  /* Keep editing controls compact without changing the Prose scale. */
  --usx-font-size-xs: 12px;
  --usx-font-size-sm: 14px;
  --usx-font-size-base: 14px;
  --usx-font-size-lg: 16px;
  --usx-font-size-xl: 18px;
  --usx-font-size-2xl: 22px;
  --usx-line-height-relaxed: 1.5;
}
.embedded-doc-editor :deep(.ProseMirror) { line-height: var(--usx-line-height-normal); }
.embedded-doc-editor :deep(.ProseMirror),
.embedded-doc-editor :deep(.markdown-editor__code) { font-size: 13px; }
.embedded-doc-editor__bar {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-bottom: 1px solid var(--usx-color-border);
  flex-shrink: 0;
}
.embedded-doc-editor__bar > button {
  min-block-size: 2rem;
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  font-size: var(--usx-font-size-sm);
}
.embedded-doc-editor__title {
  flex: 1;
  min-width: 0;
  font: inherit;
  font-weight: var(--usx-font-weight-semibold);
  color: inherit;
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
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
  width: 100%;
  max-inline-size: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.embedded-doc-editor__body--split {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  --document-editor-inset: var(--usx-spacing-sm);
}
.embedded-doc-editor__body--split > * {
  min-width: 0;
  min-height: 0;
}
.embedded-doc-editor__preview {
  overflow: auto;
  border-inline-start: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
}
.embedded-doc-editor__preview > article {
  padding: 0;
  background: transparent;
  overflow-wrap: anywhere;
}
.embedded-doc-editor__preview-label {
  margin: 0 0 var(--usx-spacing-sm);
  font-size: var(--usx-font-size-sm);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface-muted);
}
.embedded-doc-editor__preview :deep(img) { max-inline-size: 100%; }
@media (max-width: 42rem) {
  .embedded-doc-editor__body--split {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: repeat(2, minmax(16rem, 1fr));
    overflow: auto;
  }
  .embedded-doc-editor__preview {
    border-inline-start: 0;
    border-block-start: 1px solid var(--usx-color-border);
  }
}
.embedded-doc-editor__waiting {
  padding: var(--usx-spacing-lg);
  color: var(--usx-color-on-surface-muted);
}
</style>