<template>
  <aside
    ref="drawer"
    class="doc-sidepanel"
    :class="{ 'doc-sidepanel--fullscreen': fullscreen }"
    role="region"
    aria-label="Reading view"
  >
    <div class="doc-sidepanel__bar">
      <button class="usx-btn" aria-label="Return to library" @click="emit('close')">
        <UIcon name="library_books" />
      </button>
      <span class="doc-sidepanel__title">{{ doc.title }}</span>
      <button
        ref="fullscreenButton"
        class="usx-btn"
        :aria-label="fullscreen ? 'Exit full screen' : 'Full screen'"
        :aria-pressed="fullscreen"
        @click="fullscreen = !fullscreen"
      >
        <UIcon :name="fullscreen ? 'fullscreen_exit' : 'fullscreen'" />
      </button>
      <button class="usx-btn doc-sidepanel__close" title="Close" @click="emit('close')">
        <UIcon name="close" />
      </button>
    </div>

    <nav class="reading-location" aria-label="Reading location">
      <span>{{ sourceLabel }} / {{ doc.path }}</span>
      <div>
        <button
          class="usx-btn"
          aria-label="Previous document"
          :disabled="position <= 0 || loading"
          @click="emit('navigate', -1)"
        >
          <UIcon name="chevron_left" />
        </button>
        <span v-if="position >= 0">{{ position + 1 }} of {{ queue.length }}</span>
        <button
          class="usx-btn"
          aria-label="Next document"
          :disabled="position < 0 || position >= queue.length - 1 || loading"
          @click="emit('navigate', 1)"
        >
          <UIcon name="chevron_right" />
        </button>
        <button
          v-if="parentPath && allowFolderNavigation"
          class="usx-btn"
          @click="emit('openItem', { name: 'Contents', path: parentPath, is_dir: true })"
        >
          Up one folder
        </button>
      </div>
    </nav>

    <div ref="readerBody" class="doc-sidepanel__body">
      <div v-if="loading" class="doc-loading">
        <UIcon name="sync" /> Loading...
      </div>
      <div v-else-if="doc.listing" class="doc-sidepanel__listing">
        <div
          v-for="item in doc.listing"
          :key="item.path"
          class="doc-sidepanel__row"
          role="button"
          tabindex="0"
          @click="emit('openItem', item)"
          @keydown.enter="emit('openItem', item)"
        >
          <UIcon :name="item.is_dir ? 'folder' : 'description'" />
          <span class="doc-sidepanel__row-name">{{ item.name }}</span>
        </div>
        <div v-if="doc.listing.length === 0" class="doc-empty">Empty folder.</div>
      </div>
      <div v-else-if="doc.format === 'code'" class="doc-sidepanel__source usx-prose usx-prose--full">
        <pre><code :data-language="doc.language">{{ doc.content }}</code></pre>
      </div>
      <DocumentRenderer
        v-else
        ref="renderer"
        :content="doc.content"
        :filename="doc.path"
        :extract-headings="true"
        :neutralize-external-links="true"
        :hydrate-diagrams="true"
        :fullscreen="fullscreen"
        @navigate="onOpenRelative"
      >
        <template #header="{ frontmatter }">
          <details v-if="Object.keys(frontmatter).length" class="reading-properties">
            <summary>Document properties</summary>
            <DocumentProperties :frontmatter="frontmatter" />
          </details>
        </template>
      </DocumentRenderer>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import DocumentRenderer from "../organisms/DocumentRenderer.vue";
import DocumentProperties from "./DocumentProperties.vue";
import UIcon from "../atoms/UIcon.vue";
import type {
  ReaderDocument,
  ReaderListingItem,
  ReaderReference,
} from "./readerDocument";
import { containReaderKeys } from "../../utils/readingDocument";

const props = withDefaults(
  defineProps<{
    doc: ReaderDocument;
    queue?: ReaderReference[];
    position?: number;
    sourceLabel?: string;
    loading?: boolean;
    allowFolderNavigation?: boolean;
  }>(),
  {
    queue: () => [],
    position: -1,
    sourceLabel: "",
    loading: false,
    allowFolderNavigation: true,
  },
);

