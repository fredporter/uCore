<template>
  <aside class="docs-sidebar" aria-label="Documentation navigation">
    <div class="docs-sidebar__head">
      <label class="docs-sidebar__filter">
        <UIcon name="search" aria-hidden="true" />
        <input
          v-model="filter"
          type="search"
          placeholder="Filter documentation"
          aria-label="Filter documentation"
        />
      </label>
      <button
        type="button"
        class="usx-btn"
        aria-label="Refresh documentation"
        title="Refresh documentation"
        :disabled="loading"
        @click="emit('refresh')"
      >
        <UIcon :name="loading ? 'sync' : 'refresh'" aria-hidden="true" />
      </button>
    </div>

    <nav class="docs-sidebar__nav" aria-label="Documentation">
      <button
        type="button"
        class="docs-nav__home"
        :class="{ 'docs-nav__home--active': !active }"
        @click="emit('overview')"
      >
        <UIcon name="library_books" aria-hidden="true" />
        <span>Documentation overview</span>
      </button>

      <section v-if="outline.length" class="docs-sidebar__outline" aria-label="On this page">
        <h2>On this page</h2>
        <ul class="docs-outline__list">
          <li v-for="item in outline" :key="item.id">
            <button
              type="button"
              class="docs-outline__link"
              :style="{ paddingInlineStart: `calc(var(--usx-spacing-sm) * ${item.level})` }"
              @click="emit('outline', item.id)"
            >
              {{ item.text }}
            </button>
          </li>
        </ul>
      </section>

      <p v-if="error" class="docs-sidebar__empty" role="alert">{{ error }}</p>
      <p v-else-if="loading && !groups.length" class="docs-sidebar__empty" role="status">Loading documentation…</p>
      <p v-else-if="!groups.length" class="docs-sidebar__empty">Documentation sources are unavailable.</p>

      <section v-for="group in groups" :key="group.id" class="docs-sidebar__group">
        <h2 class="docs-sidebar__group-title">
          {{ group.name }} <span>{{ group.documentCount }}</span>
        </h2>
        <ul class="docs-nav__list docs-nav__list--root">
          <DocumentationTreeNode
            v-for="item in group.items"
            :key="`${group.id}:${item.path}:${item.name}`"
            :item="item"
            :active="active"
            :filter="filter"
            :open="true"
            @select="emit('select', $event)"
          />
        </ul>
      </section>
    </nav>
  </aside>
</template>

<script setup lang="ts">
import { ref } from "vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import DocumentationTreeNode from "./DocumentationTreeNode.vue";
import type {
  DocumentationGroup,
  DocumentationOutlineItem,
  DocumentationSelection,
} from "../documentationNav";

withDefaults(
  defineProps<{
    groups: DocumentationGroup[];
    active: DocumentationSelection | null;
    outline: DocumentationOutlineItem[];
    loading?: boolean;
    error?: string;
  }>(),
  { loading: false, error: "" },
);

const emit = defineEmits<{
  (event: "overview"): void;
  (event: "select", selection: DocumentationSelection): void;
  (event: "outline", id: string): void;
  (event: "refresh"): void;
}>();

const filter = ref("");
</script>

<style scoped>
.docs-sidebar {
  display: flex;
  flex-direction: column;
  flex: 0 0 clamp(15rem, 26%, 22rem);
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  border-inline-end: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface);
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
}

.docs-sidebar__head {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-sm);
  border-block-end: var(--usx-border-width) solid var(--usx-color-border);
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--usx-color-surface);
}

.docs-sidebar__filter {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  flex: 1;
  min-width: 0;
  padding-inline: var(--usx-spacing-sm);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface-muted);
}

.docs-sidebar__filter input {
  inline-size: 100%;
  min-width: 0;
  height: 32px;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--usx-color-on-surface);
  font: inherit;
}

.docs-sidebar__filter input:focus-visible {
  outline: none;
}

.docs-sidebar__nav {
  padding: var(--usx-spacing-sm);
}

.docs-nav__home {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  inline-size: 100%;
  min-height: var(--usx-touch-min);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border: 0;
  border-radius: var(--usx-radius-sm);
  background: transparent;
  color: var(--usx-color-on-surface);
  font: inherit;
  font-weight: var(--usx-font-weight-semibold);
  text-align: start;
  cursor: pointer;
}

.docs-nav__home:hover,
.docs-nav__home--active {
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-primary);
}

.docs-sidebar__group {
  margin-block-start: var(--usx-spacing-md);
}

.docs-sidebar__group-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-xs);
  margin: 0 0 var(--usx-spacing-xs);
  padding-inline: var(--usx-spacing-sm);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-semibold);
  letter-spacing: var(--usx-letter-spacing-wide);
  text-transform: uppercase;
}

.docs-sidebar__group-title span {
  font-variant-numeric: tabular-nums;
}

.docs-nav__list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.docs-sidebar__empty {
  margin: var(--usx-spacing-sm);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
}

.docs-sidebar__outline {
  margin-block-start: auto;
  padding: var(--usx-spacing-md) var(--usx-spacing-sm);
  border-block-start: var(--usx-border-width) solid var(--usx-color-border);
}

.docs-sidebar__outline h2 {
  margin: 0 0 var(--usx-spacing-xs);
  padding-inline: var(--usx-spacing-sm);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-semibold);
  letter-spacing: var(--usx-letter-spacing-wide);
  text-transform: uppercase;
}

.docs-outline__list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.docs-outline__link {
  inline-size: 100%;
  min-height: var(--usx-touch-min-sm);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border: 0;
  border-radius: var(--usx-radius-sm);
  background: transparent;
  color: var(--usx-color-on-surface);
  font: inherit;
  text-align: start;
  cursor: pointer;
}

.docs-outline__link:hover {
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-primary);
}

@media (max-width: 48rem) {
  .docs-sidebar {
    flex-basis: 40%;
  }
}
</style>
