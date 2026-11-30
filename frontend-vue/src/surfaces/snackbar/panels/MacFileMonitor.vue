<template>
  <section v-if="status" class="surface__panel">
    <h3>Mac working folders</h3>
    <button class="usx-btn" type="button" :disabled="loading" @click="load">
      <UIcon name="refresh" /> Refresh observations
    </button>
    <p v-if="error || status.error" role="alert">{{ error || status.error }}</p>
    <p v-if="!status.configured" class="monitor-hint">
      Monitoring is off. Set UCORE_MAC_MONITOR_PROFILE and UCORE_MAC_MONITOR_ROOTS for the owning
      local profile, then restart uCore.
    </p>
    <template v-else>
      <details v-for="(folder, name) in status.folders || {}" :key="name">
        <summary>
          {{ name }} · {{ label(folder.state) }}<template v-if="folder.evicted">
            · {{ folder.evicted }} in iCloud</template>
        </summary>
        <p v-if="folder.error">{{ folder.error }}</p>
        <p v-if="folder.available_bytes !== undefined">
          {{ size(folder.available_bytes) }} available on volume
        </p>
        <ul v-if="folder.review_candidates?.length" aria-label="Largest observed files">
          <li v-for="candidate in folder.review_candidates" :key="candidate.path">
            {{ candidate.path }} · {{ size(candidate.allocated_bytes) }} allocated
          </li>
        </ul>
      </details>
      <details v-if="status.events?.length">
        <summary>Recent changes</summary>
        <ul>
          <li v-for="(event, index) in status.events.slice().reverse()" :key="index">
            {{ event.folder }} · {{ label(event.kind) }} ·
            <template v-if="event.previous_path">{{ event.previous_path }} → </template>{{ event.path }}
            · {{ new Date(event.observed_at).toLocaleString() }}
          </li>
        </ul>
      </details>
    </template>
  </section>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { UCORE_BASE } from "../../../api/base";
import { useIdentityStore } from "../../../stores/identity";
import UIcon from "../../../skills/atoms/UIcon.vue";

type Status = {
  configured: boolean;
  error?: string;
  folders?: Record<string, { state: string; error?: string; available_bytes?: number; evicted?: number;
    review_candidates?: { path: string; allocated_bytes: number }[] }>;
  events?: { kind: string; folder: string; path: string; previous_path?: string; observed_at: string }[];
};

const LABELS: Record<string, string> = {
  observed: "Watched",
  waiting: "Waiting for the first scan",
  unavailable: "Unavailable",
  oversized: "Too large to track",
  appeared: "appeared",
  disappeared: "disappeared",
  changed: "changed",
  moved: "moved",
  evicted: "evicted to iCloud",
  restored: "restored from iCloud",
  allocation_changed: "allocation changed",
};

const identity = useIdentityStore();
const status = ref<Status | null>(null);
const error = ref("");
const loading = ref(false);
let generation = 0;

function label(value: string) {
  return LABELS[value] || value.replaceAll("_", " ");
}

function size(bytes: number) {
  return `${(bytes / 1_048_576).toLocaleString(undefined, { maximumFractionDigits: 1 })} MiB`;
}

async function load() {
  const current = ++generation;
  loading.value = true;
  error.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/mac/files/monitor`, { signal: AbortSignal.timeout(5000) });
    if (generation !== current) return;
    if (!response.ok) {
      if (status.value) error.value = "Monitor status unavailable";
      return;
    }
    const snapshot = await response.json();
    if (generation === current) status.value = snapshot;
  } catch {
    if (generation === current && status.value) error.value = "Monitor status unavailable";
  } finally {
    if (generation === current) loading.value = false;
  }
}

watch(() => identity.activeProfileId, () => {
  status.value = null;
  void load();
}, { immediate: true });
</script>
