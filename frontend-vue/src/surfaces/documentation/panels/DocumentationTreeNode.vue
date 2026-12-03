<template>
  <li v-if="visible" class="docs-nav__item">
    <details v-if="item.is_dir" class="docs-nav__folder" :open="open || Boolean(filter)">
      <summary class="docs-nav__summary">
        <UIcon name="folder" aria-hidden="true" />
        <span class="docs-nav__label">{{ item.name }}</span>
        <span class="docs-nav__count">{{ documentCount }}</span>
      </summary>
      <ul class="docs-nav__list">
        <DocumentationTreeNode
          v-for="child in item.children ?? []"
          :key="`${child.path}:${child.name}`"
          :item="child"
          :active="active"
          :filter="filter"
          @select="emit('select', $event)"
        />
      </ul>
    </details>
    <button
      v-else
      type="button"
      class="docs-nav__link"
      :class="{ 'docs-nav__link--active': isActive }"
      :aria-current="isActive ? 'page' : undefined"
      @click="emit('select', selection)"
    >
      <UIcon name="description" aria-hidden="true" />
      <span class="docs-nav__label">{{ item.title || item.name }}</span>
    </button>
  </li>
</template>

<script setup lang="ts">
import { computed } from "vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import {
  countDocuments,
  type DocumentationSelection,
  type DocumentationTreeItem,
} from "../documentationNav";

const props = withDefaults(
  defineProps<{
    item: DocumentationTreeItem;
    active: DocumentationSelection | null;
    filter?: string;
    open?: boolean;
  }>(),
  { filter: "", open: false },
);

const emit = defineEmits<{
  (event: "select", selection: DocumentationSelection): void;
}>();

const documentCount = computed(() => countDocuments(props.item.children ?? []));
const isActive = computed(
  () => props.active?.source === props.item.source && props.active?.path === props.item.path,
);
const selection = computed<DocumentationSelection>(() => ({
  source: props.item.source,
  path: props.item.path,
  title: props.item.title || props.item.name,
}));

function searchText(item: DocumentationTreeItem): string {
  return `${item.title ?? ""} ${item.name} ${item.path}`.toLocaleLowerCase();
}

function matches(item: DocumentationTreeItem, query: string): boolean {
  if (!query) return true;
  if (!item.is_dir) return searchText(item).includes(query);
  return (item.children ?? []).some((child) => matches(child, query));
}

const visible = computed(() =>
  matches(props.item, props.filter.trim().toLocaleLowerCase()),
);
</script>

<style scoped>
.docs-nav__item {
  margin: 0;
  padding: 0;
}

.docs-nav__folder {
  margin: 0;
}

.docs-nav__summary {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  min-height: var(--usx-touch-min);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-on-surface-muted);
  cursor: pointer;
  font-size: var(--usx-font-size-sm);
  list-style: none;
}

.docs-nav__summary::-webkit-details-marker {
  display: none;
}

.docs-nav__summary:hover {
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface);
}

.docs-nav__label {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.docs-nav__count {
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-xs);
  font-variant-numeric: tabular-nums;
}

.docs-nav__list {
  list-style: none;
  margin: 0;
  padding: 0 0 0 var(--usx-spacing-sm);
}

.docs-nav__link {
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
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
  text-align: start;
  cursor: pointer;
}

.docs-nav__link:hover {
  background: var(--usx-color-surface-variant);
}

.docs-nav__link--active {
  color: var(--usx-color-primary);
  background: var(--usx-color-surface-variant);
  font-weight: var(--usx-font-weight-semibold);
}
</style>
