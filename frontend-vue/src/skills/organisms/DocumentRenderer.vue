<template>
  <div class="document-renderer" :class="`document-renderer--${format}`">
    <slot name="header" :frontmatter="parsed.frontmatter" :title="title" />

    <div v-if="format === 'story' && slides.length > 1" class="document-renderer__story">
      <div class="document-renderer__slide-bar">
        <button
          class="document-renderer__slide-btn"
          :disabled="currentSlide === 0"
          @click="currentSlide--"
          aria-label="Previous slide"
        >
          <UIcon name="chevron_left" />
        </button>
        <span class="document-renderer__slide-counter">
          {{ currentSlide + 1 }} / {{ slides.length }}
        </span>
        <button
          class="document-renderer__slide-btn"
          :disabled="currentSlide === slides.length - 1"
          @click="currentSlide++"
          aria-label="Next slide"
        >
          <UIcon name="chevron_right" />
        </button>
      </div>
      <div class="document-renderer__slide-content" v-html="slides[currentSlide]" ref="slideContent" />
    </div>

    <div v-else class="document-renderer__prose usx-prose" v-html="html" ref="proseContent" @click="onLink" />

    <div v-if="loading" class="document-renderer__loading">
      <UIcon name="sync" /> Rendering…
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * @component DocumentRenderer
 * @description Core document rendering organism. Handles markdown parsing, format detection,
 * frontmatter extraction, TOC/heading extraction, citation handling, diagram hydration,
 * and sanitization. Consumed by thin presenter components (DocumentArticle, MarkdownPreview,
 * DocumentReaderDrawer) and surfaces directly.
 * @category skills/organisms
 */
import { ref, watch, onMounted, onBeforeUnmount, nextTick, computed } from "vue";
import UIcon from "../atoms/UIcon.vue";
import {
  renderDocument,
  renderProseFast,
  sanitize,
  type MarkdownFormat,
  type RenderResult,
} from "../../utils/markdownRenderer";
import { hydrateDiagrams } from "../../utils/diagramHydrator";
import { parseReadingDocument, containReaderKeys } from "../../utils/readingDocument";
import type { Frontmatter } from "../../utils/frontmatterParser";

interface Props {
  content: string;
  filename?: string;
  format?: MarkdownFormat;
  extractHeadings?: boolean;
  neutralizeExternalLinks?: boolean;
  hydrateDiagrams?: boolean;
  fullscreen?: boolean;
  initialSlide?: number;
}

const props = withDefaults(defineProps<Props>(), {
  format: "prose" as MarkdownFormat,
  extractHeadings: true,
  neutralizeExternalLinks: true,
  hydrateDiagrams: true,
  fullscreen: false,
  initialSlide: 0,
});

const emit = defineEmits<{
  navigate: [path: string];
  slideChange: [index: number];
  loaded: [result: RenderResult];
  error: [err: Error];
}>();

const proseContent = ref<HTMLElement | null>(null);
const slideContent = ref<HTMLElement | null>(null);
const rootRef = ref<HTMLElement | null>(null);

