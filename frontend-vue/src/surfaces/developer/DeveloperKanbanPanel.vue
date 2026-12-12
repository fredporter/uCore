<template>
  <section class="kanban-panel" aria-labelledby="kanban-panel-heading">
    <div class="kanban-panel__header">
      <h2 id="kanban-panel-heading">Cline Kanban</h2>
      <UBadge v-if="status" :type="status.running === true ? 'success' : status.running === false ? 'warning' : 'info'" size="sm">
        {{ status.running === true ? 'Running' : status.running === false ? 'Stopped' : 'Unknown' }}
      </UBadge>
    </div>
    <p class="kanban-panel__note">
      The Cline-owned development board on this Mac (loopback port 3484).
      Starting it here only starts or attaches to that one board and refreshes
      the <code>kanban.json</code> export — it does not launch Cline model
      rounds, which stay with uEngineering and your own sessions.
    </p>
    <p v-if="loading" role="status">Checking Kanban…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <template v-else-if="status">
      <dl class="kanban-panel__facts">
        <dt>Board</dt>
        <dd>
          <a :href="status.url" target="_blank" rel="noopener noreferrer">{{ status.url }}</a>
          <span v-if="status.engineering_running"> · uEngineering board also running</span>
        </dd>
        <dt>Export</dt>
        <dd>
          <code>{{ status.export }}</code>
          <span v-if="status.export_age_seconds != null"> · updated {{ exportAgeLabel }}</span>
        </dd>
      </dl>
      <div class="kanban-panel__actions">
        <button type="button" class="usx-btn" :disabled="busy" @click="start">
          <UIcon name="play_arrow" aria-hidden="true" />
          {{ status.running ? 'Start / attach' : 'Start' }}
        </button>
        <button type="button" class="usx-btn" :disabled="busy" @click="openBoard('ucore')">
          <UIcon name="open_in_new" aria-hidden="true" /> Open uCore board
        </button>
        <button type="button" class="usx-btn" :disabled="busy" @click="openBoard('ucode')">
          <UIcon name="open_in_new" aria-hidden="true" /> Open uCode board
        </button>
        <button type="button" class="usx-btn usx-btn--ghost" :disabled="busy" @click="refresh">
          <UIcon name="refresh" aria-hidden="true" /> Refresh status
        </button>
      </div>
      <p v-if="message" role="status">{{ message }}</p>
      <p class="kanban-panel__note">
        To stop a board uCore started, close its terminal window or press
        Ctrl-C in the window running <code>python3 scripts/dev_kanban.py</code>;
        a board started elsewhere is yours to stop the same way. Turning
        Auto-Start off (Snackbar, when Advanced is on) stops future automatic
        starts but does not stop a running board.
      </p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import UIcon from '../../skills/atoms/UIcon.vue'
import UBadge from '../../skills/atoms/UBadge.vue'

interface KanbanStatus {
  running: boolean | null
  url: string
  engineering_url: string
  engineering_running: boolean
  export: string
  export_modified: string | null
  export_age_seconds: number | null
  boards: Record<string, string>
  success?: boolean
  started?: boolean
  message?: string
}

const status = ref<KanbanStatus | null>(null)
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const message = ref('')

const exportAgeLabel = computed(() => {
  const seconds = status.value?.export_age_seconds
  if (seconds == null) return ''
  if (seconds < 60) return `${seconds}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
})

async function readPayload(response: Response): Promise<KanbanStatus> {
  const payload = await response.json().catch(() => ({})) as KanbanStatus & { error?: string }
  if (!response.ok) throw new Error(payload.message || payload.error || `Kanban request failed (${response.status}).`)
  return payload
}

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    const response = await fetch('/api/engineering/kanban', {
      headers: { Accept: 'application/json' },
      signal: AbortSignal.timeout(8000),
    })
    status.value = await readPayload(response)
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'Kanban status unavailable.'
    status.value = null
  } finally {
    loading.value = false
  }
}

async function start() {
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const response = await fetch('/api/engineering/kanban/ensure', {
      method: 'POST',
      signal: AbortSignal.timeout(45000),
    })
    const payload = await readPayload(response)
    status.value = payload
    message.value = payload.message || (payload.started ? 'Kanban started.' : 'Kanban is running.')
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'Kanban could not be started.'
    await refresh()
  } finally {
    busy.value = false
  }
}

async function openBoard(board: 'ucore' | 'ucode') {
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const response = await fetch(`/api/engineering/kanban/open/${board}`, {
      method: 'POST',
      signal: AbortSignal.timeout(45000),
    })
    const payload = await readPayload(response)
    status.value = { ...(status.value as KanbanStatus), ...payload }
    message.value = payload.message || 'Kanban opened in Safari.'
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'Kanban could not be opened.'
    await refresh()
  } finally {
    busy.value = false
  }
}

onMounted(refresh)
</script>

<style scoped>
.kanban-panel { display: grid; gap: var(--usx-spacing-sm); }
.kanban-panel__header { display: flex; align-items: center; gap: var(--usx-spacing-sm); }
.kanban-panel__header h2 { margin: 0; font-size: var(--usx-font-size-lg); }
.kanban-panel__note { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); margin: 0; }
.kanban-panel__facts { display: grid; grid-template-columns: max-content 1fr; gap: var(--usx-spacing-xs) var(--usx-spacing-sm); margin: 0; font-size: var(--usx-font-size-sm); }
.kanban-panel__facts dt { color: var(--usx-color-on-surface-muted); font-weight: var(--usx-font-weight-semibold); }
.kanban-panel__facts dd { margin: 0; overflow-wrap: anywhere; }
.kanban-panel__actions { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-sm); }
</style>

