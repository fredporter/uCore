<template>
  <section class="knowledge-index usx-prose usx-prose--full" aria-labelledby="wiki-library-title">
    <header class="knowledge-index__header">
      <p class="knowledge-index__eyebrow">Knowledge index</p>
      <h1 id="wiki-library-title" tabindex="-1">Global Knowledge</h1>
      <p class="knowledge-index__lede">
        A calm, offline reference library. Layer 0 canon lives in
        <code>~/Public/global-knowledge</code>; personal and shared overlays
        resolve above it without changing the source.
      </p>
      <div class="usx-frontmatter-card" aria-label="Knowledge index summary">
        <span class="usx-frontmatter-chip"><strong>{{ topics.length }}</strong> {{ topics.length === 1 ? "topic" : "topics" }}</span>
        <span class="usx-frontmatter-chip"><strong>{{ totalDocuments }}</strong> {{ totalDocuments === 1 ? "document" : "documents" }}</span>
        <span class="usx-frontmatter-chip">Layer 0 canon</span>
        <span class="usx-frontmatter-chip">100% offline</span>
      </div>
    </header>

    <div class="knowledge-index__actions" aria-label="Knowledge index actions">
      <button type="button" class="usx-btn usx-btn--primary" @click="emit('search')">
        <UIcon name="search" aria-hidden="true" /> Search the library
      </button>
      <button type="button" class="usx-btn wiki-index-browse" @click="emit('browse')">
        <UIcon name="folder_open" aria-hidden="true" /> Browse files
      </button>
      <button type="button" class="usx-btn" :disabled="loading" @click="emit('refresh')">
        <UIcon :name="loading ? 'sync' : 'refresh'" aria-hidden="true" />
        {{ loading ? "Refreshing…" : "Refresh" }}
      </button>
      <button v-if="advanced" type="button" class="usx-btn" @click="emit('federation')">
        <UIcon name="hub" aria-hidden="true" /> Knowledge layers
      </button>
    </div>

    <p v-if="loading" class="knowledge-index__status" role="status">Loading library…</p>
    <p v-else-if="error" class="knowledge-index__status knowledge-index__status--error" role="alert">{{ error }}</p>

    <template v-else>
      <section class="knowledge-index__layers" aria-labelledby="knowledge-layers-title">
        <h2 id="knowledge-layers-title">Layers</h2>
        <div class="knowledge-layer-grid">
          <article v-for="layer in layers" :key="layer.id" class="knowledge-layer-card">
            <span class="knowledge-layer-card__icon"><UIcon :name="layer.icon" aria-hidden="true" /></span>
            <div class="knowledge-layer-card__body">
              <h3>{{ layer.title }}</h3>
              <p>{{ layer.path }}</p>
            </div>
            <span class="knowledge-layer-card__count">{{ layer.count }}</span>
            <button type="button" class="usx-btn" @click="emit('search', layer.zone)">
              Search {{ layer.short }}
            </button>
          </article>
        </div>
      </section>

      <section aria-labelledby="knowledge-topics-title">
        <h2 id="knowledge-topics-title">Topics</h2>
        <p v-if="!topics.length">
          The Global Knowledge collection is unavailable. Check the library in Public and refresh.
        </p>
        <ul v-else class="knowledge-topic-grid">
          <li v-for="topic in topics" :key="topic.path">
            <button type="button" class="knowledge-topic-card" @click="emit('openTopic', topic)">
              <span class="knowledge-topic-card__icon"><UIcon :name="topicIcon(topic.name)" aria-hidden="true" /></span>
              <span class="knowledge-topic-card__body">
                <span class="knowledge-topic-card__title">{{ topic.name }}</span>
                <span class="knowledge-topic-card__meta">
                  {{ topic.count }} {{ topic.count === 1 ? "document" : "documents" }}
                </span>
                <span class="knowledge-topic-card__hint">
                  {{ topic.overviewPath ? "Read the topic overview" : "Browse the topic" }}
                </span>
              </span>
            </button>
          </li>
        </ul>
      </section>

      <section v-if="rootDocuments.length" aria-labelledby="knowledge-guides-title">
        <h2 id="knowledge-guides-title">Guides &amp; standards</h2>
        <ul class="knowledge-doc-list">
          <li v-for="doc in rootDocuments" :key="doc.path">
            <button type="button" class="usx-btn" @click="emit('openDocument', doc)">
              <UIcon name="description" aria-hidden="true" /> {{ doc.title || doc.name }}
            </button>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted } from "vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import { useVaultPathsStore } from "../../../stores/vaultPaths";
import type {
  KnowledgeDocumentView,
  KnowledgeLayerCounts,
  KnowledgeTopicView,
} from "../documentationNav";

const props = defineProps<{
  topics: KnowledgeTopicView[];
  rootDocuments: KnowledgeDocumentView[];
  layerCounts: KnowledgeLayerCounts;
  totalDocuments: number;
  loading: boolean;
  error: string;
  advanced: boolean;
}>();

