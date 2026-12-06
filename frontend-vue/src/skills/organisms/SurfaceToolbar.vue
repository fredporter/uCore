<template>
  <header class="surface-toolbar" :class="`surface-toolbar--${density}`" role="toolbar" :aria-label="label">
    <div class="surface-toolbar__left" v-if="$slots.left">
      <slot name="left" />
    </div>
    <div class="surface-toolbar__center" v-if="$slots.center">
      <slot name="center" />
    </div>
    <div class="surface-toolbar__right" v-if="$slots.right">
      <slot name="right" />
    </div>
    <div class="surface-toolbar__overflow" v-if="$slots.overflow">
      <slot name="overflow" />
    </div>
  </header>
</template>

<script setup lang="ts">
/**
 * @component SurfaceToolbar
 * @description Canonical panel-level toolbar organism. Provides consistent density,
 * iconography, focus states, and responsive layout for all surface panels.
 * @category skills/organisms
 * @props {string} density - 'comfortable' | 'compact' | 'minimal'
 * @props {string} label - ARIA label for the toolbar
 * @slots left - Primary actions (left-aligned)
 * @slots center - Title, breadcrumbs, status (center-aligned)
 * @slots right - Secondary actions, view toggles (right-aligned)
 * @slots overflow - Additional actions in dropdown/menu
 */
import { computed } from "vue";

interface Props {
  density?: "comfortable" | "compact" | "minimal";
  label?: string;
}

const props = withDefaults(defineProps<Props>(), {
  density: "comfortable",
  label: "Panel actions",
});

const densityClass = computed(() => props.density);
</script>

<style scoped>
.surface-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface-variant);
  font-family: var(--usx-font-family-sans);
  flex-shrink: 0;
}

.surface-toolbar--comfortable {
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  gap: var(--usx-spacing-md);
  min-height: 48px;
}

.surface-toolbar--compact {
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  gap: var(--usx-spacing-xs);
  min-height: 36px;
}

.surface-toolbar--minimal {
  padding: var(--usx-spacing-1) var(--usx-spacing-xs);
  gap: var(--usx-spacing-1);
  min-height: 32px;
  border-bottom: none;
  background: transparent;
}

.surface-toolbar__left,
.surface-toolbar__center,
.surface-toolbar__right,
.surface-toolbar__overflow {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.surface-toolbar__left {
  flex: 0 0 auto;
}

.surface-toolbar__center {
  flex: 1 1 auto;
  justify-content: center;
  min-width: 0;
}

.surface-toolbar__right {
  flex: 0 0 auto;
  margin-left: auto;
}

.surface-toolbar__overflow {
  flex: 0 0 auto;
}

/* Button styling within toolbar */
.surface-toolbar :deep(.usx-btn) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--usx-spacing-1);
  border: var(--usx-border-width) solid transparent;
  border-radius: var(--usx-radius-sm);
  background: transparent;
  color: var(--usx-color-on-surface);
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
  font-weight: var(--usx-font-weight-medium);
  cursor: pointer;
  transition: all var(--usx-transition-fast);
}

.surface-toolbar--comfortable :deep(.usx-btn) {
  min-height: 36px;
  padding: 0 var(--usx-spacing-sm);
}

.surface-toolbar--compact :deep(.usx-btn) {
  min-height: 28px;
  padding: 0 var(--usx-spacing-xs);
  font-size: var(--usx-font-size-xs);
}

.surface-toolbar--minimal :deep(.usx-btn) {
  min-height: 24px;
  padding: 0 var(--usx-spacing-1);
  font-size: var(--usx-font-size-xs);
}

.surface-toolbar :deep(.usx-btn--icon) {
  padding: 0;
  width: 32px;
  height: 32px;
}

.surface-toolbar--compact :deep(.usx-btn--icon) {
  width: 28px;
  height: 28px;
}

.surface-toolbar--minimal :deep(.usx-btn--icon) {
  width: 24px;
  height: 24px;
}

.surface-toolbar :deep(.usx-btn:hover) {
  background: var(--usx-color-surface-hover);
}

.surface-toolbar :deep(.usx-btn:focus-visible) {
  outline: var(--usx-border-width-thick) solid var(--usx-color-primary);
  outline-offset: 2px;
}

.surface-toolbar :deep(.usx-btn:disabled) {
  opacity: 0.4;
  cursor: not-allowed;
}

.surface-toolbar :deep(.u-icon) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: var(--usx-icon-size);
  line-height: 1;
}

.surface-toolbar :deep(.usx-btn--primary) {
  background: var(--usx-color-primary);
  border-color: var(--usx-color-primary);
  color: var(--usx-color-on-primary);
}

.surface-toolbar :deep(.usx-btn--primary:hover) {
  background: var(--usx-color-primary-hover);
  border-color: var(--usx-color-primary-hover);
}

.surface-toolbar :deep(.usx-btn--secondary) {
  background: var(--usx-color-surface);
  border-color: var(--usx-color-border);
  color: var(--usx-color-on-surface);
}

.surface-toolbar :deep(.usx-btn--ghost) {
  background: transparent;
  border-color: transparent;
}

.surface-toolbar :deep(.usx-btn--ghost:hover) {
  background: var(--usx-color-surface-hover);
}

/* Select/input within toolbar */
.surface-toolbar :deep(select),
.surface-toolbar :deep(input[type="search"]) {
  min-height: 32px;
  padding: 0 var(--usx-spacing-sm);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-background);
  color: var(--usx-color-on-surface);
  font-family: var(--usx-font-family-sans);
  font-size: var(--usx-font-size-sm);
}

.surface-toolbar--compact :deep(select),
.surface-toolbar--compact :deep(input[type="search"]) {
  min-height: 28px;
  padding: 0 var(--usx-spacing-xs);
  font-size: var(--usx-font-size-xs);
}

/* Divider */
.surface-toolbar__divider {
  width: 1px;
  height: 20px;
  background: var(--usx-color-border);
  margin: 0 var(--usx-spacing-xs);
}

.surface-toolbar--compact .surface-toolbar__divider {
  height: 16px;
}

/* Title text in center slot */
.surface-toolbar :deep(.surface-toolbar__title) {
  margin: 0;
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.surface-toolbar--compact :deep(.surface-toolbar__title) {
  font-size: var(--usx-font-size-sm);
}

/* Responsive: stack on narrow */
@media (max-width: 480px) {
  .surface-toolbar {
    flex-direction: column;
    align-items: stretch;
  }
  
  .surface-toolbar__left,
  .surface-toolbar__center,
  .surface-toolbar__right,
  .surface-toolbar__overflow {
    width: 100%;
    justify-content: space-between;
  }
  
  .surface-toolbar__center {
    order: -1;
  }
}
</style>
