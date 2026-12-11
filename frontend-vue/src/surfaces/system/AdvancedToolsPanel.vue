<template>
  <section class="advanced-tools" aria-labelledby="advanced-tools-heading">
    <h3 id="advanced-tools-heading">Advanced tools &amp; Wizard workspace</h3>
    <p class="advanced-tools__intro">
      Reviewed Google, engineering and surface-recipe workflows with their
      capability, effect and status stated plainly. Opening an entry goes to
      its owning surface, which keeps its own checks; capability comes from
      your role, never from the Advanced display toggle.
    </p>
    <SystemCatalogue v-model:query="query" :items="catalogueItems" :selected-id="selectedId"
      filter-label="Filter advanced tools" view-label="Advanced tools view"
      empty-message="No tools match your filter."
      :unavailable="loading || !!error || !entries.length" @select="showEntry" />
    <p v-if="loading" role="status">Loading advanced tools…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!entries.length">No advanced tools are catalogued.</p>
    <section v-else-if="selectedEntry" class="advanced-tools__detail" aria-labelledby="advanced-detail-title">
      <h4 id="advanced-detail-title" ref="detailTitle" tabindex="-1">{{ selectedEntry.title }}</h4>
      <p>{{ selectedEntry.description }}</p>
      <dl>
        <dt>Kind</dt><dd>{{ selectedEntry.kind }}</dd>
        <dt>Status</dt><dd>{{ statusLabel(selectedEntry) }}</dd>
        <dt>Capability</dt><dd>{{ selectedEntry.capability }}{{ selectedEntry.available ? "" : " — not held by this profile" }}</dd>
        <dt>Effect</dt><dd>{{ selectedEntry.effect }}</dd>
        <dt>Owner</dt><dd>{{ selectedEntry.owner }}</dd>
        <dt>Provenance</dt><dd>{{ selectedEntry.provenance || "—" }}</dd>
        <dt>Detail</dt><dd>{{ selectedEntry.detail }}</dd>
      </dl>
      <RouterLink v-if="selectedEntry.destination" class="usx-btn" :to="selectedEntry.destination">
        <UIcon name="open_in_new" aria-hidden="true" /> Open {{ selectedEntry.title }}
      </RouterLink>
      <p v-else class="advanced-tools__note">No in-app action: this entry is reference or retired by design.</p>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import { UCORE_BASE } from "../../api/base";
import SystemCatalogue from "./SystemCatalogue.vue";
import UIcon from "../../skills/atoms/UIcon.vue";

interface AdvancedEntry {
  id: string;
  kind: string;
  title: string;
  description: string;
  owner: string;
  capability: string;
  effect: string;
  status: string;
  destination: string | null;
  detail: string;
  provenance: string;
  available: boolean;
}

const KIND_ICONS: Record<string, string> = {
  workflow: "hub",
  skill: "school",
  application: "dns",
  recipe: "dashboard",
};

function statusLabel(entry: AdvancedEntry): string {
  if (!entry.available && entry.status === "runnable") return "Runnable — capability not held";
  return entry.status;
}

const entries = ref<AdvancedEntry[]>([]);
const query = ref("");
const selectedId = ref("");
const detailTitle = ref<HTMLElement | null>(null);
const loading = ref(false);
const error = ref("");

const filteredEntries = computed(() => {
  const search = query.value.trim().toLowerCase();
  return entries.value.filter(entry =>
    [entry.title, entry.id, entry.description, entry.kind, entry.status, entry.capability]
      .some(value => value.toLowerCase().includes(search)),
  );
});

const catalogueItems = computed(() => filteredEntries.value.map(entry => ({
  id: entry.id,
  title: entry.title,
  description: `${entry.kind} · ${statusLabel(entry)} · ${entry.effect}`,
  icon: KIND_ICONS[entry.kind] || "hub",
})));

const selectedEntry = computed(() => filteredEntries.value.find(entry => entry.id === selectedId.value));

async function showEntry(id: string) {
  selectedId.value = id;
  await nextTick();
  detailTitle.value?.focus();
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/advanced-tools`, {
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw new Error("Advanced tools catalogue unavailable");
    const data = await response.json();
    if (!Array.isArray(data.entries)) throw new Error("Invalid advanced tools catalogue");
    entries.value = data.entries;
  } catch {
    error.value = "Could not load the advanced tools catalogue. Reload the page to try again.";
    entries.value = [];
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.advanced-tools {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--usx-spacing-sm);
  min-inline-size: 0;
}
h3, h4, dd { margin: 0; }
.advanced-tools__intro, .advanced-tools__note { color: var(--usx-color-on-surface-muted); }
.advanced-tools__detail { padding: var(--usx-spacing-md); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); }
dl {
  display: grid;
  grid-template-columns: minmax(0, max-content) minmax(0, 1fr);
  gap: var(--usx-spacing-xs) var(--usx-spacing-sm);
  overflow-wrap: anywhere;
}
</style>