const emit = defineEmits<{
  (event: "openTopic", topic: KnowledgeTopicView): void;
  (event: "openDocument", doc: KnowledgeDocumentView): void;
  (event: "search", zone?: "all" | "personal" | "public" | "shared"): void;
  (event: "browse"): void;
  (event: "refresh"): void;
  (event: "federation"): void;
}>();

const vaultPaths = useVaultPathsStore();
onMounted(() => void vaultPaths.load());

const layers = computed(() => [
  {
    id: "personal",
    title: "Personal Vault",
    short: "personal",
    path: vaultPaths.effective.user,
    zone: "personal" as const,
    icon: "person",
    count: props.layerCounts.personal,
  },
  {
    id: "shared",
    title: "Shared Vaults",
    short: "shared",
    path: vaultPaths.effective.shared,
    zone: "shared" as const,
    icon: "groups",
    count: props.layerCounts.shared,
  },
  {
    id: "public",
    title: "Public Canon",
    short: "canon",
    path: `${vaultPaths.effective.public}/global-knowledge`,
    zone: "public" as const,
    icon: "verified",
    count: props.layerCounts.public,
  },
]);

const TOPIC_ICONS: Record<string, string> = {
  communication: "forum",
  datasets: "database",
  fire: "local_fire_department",
  food: "restaurant",
  learn: "school",
  making: "construction",
  medical: "medical_services",
  navigation: "explore",
  reference: "menu_book",
  research: "science",
  shelter: "home",
  skills: "handyman",
  standards: "rule",
  survival: "forest",
  tech: "memory",
  water: "water_drop",
  wellbeing: "self_improvement",
};

function topicIcon(name: string): string {
  return TOPIC_ICONS[name.toLocaleLowerCase()] ?? "folder";
}
</script>

<style scoped>
.knowledge-index {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xl);
  box-sizing: border-box;
  inline-size: min(100%, 96rem);
  margin-inline: auto;
  padding: clamp(var(--usx-spacing-md), 3vw, var(--usx-spacing-2xl));
}

.knowledge-index__header,
.knowledge-index__lede {
  max-inline-size: var(--usx-prose-width);
}

.knowledge-index__eyebrow {
  margin: 0 0 var(--usx-spacing-xs);
  color: var(--usx-color-on-surface-muted);
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-semibold);
  letter-spacing: var(--usx-letter-spacing-wide);
  text-transform: uppercase;
}

.knowledge-index__header h1 {
  margin-block-start: 0;
}

.knowledge-index__lede {
  font-size: var(--usx-font-size-base);
}

.knowledge-index__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

.knowledge-index__status {
  margin: 0;
  color: var(--usx-color-on-surface-muted);
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
}

.knowledge-index__status--error {
  color: var(--usx-color-danger);
}

.knowledge-layer-grid,
.knowledge-topic-grid,
.knowledge-doc-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.knowledge-layer-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
  gap: var(--usx-spacing-md);
}

.knowledge-layer-card {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
  font-family: var(--usx-font-family-sans);
}

.knowledge-layer-card__icon,
.knowledge-topic-card__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  inline-size: var(--usx-touch-min);
  block-size: var(--usx-touch-min);
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-primary);
  font-size: var(--usx-icon-size-lg);
}

.knowledge-layer-card__body {
  flex: 1;
  min-inline-size: 8rem;
}

.knowledge-layer-card h3 {
  margin: 0;
  font-size: var(--usx-font-size-base);
}

.knowledge-layer-card p {
  margin: 0;
  color: var(--usx-color-on-surface-muted);
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-xs);
}

.knowledge-layer-card__count {
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
  font-variant-numeric: tabular-nums;
}

.knowledge-layer-card .usx-btn {
  flex-basis: 100%;
  justify-content: flex-start;
}

.knowledge-topic-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 15rem), 1fr));
  gap: var(--usx-spacing-sm);
  margin-block-start: var(--usx-spacing-sm);
}

.knowledge-topic-card {
  display: flex;
  align-items: flex-start;
  gap: var(--usx-spacing-sm);
  inline-size: 100%;
  block-size: 100%;
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
  cursor: pointer;
  text-align: start;
  font-family: var(--usx-font-family-sans);
  transition:
    border-color var(--usx-transition-fast),
    background var(--usx-transition-fast);
}

.knowledge-topic-card:hover,
.knowledge-topic-card:focus-visible {
  border-color: var(--usx-color-primary);
  background: var(--usx-color-surface-hover);
}

.knowledge-topic-card__body {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
  min-inline-size: 0;
}

.knowledge-topic-card__title {
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
}

.knowledge-topic-card__meta {
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-xs);
}

.knowledge-topic-card__hint {
  color: var(--usx-color-primary);
  font-size: var(--usx-font-size-xs);
}

.knowledge-doc-list {
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

.knowledge-doc-list .usx-btn {
  justify-content: flex-start;
}
</style>
