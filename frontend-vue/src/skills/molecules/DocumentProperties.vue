<template>
  <dl v-if="properties.length" class="document-properties usx-frontmatter-card" aria-label="Document properties">
    <div v-for="(property, index) in properties" :key="`${property.key}:${index}`" class="document-properties__box usx-frontmatter-chip" :class="{ 'document-properties__box--wide': property.value.length > 64 }">
      <dt>{{ property.key.replaceAll('_', ' ') }}</dt><dd>{{ property.value }}</dd>
    </div>
  </dl>
</template>
<script setup lang="ts">
import { computed } from 'vue';
import { readingProperties } from '../../utils/readingDocument';
const props = defineProps<{ frontmatter: Record<string, unknown> }>();
const properties = computed(() => readingProperties(props.frontmatter));
</script>
<style scoped>
.document-properties { gap: var(--usx-spacing-sm); margin: 0 0 var(--usx-spacing-lg); padding: var(--usx-spacing-sm) var(--usx-spacing-md); font-family: var(--usx-font-family-sans); font-size: var(--usx-font-size-xs); line-height: var(--usx-line-height-normal); text-align: left; }
.document-properties__box { display: flex; flex-direction: column; gap: var(--usx-spacing-1); box-sizing: border-box; min-width: 0; max-width: 100%; margin: 0; overflow-wrap: anywhere; }
.document-properties__box--wide { flex-basis: 100%; }
dt { margin: 0; padding: 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); line-height: var(--usx-line-height-tight); }
dd { min-width: 0; margin: 0; padding: 0; color: var(--usx-color-on-surface); line-height: var(--usx-line-height-normal); }
</style>
