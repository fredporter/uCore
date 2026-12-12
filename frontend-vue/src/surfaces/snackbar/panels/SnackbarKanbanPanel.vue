<template>
  <details v-if="preferences.advancedView" class="kanban-menu" @toggle="onToggle">
    <summary>Cline Kanban</summary>
    <p class="kanban-menu__note">
      Loopback board on this Mac (127.0.0.1:3484). <strong>Start</strong> starts or attaches to the
      one board and refreshes its export. <strong>Top</strong> brings the board to the foreground,
      opening it when needed. <strong>Auto-Start</strong> is an explicit opt-in, off by default:
      when on, uCore starts the board at launch and reuses a healthy one already running.
      Advanced only controls whether this section is shown — starting the board still needs a
      Wizard (system_admin) profile.
    </p>
    <p v-if="loading" role="status">Checking Kanban…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <template v-else-if="status">
      <p role="status">
        {{ statusLabel }}<span v-if="status.export_age_seconds != null"> · export updated {{ exportAgeLabel }}</span>
      </p>
      <div class="kanban-menu__actions">
        <button type="button" class="usx-btn" :disabled="busy" @click="start">
          <UIcon name="play_arrow" aria-hidden="true" /> Start
        </button>
        <button type="button" class="usx-btn" :disabled="busy" @click="top">
          <UIcon name="open_in_new" aria-hidden="true" /> Top
        </button>
        <label class="kanban-menu__autostart">
          <input
            type="checkbox"
            :checked="preferences.kanbanAutoStart"
            :disabled="busy || savingPreference"
            @change="setAutoStart(($event.target as HTMLInputElement).checked)"
          />
          Auto-Start
        </label>
      </div>
      <p v-if="message" role="status">{{ message }}</p>
      <p class="kanban-menu__note">
        To disable Auto-Start, turn it off here (or in Settings preferences) — it stays off across
        restarts until you turn it on again. Turning Advanced off hides this section but does not
        change Auto-Start or stop a running board. To stop a board uCore started, close its
        terminal window or press Ctrl-C in the window running
        <code>python3 scripts/dev_kanban.py</code>.
      </p>
    </template>
  </details>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useSettingsStore } from '../../../stores/settings'
import UIcon from '../../../skills/atoms/UIcon.vue'

interface KanbanStatus {
  running: boolean | null
  url: string
  engineering_running: boolean
  export_age_seconds: number | null
  success?: boolean
  started?: boolean
  message?: string
}

const preferences = useSettingsStore()
const status = ref<KanbanStatus | null>(null)
const loading = ref(false)
const busy = ref(false)
const savingPreference = ref(false)
const error = ref('')
const message = ref('')

const statusLabel = computed(() => {
  if (!status.value) return ''
  if (status.value.running === true) return 'Kanban is running.'
  if (status.value.running === false) return 'Kanban is stopped.'
  return 'Kanban state is unknown — the board did not answer in time.'
})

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

async function onToggle(event: Event) {
  if (!(event.currentTarget as HTMLDetailsElement).open || status.value || loading.value) return
  await refresh()
}

async function act(path: string, fallback: string) {
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const response = await fetch(path, { method: 'POST', signal: AbortSignal.timeout(45000) })
    const payload = await readPayload(response)
    status.value = { ...(status.value as KanbanStatus), ...payload }
    message.value = payload.message || fallback
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'Kanban action failed.'
    await refresh()
  } finally {
    busy.value = false
  }
}

function start() { return act('/api/engineering/kanban/ensure', 'Kanban is ready.') }
function top() { return act('/api/engineering/kanban/open/ucore', 'Kanban opened in Safari.') }

async function setAutoStart(enabled: boolean) {
  savingPreference.value = true
  error.value = ''
  message.value = ''
  preferences.setKanbanAutoStart(enabled)
  try {
    await preferences.save()
    if (preferences.syncError) {
      preferences.setKanbanAutoStart(!enabled)
      error.value = `Auto-Start could not be saved: ${preferences.syncError}`
      return
    }
    message.value = enabled
      ? 'Auto-Start on. uCore will start or attach to the board at launch; turning Advanced off hides this section but keeps the opt-in.'
      : 'Auto-Start off. A running board is not stopped; uCore will not start it automatically.'
  } finally {
    savingPreference.value = false
  }
}
</script>

<style scoped>
.kanban-menu { margin: var(--usx-spacing-sm) 0; }
.kanban-menu__note { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); }
.kanban-menu__actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--usx-spacing-sm); }
.kanban-menu__autostart { display: inline-flex; align-items: center; gap: var(--usx-spacing-xs); font-size: var(--usx-font-size-sm); }
</style>

