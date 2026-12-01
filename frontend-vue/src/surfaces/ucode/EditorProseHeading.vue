<script setup lang="ts">
defineProps<{
  title: string;
  measurements: readonly string[];
}>();
</script>

<template>
  <header class="editor-prose-heading usx-prose">
    <h1>{{ title }}</h1>
    <div class="usx-frontmatter-card" aria-label="Lattice measurements">
      <span v-for="measurement in measurements" :key="measurement" class="usx-frontmatter-chip">
        {{ measurement }}
      </span>
    </div>
  </header>
</template>

<style scoped>
.editor-prose-heading {
  max-width: none;
  margin: 0;
  padding: .75rem 1rem .65rem;
  flex: none;
}
.editor-prose-heading h1 {
  margin: 0 0 .4rem;
  font-size: clamp(1.15rem, 2vw, 1.5rem);
}
.editor-prose-heading .usx-frontmatter-card {
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
}
</style>
