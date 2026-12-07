<template>
  <section>
    <h2>Operations</h2>
    <p>View and manage Developer operations for {{ repository }}.</p>
    <div v-if="operations.length === 0" class="empty-state">No operations</div>
    <ul v-else class="operations-list">
      <li v-for="op in operations" :key="op.id" class="operation-item">
        <div class="operation-header">
          <strong>{{ op.action }}</strong>
          <span class="status" :class="op.status">{{ op.status }}</span>
        </div>
        <p class="operation-prompt">{{ op.prompt }}</p>
        <div class="operation-actions">
          <button class="usx-btn usx-btn--ghost usx-btn--sm" @click="cancel(op.id)" :disabled="op.status !== 'queued' && op.status !== 'running'">Cancel</button>
        </div>
      </li>
    </ul>
  </section>
</template>
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useShellStore } from '../../stores/shell'
import UIcon from '../../skills/atoms/UIcon.vue'

const props = defineProps<{ repository: string; file?: string }>()
const shell = useShellStore()

interface Operation {
  id: string
  action: string
  prompt: string
  status: string
  repository: string
}

const operations = ref<Operation[]>([])

async function fetchOperations() {
  try {
    const res = await fetch(`/api/developer/operations?repository=${encodeURIComponent(props.repository)}`, {
      signal: AbortSignal.timeout(5000)
    })
    if (res.ok) {
      const data = await res.json()
      operations.value = data.operations || []
    }
  } catch {}
}

async function cancel(id: string) {
  try {
    const res = await fetch(`/api/developer/operations/${id}/cancel`, {
      method: 'POST',
      signal: AbortSignal.timeout(5000)
    })
    if (res.ok) await fetchOperations()
  } catch {}
}

onMounted(fetchOperations)
</script>
<style scoped>
.empty-state { color: var(--usx-color-on-surface-muted); padding: var(--usx-spacing-md); }
.operations-list { list-style: none; padding: 0; margin: 0; }
.operation-item { border: var(--usx-border-width) solid var(--usx-color-border); border-radius: var(--usx-radius-md); padding: var(--usx-spacing-md); margin-bottom: var(--usx-spacing-sm); background: var(--usx-color-surface); }
.operation-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: var(--usx-spacing-xs); }
.operation-prompt { font-size: var(--usx-font-size-sm); color: var(--usx-color-on-surface-muted); margin: 0 0 var(--usx-spacing-sm); }
.operation-actions { display: flex; gap: var(--usx-spacing-xs); }
.status { font-size: var(--usx-font-size-xs); padding: 2px var(--usx-spacing-xs); border-radius: var(--usx-radius-sm); }
.status.queued { background: color-mix(in srgb, var(--usx-color-warning) 20%, transparent); color: var(--usx-color-warning); }
.status.running { background: color-mix(in srgb, var(--usx-color-primary) 20%, transparent); color: var(--usx-color-primary); }
.status.completed { background: color-mix(in srgb, var(--usx-color-success) 20%, transparent); color: var(--usx-color-success); }
.status.cancelled { background: color-mix(in srgb, var(--usx-color-on-surface-muted) 20%, transparent); color: var(--usx-color-on-surface-muted); }
.status.failed { background: color-mix(in srgb, var(--usx-color-danger) 20%, transparent); color: var(--usx-color-danger); }
.status.awaiting_approval { background: color-mix(in srgb, var(--usx-color-info) 20%, transparent); color: var(--usx-color-info); }
</style>
