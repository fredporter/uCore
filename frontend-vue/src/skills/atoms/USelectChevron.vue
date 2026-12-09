<template>
  <span class="u-select-chevron">
    <slot />
    <UIcon class="u-select-chevron__icon" name="expand_more" :size="20" aria-hidden="true" />
  </span>
</template>

<script setup lang="ts">
import UIcon from "./UIcon.vue";
</script>

<style scoped>
.u-select-chevron {
  position: relative;
  display: block;
  min-inline-size: 0;
}

.u-select-chevron :slotted(select) {
  appearance: none;
  box-sizing: border-box;
  inline-size: 100%;
  min-inline-size: 0;
  min-block-size: var(--usx-touch-min);
  margin: 0;
  padding-inline: var(--usx-spacing-sm) calc(20px + 2 * var(--usx-spacing-sm));
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-sm);
  background: var(--usx-color-surface);
  color: var(--usx-color-on-surface);
  font: inherit;
  text-overflow: ellipsis;
  box-shadow: none;
}

.u-select-chevron :slotted(select:focus) {
  box-shadow: none;
}

.u-select-chevron :slotted(select:focus-visible) {
  outline: 2px solid var(--usx-color-primary);
  outline-offset: -2px;
}

.u-select-chevron__icon {
  position: absolute;
  inset-block-start: 50%;
  inset-inline-end: var(--usx-spacing-sm);
  transform: translateY(-50%);
  color: var(--usx-color-on-surface-muted);
  pointer-events: none;
}
</style>
