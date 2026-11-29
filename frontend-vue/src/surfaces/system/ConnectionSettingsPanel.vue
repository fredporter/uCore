<template>
  <section class="connections-settings">
    <header>
      <h2>Connections</h2>
      <RouterLink class="usx-btn" :to="{ name: 'vault-records', query: vaultQuery }"><UIcon name="folder_open" /> Open Vault records</RouterLink>
    </header>
    <div v-if="providerMode !== 'all'">
      <RouterLink class="usx-btn" to="/system?tab=connections">Show all connections</RouterLink>
    </div>
    <ConnectionsPanel connections-only :provider-mode="providerMode" />
    <DroneGrantsPanel v-if="providerMode !== 'local'" />
    <details v-if="apps.length">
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
const apps = ref<{ id: string; name: string; description: string; url: string; points: string[]; mode: string }[]>([]);
const vaultQuery = computed(() => ({
  collection: route.query.collection,
  account: route.query.account,
  record: route.query.record,
}));
const providerMode = computed(() => {
  if (route.query.workspace === 'apple') return 'local';
  if (route.query.workspace === 'google') return 'cloud';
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
.connections-settings { display: grid; gap: var(--usx-spacing-md); }
.connections-settings header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--usx-spacing-sm); }
</style>
