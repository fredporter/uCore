<template>
  <SystemPageRecipeView :recipe="systemPageRecipe" />
</template>

<script setup lang="ts">
import { computed } from 'vue';
import SystemPageRecipeView from '../../recipes/components/SystemPageRecipeView.vue';
import type { SystemPageRecipe } from '../../recipes/recipes';
import { useSnackbarOpsStore } from '../../stores/snackbarOps';

const props = defineProps<{
  srv: ReturnType<typeof useSnackbarOpsStore>
}>();

const srv = props.srv;

const systemPageRecipe = computed<SystemPageRecipe>(() => {
  const healthPct = srv.healthPct;
  const upCount = srv.upCount;
  const downCount = srv.downCount;
  const degradedCount = srv.degradedCount;
  const totalServices = srv.services.length;

  // Determine health code based on health percentage
  let code = 'S100';
  let heading = 'System Healthy';
  let summary = 'All services are operating normally.';

  if (healthPct < 50) {
    code = 'S500';
    heading = 'System Critical';
    summary = 'Multiple services are down or degraded. Immediate attention required.';
  } else if (healthPct < 80) {
    code = 'S300';
    heading = 'System Degraded';
    summary = 'Some services are experiencing issues. Investigation recommended.';
  } else if (healthPct < 100) {
    code = 'S101';
    heading = 'System Partially Healthy';
    summary = 'Most services operational with minor issues.';
  }

  return {
    id: 'server-system-page',
    recipe: 'system-page',
    paradigm: 'usx',
    version: 1,
    title: 'Server System Status',
    description: 'Real-time system health and service status overview',
    code,
    icon: 'health_and_safety',
    heading,
    summary,
    facts: [
      { label: 'Health Score', value: `${healthPct}%` },
      { label: 'Services Online', value: `${upCount} of ${totalServices}` },
      { label: 'Services Degraded', value: degradedCount.toString() },
      { label: 'Services Offline', value: downCount.toString() },
      { label: 'Last Check', value: new Date().toLocaleString() },
    ],
    steps: [
      'Review service statuses in the Services tab',
      'Check logs for error details in the Logs tab',
      'Restart degraded services if needed',
      'Verify Ollama and uCore processes are running',
    ],
    suggestions: [
      { label: 'View Services', to: '/server?tab=services' },
      { label: 'View Logs', to: '/server?tab=logs' },
      { label: 'Open Dashboard', to: '/server?tab=dashboard' },
    ],
    actions: [
      { label: 'Refresh Health', variant: 'primary', action: 'refresh' },
      { label: 'Restart All Services', variant: 'danger', action: 'restart-all' },
    ],
    footnote: 'System health is polled every 15 seconds. Data reflects last successful probe.',
  };
});

function handleAction(action: string) {
  if (action === 'refresh') {
    srv.fetchHealth();
    srv.fetchUnifiedServices();
  } else if (action === 'restart-all') {
    // This would call an API to restart services
    alert('Restart functionality would be implemented via API call');
  }
}
</script>