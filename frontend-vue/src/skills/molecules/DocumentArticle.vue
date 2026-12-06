<template>
  <DocumentRenderer
    ref="renderer"
    :content="content"
    :extract-headings="true"
    :neutralize-external-links="true"
    :hydrate-diagrams="true"
    @navigate="onNavigate"
  >
    <template #header="{ frontmatter, title }">
      <details v-if="Object.keys(frontmatter).length" class="reading-properties">
        <summary>Document properties</summary>
        <DocumentProperties :frontmatter="frontmatter" />
      </details>
      <details v-if="headings.length > 1" class="reading-contents">
        <summary>Contents</summary>
        <nav aria-label="Document contents">
          <button
            v-for="heading in headings"
            :key="heading.id"
            class="usx-btn"
            @click="scrollTo(heading.id)"
          >
            {{ heading.text }}
          </button>
        </nav>
      </details>
    </template>
  </DocumentRenderer>
</template>

<script setup lang="ts">
import { ref, computed } from "vue";
import DocumentRenderer from "../organisms/DocumentRenderer.vue";
import DocumentProperties from "./DocumentProperties.vue";

const props = defineProps<{ content: string }>();
const emit = defineEmits<{ navigate: [path: string] }>();

const renderer = ref<InstanceType<typeof DocumentRenderer> | null>(null);
const headings = computed(() => renderer.value?.headings ?? []);

function onNavigate(path: string) {
  emit("navigate", path);
}

function scrollTo(id: string) {
  renderer.value?.scrollToHeading(id);
}
</script>

<style scoped>
.reading-article {
  width: 100%;
  max-inline-size: var(--usx-prose-width);
  margin-inline: auto;
  text-align: left;
}
.reading-prose {
  max-inline-size: none;
  margin: 0;
  overflow-wrap: anywhere;
}
.reading-prose :deep(h1),
.reading-prose :deep(h2),
.reading-prose :deep(h3) {
  scroll-margin-top: var(--usx-spacing-lg);
}
.reading-prose :deep(pre) {
  overflow-x: auto;
}
.reading-prose :deep(img) {
  max-width: 100%;
}
.reading-contents {
  font-family: var(--usx-font-family-sans);
  margin-bottom: var(--usx-spacing-lg);
}
.reading-contents nav {
  display: grid;
  justify-items: start;
}
.reading-contents .usx-btn {
  text-align: left;
}
</style>