const html = ref("");
const parsed = computed(() => parseReadingDocument(props.content));
const format = ref<MarkdownFormat>(props.format);
const slides = ref<string[]>([]);
const currentSlide = ref(props.initialSlide);
const loading = ref(false);
const headings = ref<Array<{ id: string; text: string; level: number }>>([]);
const title = computed(() => {
  const fmTitle = parsed.value.frontmatter.title;
  if (typeof fmTitle === "string" && fmTitle.trim()) return fmTitle.trim();
  const headingMatch = parsed.value.body.match(/^\s*#\s+([^\r\n]+)/);
  return headingMatch?.[1].trim() || "Untitled";
});

const leadingHeadingMatch = computed(() => parsed.value.body.match(/^\s*#\s+([^\r\n]+)/));
const readingBody = computed(() =>
  parsed.value.body.slice(leadingHeadingMatch.value?.[0].length || 0),
);

watch(
  () => [props.content, props.extractHeadings],
  () => {
    if (!props.extractHeadings || !props.content) {
      headings.value = [];
      return;
    }
    const list: Array<{ id: string; text: string; level: number }> = [];
    const lines = readingBody.value.split("\n");
    for (const line of lines) {
      const match = line.match(/^(#{1,3})\s+(.+)$/);
      if (match) {
        const level = match[1].length;
        const text = match[2].trim().replace(/[#*_`]/g, "");
        const id = text
          .toLowerCase()
          .replace(/[^\w\s-]/g, "")
          .replace(/\s+/g, "-");
        list.push({ id, text, level });
      }
    }
    headings.value = list;
  },
  { immediate: true },
);

async function update() {
  if (!props.content) {
    html.value = "";
    format.value = "prose";
    slides.value = [];
    emit("loaded", { html: "", format: "prose", frontmatter: {} });
    return;
  }

  loading.value = true;
  try {
    let result: RenderResult;
    if (props.format === "prose" && !props.filename?.endsWith(".marp.md")) {
      html.value = renderProseFast(props.content);
      format.value = "prose";
      result = {
        html: html.value,
        format: "prose",
        frontmatter: parsed.value.frontmatter,
      };
    } else {
      result = await renderDocument(props.content, props.filename);
      html.value = result.html;
      format.value = result.format;

      if (result.format === "story") {
        const parser = new DOMParser();
        const doc = parser.parseFromString(result.html, "text/html");
        const sections = doc.querySelectorAll("section");
        if (sections.length > 1) {
          slides.value = Array.from(sections).map((s) => s.outerHTML);
          currentSlide.value = Math.min(props.initialSlide, slides.value.length - 1);
        } else {
          slides.value = [];
        }
      } else {
        slides.value = [];
      }
    }

    if (props.neutralizeExternalLinks && format.value === "prose") {
      const parser = new DOMParser();
      const document = parser.parseFromString(html.value, "text/html");
      document
        .querySelectorAll('a[href^="http://"], a[href^="https://"]')
        .forEach((link) => {
          const href = link.getAttribute("href") || "";
          const citation = document.createElement("span");
          citation.className = "wiki-citation";
          citation.dataset.source = "web";
          try {
            citation.textContent = `Source: ${new URL(href).hostname.replace(/^www\./, "")}`;
          } catch {
            citation.textContent = `Source: ${href}`;
          }
          citation.title = href;
          link.replaceWith(citation);
        });
      html.value = sanitize(document.body.innerHTML);
    }

    emit("loaded", result);
  } catch (err) {
    const error = err instanceof Error ? err : new Error(String(err));
    html.value = `<div class="document-renderer__error">Failed to render: ${error.message}</div>`;
    emit("error", error);
  } finally {
    loading.value = false;
    await nextTick();
    if (props.hydrateDiagrams) {
      await hydrateDiagrams(rootRef.value);
    }
  }
}

watch(
  () => props.content,
  update,
  { immediate: true },
);

watch(
  () => props.filename,
  () => {
    if (props.filename) {
      format.value = props.format;
    }
  },
);

watch(currentSlide, async () => {
  await nextTick();
  if (props.hydrateDiagrams) {
    await hydrateDiagrams(rootRef.value);
  }
  emit("slideChange", currentSlide.value);
});

const handleKeydown = (event: KeyboardEvent) => {
  if (!props.fullscreen) return;
  containReaderKeys(event, rootRef.value, true, () => {});
};

onMounted(() => {
  document.addEventListener("keydown", handleKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("keydown", handleKeydown);
});

function onLink(event: MouseEvent) {
  const link = (event.target as HTMLElement).closest("a");
  const href = link?.getAttribute("href");
  if (href && !/^(?:[a-z]+:|#|\/\/)/i.test(href)) {
    event.preventDefault();
    emit("navigate", href);
  }
}

defineExpose({
  update,
  scrollToHeading: (id: string) => {
    const el = rootRef.value?.querySelector(`[id="${id}"]`);
    el?.scrollIntoView({ behavior: "smooth", block: "start" });
  },
  goToSlide: (index: number) => {
    if (index >= 0 && index < slides.value.length) {
      currentSlide.value = index;
    }
  },
  headings,
});
</script>

<style scoped>
.document-renderer {
  font-family: var(--usx-font-family-reading, var(--usx-font-family-serif));
  height: 100%;
  overflow-y: auto;
  background-color: var(--usx-color-background);
}

.document-renderer--prose {
  padding: clamp(var(--usx-spacing-md), 4vw, calc(var(--usx-spacing-2xl) * 1.5));
  max-inline-size: var(--usx-prose-width);
  margin-inline: auto;
}

/* Prose content styles (global: apply inside v-html) */
.document-renderer--prose :deep(hr) {
  display: none;
}

.document-renderer--prose :deep(h2) {
  border-block-end: 0;
  padding-block-end: 0;
}

/* Story slide viewer */
.document-renderer--story {
  height: 100%;
  display: flex;
  flex-direction: column;
}

.document-renderer__slide-bar {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border-bottom: 1px solid var(--usx-color-border);
  background-color: var(--usx-color-surface-variant);
  flex-shrink: 0;
  position: sticky;
  top: 0;
  z-index: 10;
}

.document-renderer__slide-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: transparent;
  cursor: pointer;
  color: var(--usx-color-on-surface);
}

.document-renderer__slide-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.document-renderer__slide-counter {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
  min-width: 56px;
  text-align: center;
}

.document-renderer__slide-content {
  flex: 1;
  padding: var(--usx-spacing-2xl);
  min-height: 300px;
  overflow-y: auto;
}

/* Loading */
.document-renderer__loading {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  justify-content: center;
  padding: var(--usx-spacing-xl);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}

/* Error */
.document-renderer__error {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: var(--usx-spacing-md);
  color: var(--usx-color-danger);
  background: color-mix(in srgb, var(--usx-color-danger) 10%, transparent);
  border-radius: var(--usx-radius-sm);
  font-size: var(--usx-font-size-sm);
}

/* Scrollbar */
.document-renderer::-webkit-scrollbar {
  width: 6px;
}
.document-renderer::-webkit-scrollbar-thumb {
  background-color: var(--usx-color-border);
  border-radius: 3px;
}

/* Diagram & Chart containers */
.document-renderer :deep(.md-diagram) {
  margin-block: var(--usx-spacing-lg);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
  border: var(--usx-border-width) solid var(--usx-color-border);
  overflow: hidden;
  position: relative;
}

.document-renderer :deep(.md-diagram__viewport) {
  padding: var(--usx-spacing-md);
  display: flex;
  justify-content: center;
  align-items: center;
  overflow-x: auto;
}

.document-renderer :deep(.md-diagram__viewport svg),
.document-renderer :deep(.md-diagram--chart svg) {
  max-width: 100%;
  height: auto;
}

.document-renderer :deep(.md-diagram__toolbar) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--usx-spacing-xs) var(--usx-spacing-md);
  background: var(--usx-color-surface-variant);
  border-block-end: var(--usx-border-width) solid var(--usx-color-border);
  font-size: var(--usx-font-size-xs);
  font-family: var(--usx-font-family-mono);
}

.document-renderer :deep(.md-diagram__label) {
  color: var(--usx-color-primary);
  font-weight: var(--usx-font-weight-semibold);
  letter-spacing: var(--usx-letter-spacing-wide);
  text-transform: uppercase;
  font-size: var(--usx-font-size-xs);
}

.document-renderer :deep(.md-diagram__actions) {
  display: flex;
  align-items: center;
  gap: 6px;
}

.document-renderer :deep(.md-diagram__btn) {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--usx-radius-sm);
  background: transparent;
  border: var(--usx-border-width) solid var(--usx-color-border);
  color: var(--usx-color-on-surface-muted);
  font-size: 11px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.document-renderer :deep(.md-diagram__btn:hover) {
  background: var(--usx-color-surface-hover);
  color: var(--usx-color-on-surface);
  border-color: var(--usx-color-primary);
}

.document-renderer :deep(.md-diagram__source) {
  padding: var(--usx-spacing-sm);
  border-block-start: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-background);
}

.document-renderer :deep(.md-diagram__source pre) {
  margin: 0;
  padding: 0;
  background: transparent;
}

.document-renderer :deep(.md-diagram__error) {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: var(--usx-spacing-sm);
  color: var(--usx-color-danger);
  background: color-mix(in srgb, var(--usx-color-danger) 10%, transparent);
  font-size: 12px;
}

/* Teletext Screen Display */
.document-renderer :deep(.teletext-screen) {
  background: var(--gridcore-palette-0) !important;
  color: var(--gridcore-palette-7) !important;
  font-family: "VT323", "Press Start 2P", monospace !important;
  font-size: 16px !important;
  line-height: var(--usx-line-height-tight) !important;
  letter-spacing: var(--usx-letter-spacing-wide);
  padding: var(--usx-spacing-md) !important;
  border: var(--usx-border-width-thick) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  overflow-x: auto;
}

/* KaTeX Math Display */
.document-renderer :deep(.katex-display) {
  margin: var(--usx-spacing-md) 0;
  overflow-x: auto;
  overflow-y: hidden;
  padding: var(--usx-spacing-xs) 0;
}

/* Citation styling */
.document-renderer :deep(.wiki-citation) {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 6px;
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--usx-color-primary) 30%, transparent);
  border-radius: var(--usx-radius-sm);
  font-size: var(--usx-font-size-xs);
  font-family: var(--usx-font-family-mono);
  color: var(--usx-color-primary);
  cursor: help;
}
</style>