const emit = defineEmits<{
  (event: "close"): void;
  (event: "navigate", offset: number): void;
  (event: "openItem", item: ReaderListingItem): void;
  (event: "openRelative", href: string): void;
}>();

const drawer = ref<HTMLElement | null>(null);
const readerBody = ref<HTMLElement | null>(null);
const fullscreenButton = ref<HTMLElement | null>(null);
const renderer = ref<InstanceType<typeof DocumentRenderer> | null>(null);
const fullscreen = ref(false);
const queue = computed(() => props.queue ?? []);
const position = computed(() => props.position ?? -1);
const parentPath = computed(() =>
  props.doc.path.includes("/")
    ? props.doc.path.slice(0, props.doc.path.lastIndexOf("/"))
    : "",
);

function onKeydown(event: KeyboardEvent) {
  containReaderKeys(event, drawer.value, fullscreen.value, () => {
    fullscreen.value = false;
    fullscreenButton.value?.focus();
  });
}

function onOpenRelative(href: string) {
  emit("openRelative", href);
}

watch(fullscreen, async () => {
  await nextTick();
  fullscreenButton.value?.focus();
});

watch(
  () => [props.doc.path, props.doc.title],
  async () => {
    await nextTick();
    readerBody.value?.scrollTo?.({ top: 0 });
  },
);

onMounted(() => document.addEventListener("keydown", onKeydown));
onBeforeUnmount(() => document.removeEventListener("keydown", onKeydown));
</script>

<style scoped>
.doc-sidepanel {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  width: min(480px, 100vw);
  display: flex;
  flex-direction: column;
  background: var(--usx-color-surface);
  border-left: var(--usx-border-width) solid var(--usx-color-border);
  box-shadow: var(--usx-shadow-lg);
  z-index: 1000;
}

.doc-sidepanel--fullscreen {
  inset: 0;
  width: 100%;
  max-width: none;
  border: 0;
}

.doc-sidepanel__bar {
  display: flex;
  align-items: center;
  box-sizing: border-box;
  min-height: 48px;
  height: 48px;
  padding: 4px 12px;
  gap: 8px;
  flex-shrink: 0;
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  font-family: var(--usx-font-family-sans);
}

.doc-sidepanel__bar button.usx-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  flex: 0 0 36px;
  width: 36px;
  height: 36px;
  min-height: 36px;
  margin: 0;
  padding: 0;
  border: 0;
  box-shadow: none;
  background: transparent;
  color: var(--usx-color-on-surface-muted);
  border-radius: var(--usx-radius-sm);
}

.doc-sidepanel__bar button.usx-btn:hover {
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface);
}

.doc-sidepanel__bar button.usx-btn:focus-visible {
  outline: var(--usx-border-width-thick) solid var(--usx-color-primary);
  outline-offset: 1px;
}

.doc-sidepanel__bar :deep(.u-icon) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--usx-icon-size);
  height: var(--usx-icon-size);
  font-size: var(--usx-icon-size);
  line-height: 1;
}

.doc-sidepanel__title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
  line-height: var(--usx-line-height-tight);
}

.doc-sidepanel__close {
  color: var(--usx-color-on-surface-muted);
}

.reading-location {
  padding: 6px 12px;
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
  overflow-wrap: anywhere;
}

.reading-location > div {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.reading-location .usx-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 32px;
  min-height: 32px;
  padding: 0 6px;
  margin: 0;
  border: 0;
  background: transparent;
  line-height: 1;
}

.doc-sidepanel__body {
  flex: 1;
  overflow-y: auto;
  padding: clamp(1rem, 3vw, 3rem);
}

.doc-sidepanel__listing {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}

.doc-sidepanel__row {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border-radius: var(--usx-radius-sm);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface);
  cursor: pointer;
  min-height: var(--usx-touch-min);
}

.doc-sidepanel__row:hover {
  background: var(--usx-color-surface-variant);
}

.doc-sidepanel__row-name {
  flex: 1;
}

.doc-sidepanel__source {
  max-inline-size: none;
  margin: 0;
}

.doc-sidepanel__source pre {
  margin: 0;
  white-space: pre;
}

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
</style>
