<template>
  <section class="connections-settings">
    <header class="connections-heading">
      <h2>{{ feeds ? "Feeds" : "Connections" }}</h2>
      <RouterLink class="usx-btn" aria-label="Open Vault records" :to="{ name: 'vault-records', query: vaultQuery }"><UIcon name="folder_open" aria-hidden="true" /> Vault records</RouterLink>
    </header>
    <div v-if="providerMode === 'local' || providerMode === 'cloud'">
      <RouterLink class="usx-btn" to="/system?tab=connections">Show all connections</RouterLink>
    </div>
    <ConnectionsPanel connections-only :feed-catalogue="feeds" :provider-mode="providerMode" />
    <div v-if="providerMode !== 'local' || apps.length" class="connection-extras">
    <DroneGrantsPanel v-if="providerMode === 'all' || providerMode === 'cloud'" class="connection-extra-card" />
    <details v-if="apps.length" class="connection-extra-card">
      <summary>Recommended apps</summary>
      <ul>
        <li v-for="app in apps" :key="app.id">
          <h3>{{ app.name }}</h3>
          <p>{{ app.description }}</p>
          <small>{{ app.points.join(' · ') }} · {{ app.mode.replaceAll('-', ' ') }}</small>
          <a :href="app.url" target="_blank" rel="noopener noreferrer">Official site <UIcon name="open_in_new" /></a>
        </li>
      </ul>
    </details>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute } from 'vue-router';
import { UCORE_BASE } from '../../api/base';
import UIcon from '../../skills/atoms/UIcon.vue';
import ConnectionsPanel from './ConnectionsPanel.vue';
import DroneGrantsPanel from './DroneGrantsPanel.vue';

const route = useRoute();
const props = defineProps<{ feeds?: boolean; providerMode?: 'all' | 'local' | 'cloud' | 'linux' }>();
const apps = ref<{ id: string; name: string; description: string; url: string; points: string[]; mode: string }[]>([]);
const vaultQuery = computed(() => ({
  collection: route.query.collection,
  account: route.query.account,
  record: route.query.record,
}));
/** A workspace passes its own mode; the legacy `?workspace=` entry keeps working. */
const providerMode = computed<'all' | 'local' | 'cloud' | 'linux'>(() => {
  if (props.providerMode) return props.providerMode;
  if (route.query.workspace === 'apple') return 'local';
  if (route.query.workspace === 'google') return 'cloud';
  if (route.query.workspace === 'linux') return 'linux';
  return 'all';
});

onMounted(async () => {
  try {
    const response = await fetch(`${UCORE_BASE}/api/apps`);
    if (response.ok) apps.value = (await response.json()).apps ?? [];
  } catch {
    // The app catalogue is optional.
  }
});
</script>

<style scoped>
.connections-settings { display: grid; gap: var(--usx-spacing-md); max-width: 78rem; margin-inline: auto; padding: 0; }
.connections-heading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--usx-spacing-sm); }
.connections-heading h2 { margin: 0; }
.connections-heading .usx-btn { display: inline-flex; align-items: center; gap: var(--usx-spacing-xs); min-height: 32px; margin: 0; padding: 4px 8px; font-size: var(--usx-font-size-sm); }
.connection-extras { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 23rem), 1fr)); align-items: start; gap: var(--usx-spacing-md); }
.connection-extras > .connection-extra-card {
  min-width: 0;
  margin: 0;
  padding: var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg);
  background: var(--usx-color-surface);
  overflow-wrap: anywhere;
}
</style>
