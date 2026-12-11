<template>
  <section class="apps" aria-label="Applications">
    <header>
      <div>
        <h3><UIcon name="apps" aria-hidden="true" /> Applications</h3>
        <p v-if="loaded && apps.length" class="summary">{{ summary }}</p>
      </div>
    </header>

    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!loaded" role="status">Reading the reviewed catalogue…</p>
    <p v-else-if="!apps.length" class="empty" role="status">No applications are catalogued.</p>

    <template v-else>
      <ul class="catalogue">
        <li v-for="row in apps" :key="row.id" class="app" :class="`app--${row.state}`">
          <header class="app-head">
            <strong>{{ row.name }}</strong>
            <span class="state">{{ row.state }}</span>
          </header>

          <p class="meta">
            {{ row.owner }} · licence {{ row.licence }} · {{ formatBytes(row.requirements.disk_bytes) }}
          </p>
          <p class="meta">
            {{ row.type }} · {{ row.platform.os.join('/') }} {{ row.platform.cpu.join('/') }} ·
            review {{ row.review_status }}
          </p>
          <p v-if="row.description" class="description">{{ row.description }}</p>

          <ul v-if="row.blocking.length" class="blocking">
            <li v-for="reason in row.blocking" :key="`${row.id}-${reason.kind}`">
              <small>{{ reason.kind }}</small> {{ reason.detail }}
            </li>
          </ul>

          <div class="actions">
            <button
              type="button"
              class="usx-btn"
              :disabled="row.installable !== true || busy === row.id"
              :aria-label="`Install ${row.name}`"
              @click="install(row.id)"
            >
              {{ busy === row.id ? 'Installing…' : 'Install' }}
            </button>
            <small v-if="row.requirements.host_tools.length" class="hosts">
              needs {{ row.requirements.host_tools.join(', ') }}
            </small>
          </div>

          <div v-if="row.execution" class="run-block">
            <p class="meta">
              runs in a container · {{ row.execution.network }} network ·
              {{ row.execution.mounts.length }} mount{{ row.execution.mounts.length === 1 ? '' : 's' }}
            </p>
            <label
              v-for="mount in row.execution.mounts.filter((m) => m.kind === 'input')"
              :key="`${row.id}-${mount.name}`"
              class="run-input"
            >
              <small>{{ mount.name }} input path</small>
              <input
                v-model="runInputs[row.id + ':' + mount.name]"
                type="text"
                :placeholder="mount.target"
                :aria-label="`${row.name} ${mount.name} input path`"
              />
            </label>
            <div class="actions">
              <button
                type="button"
                class="usx-btn"
                :disabled="!canRun(row)"
                :aria-label="`Run ${row.name}`"
                @click="startRun(row.id)"
              >
                {{ runBusy === row.id ? 'Starting…' : 'Run' }}
              </button>
              <button
                v-if="activeRun(row.id)"
                type="button"
                class="usx-btn"
                :aria-label="`Stop ${row.name} run`"
                @click="stopRun(row.id)"
              >
                Stop
              </button>
              <small v-if="row.state !== 'ready'" class="hosts">
                install and verify first
              </small>
            </div>
            <p v-if="runError[row.id]" class="install-error" role="alert">
              {{ runError[row.id] }}
            </p>
            <template v-if="runState[row.id]">
              <p class="meta">
                run {{ runState[row.id]?.state }}
                <template v-if="runState[row.id]?.error"> · {{ runState[row.id]?.error }}</template>
              </p>
              <ul v-if="runState[row.id]?.outputs?.length" class="steps">
                <li v-for="output in runState[row.id]?.outputs" :key="output.path">
                  <small>output</small> {{ output.path }} ({{ formatBytes(output.bytes) }})
                </li>
              </ul>
              <pre v-if="runLogs[row.id]?.length" class="run-logs">{{ runLogs[row.id].join('\n') }}</pre>
            </template>
          </div>

          <ol v-if="receipts[row.id]" class="steps">
            <li v-for="step in receipts[row.id]" :key="`${row.id}-${step.step}`">
              <small>{{ step.step }}</small> {{ step.detail }}
            </li>
          </ol>
          <p v-if="installError[row.id]" class="install-error" role="alert">
            {{ installError[row.id] }}
          </p>
        </li>
      </ul>
    </template>
  </section>
</template>


<script setup lang="ts">
/**
 * @component SnackbarAppsPanel
 * @description The reviewed application catalogue, from `/api/catalogue`.
 *
 * Every row shows what the host resolved: `provided-by-host` for a tool the operator
 * already owns (Ollama), `missing-runtime` when a required tool is absent,
 * `unavailable` when the platform or the disk says no, `ready` when the installed
 * bytes still verify. Install is enabled only for a row that reports
 * `installable === true`; the returned steps are shown, so an install is a receipt
 * rather than a spinner that disappears.
 *
 * `missionId` is an optional explicit prop (F10/A07): when a mounting surface
 * passes one, the install POST carries `{ mission_id }` so a failed attempt
 * is attributed in the unified Queue; otherwise the POST stays bodyless.
 * Successful installs remain app state, not Queue jobs.
 *
 * A02/C05 runs: a row that is `ready` and declares an `execution` block gets a
 * Run button. Entered input paths are sent verbatim; the server stages copies
 * under the run dir and refuses anything outside Vault/Shared/staging (409).
 * The panel polls the run, offers Stop while active, and shows the bounded
 * log tail plus the receipt's output list. The explicit `missionId` prop is
 * forwarded exactly like install — never guessed.
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { UCORE_BASE } from '../../../api/base'
import UIcon from '../../../skills/atoms/UIcon.vue'

interface BlockingReason {
  kind: string
  detail: string
}

interface ExecutionMount {
  name: string
  kind: string
  target: string
  access: string
}

interface ExecutionBlock {
  kind: string
  image: string
  network: string
  mounts: ExecutionMount[]
}

interface RunOutput {
  path: string
  bytes: number
}

interface RunState {
  id: string
  state: string
  error?: string | null
  outputs: RunOutput[]
}

interface AppRow {
  id: string
  name: string
  type: string
  owner: string
  licence: string
  description?: string
  review_status: string
  state: string
  installable: boolean
  blocking: BlockingReason[]
  platform: { os: string[]; cpu: string[] }
  requirements: { host_tools: string[]; runtime: string; disk_bytes: number }
  execution?: ExecutionBlock
}

interface Step {
  step: string
  state: string
  detail: string
}

const props = defineProps<{ missionId?: string }>()
// Explicit mission only (F10/A07): forwarded to the install POST when a
// mounting surface passes one (e.g. route ?mission=); omitted otherwise so
// bodyless installs stay valid. Never guessed from any active/shared context.
const explicitMissionId = computed(() => props.missionId?.trim() || "")

const apps = ref<AppRow[]>([])
const reviewStamp = ref('')
const loaded = ref(false)
const error = ref('')
const busy = ref('')
const receipts = ref<Record<string, Step[]>>({})
const installError = ref<Record<string, string>>({})

const summary = computed(() => {
  const count = apps.value.length
  const installable = apps.value.filter((row) => row.installable).length
  const provided = apps.value.filter((row) => row.state === 'provided-by-host').length
  const parts = [`${count} application${count === 1 ? '' : 's'}`]
  if (reviewStamp.value) parts.push(`reviewed ${reviewStamp.value}`)
  parts.push(`${installable} installable`, `${provided} provided by the host`)
  return parts.join(' · ')
})

function formatBytes(bytes: number) {
  if (!Number.isFinite(bytes) || bytes <= 0) return 'size not declared'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let value = bytes / 1024
  let index = 0
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024
    index += 1
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[index]}`
}

const RUN_TERMINAL = new Set(['completed', 'failed', 'cancelled', 'timed_out'])
const runInputs = ref<Record<string, string>>({})
const runBusy = ref('')
const runError = ref<Record<string, string>>({})
const runState = ref<Record<string, RunState>>({})
const runLogs = ref<Record<string, string[]>>({})
const pollTimers = ref<Record<string, ReturnType<typeof setInterval>>>({})

function normalizeExecution(raw: unknown): ExecutionBlock | undefined {
  if (!raw || typeof raw !== 'object') return undefined
  const block = raw as Partial<ExecutionBlock>
  const mounts = Array.isArray(block.mounts)
    ? block.mounts.map((mount) => ({
        name: String(mount?.name ?? ''),
        kind: String(mount?.kind ?? ''),
        target: String(mount?.target ?? ''),
        access: String(mount?.access ?? ''),
      })).filter((mount) => mount.name)
    : []
  return {
    kind: String(block.kind ?? 'container'),
    image: String(block.image ?? ''),
    network: String(block.network ?? 'none'),
    mounts,
  }
}

function canRun(row: AppRow): boolean {
  return row.state === 'ready' && !!row.execution && runBusy.value !== row.id && !activeRun(row.id)
}

function activeRun(id: string): boolean {
  const run = runState.value[id]
  return !!run && !RUN_TERMINAL.has(run.state)
}

function normalize(row: Partial<AppRow>): AppRow {
  const requirements = row.requirements ?? ({} as AppRow['requirements'])
  const platform = row.platform ?? ({} as AppRow['platform'])
  return {
    id: String(row.id ?? ''),
    name: String(row.name ?? row.id ?? ''),
    type: String(row.type ?? 'application'),
    owner: String(row.owner ?? 'owner not recorded'),
    licence: String(row.licence ?? 'unknown'),
    description: row.description ? String(row.description) : undefined,
    review_status: String(row.review_status ?? 'unknown'),
    state: String(row.state ?? 'unavailable'),
    installable: row.installable === true,
    blocking: Array.isArray(row.blocking)
      ? row.blocking.map((reason) => ({
          kind: String(reason?.kind ?? 'unknown'),
          detail: String(reason?.detail ?? ''),
        }))
      : [],
    platform: {
      os: Array.isArray(platform.os) ? platform.os.map(String) : [],
      cpu: Array.isArray(platform.cpu) ? platform.cpu.map(String) : [],
    },
    requirements: {
      host_tools: Array.isArray(requirements.host_tools)
        ? requirements.host_tools.map(String)
        : [],
      runtime: String(requirements.runtime ?? 'undeclared'),
      disk_bytes: Number(requirements.disk_bytes ?? 0),
    },
    execution: normalizeExecution((row as AppRow).execution),
  }
}


async function load() {
  try {
    const response = await fetch(`${UCORE_BASE}/api/catalogue`, {
      cache: 'no-store',
      signal: AbortSignal.timeout(10000),
    })
    if (!response.ok) throw new Error('Catalogue unavailable.')
    const data = await response.json()
    if (!Array.isArray(data?.entries)) throw new Error('The catalogue was not reported.')
    apps.value = data.entries
      .filter((row: unknown) => !!row)
      .map((row: Partial<AppRow>) => normalize(row))
    reviewStamp.value = String(data?.reviewed ?? '')
  } catch {
    error.value = 'Could not reach uCore to read the application catalogue.'
  } finally {
    loaded.value = true
  }
}

async function install(id: string) {
  busy.value = id
  installError.value = { ...installError.value, [id]: '' }
  try {
    const response = await fetch(`${UCORE_BASE}/api/catalogue/${id}/install`, {
      method: 'POST',
      headers: explicitMissionId.value ? { 'Content-Type': 'application/json' } : undefined,
      body: explicitMissionId.value ? JSON.stringify({ mission_id: explicitMissionId.value }) : undefined,
      signal: AbortSignal.timeout(120000),
    })
    const data = await response.json()
    if (!response.ok || data?.success !== true) {
      installError.value = {
        ...installError.value,
        [id]: String(data?.error ?? 'The install was refused.'),
      }
      return
    }
    const steps: Step[] = Array.isArray(data.steps)
      ? data.steps.map((step: Partial<Step>) => ({
          step: String(step.step ?? ''),
          state: String(step.state ?? ''),
          detail: String(step.detail ?? ''),
        }))
      : []
    receipts.value = { ...receipts.value, [id]: steps }
    await load()
  } catch {
    installError.value = { ...installError.value, [id]: 'Could not reach uCore to install.' }
  } finally {
    busy.value = ''
  }
}

function normalizeRun(data: Record<string, unknown>): RunState {
  const outputs = Array.isArray(data.outputs)
    ? data.outputs.map((output) => ({
        path: String((output as RunOutput)?.path ?? ''),
        bytes: Number((output as RunOutput)?.bytes ?? 0),
      })).filter((output) => output.path)
    : []
  return {
    id: String(data.id ?? data.run_id ?? ''),
    state: String(data.state ?? ''),
    error: data.error ? String(data.error) : null,
    outputs,
  }
}

function stopPolling(id: string) {
  const timer = pollTimers.value[id]
  if (timer) {
    clearInterval(timer)
    delete pollTimers.value[id]
  }
}

async function pollRun(id: string, runId: string) {
  try {
    const [runResponse, logResponse] = await Promise.all([
      fetch(`${UCORE_BASE}/api/catalogue/${id}/runs/${runId}`, { cache: 'no-store' }),
      fetch(`${UCORE_BASE}/api/catalogue/${id}/runs/${runId}/logs?tail=200`, { cache: 'no-store' }),
    ])
    if (!runResponse.ok) throw new Error('run unavailable')
    const run = normalizeRun(await runResponse.json())
    runState.value = { ...runState.value, [id]: run }
    if (logResponse.ok) {
      const logs = await logResponse.json()
      const lines = Array.isArray(logs?.lines) ? logs.lines.map(String) : []
      runLogs.value = { ...runLogs.value, [id]: lines }
    }
    if (RUN_TERMINAL.has(run.state)) stopPolling(id)
  } catch {
    stopPolling(id)
  }
}

async function startRun(id: string) {
  const row = apps.value.find((candidate) => candidate.id === id)
  if (!row || !canRun(row)) return
  runBusy.value = id
  runError.value = { ...runError.value, [id]: '' }
  const inputs = (row.execution?.mounts ?? [])
    .filter((mount) => mount.kind === 'input')
    .map((mount) => ({
      mount: mount.name,
      path: (runInputs.value[`${id}:${mount.name}`] ?? '').trim(),
    }))
    .filter((input) => input.path)
  const payload: Record<string, unknown> = { inputs }
  if (explicitMissionId.value) payload.mission_id = explicitMissionId.value
  try {
    const response = await fetch(`${UCORE_BASE}/api/catalogue/${id}/runs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(30000),
    })
    const data = await response.json()
    if (!response.ok || !data?.run_id) {
      runError.value = {
        ...runError.value,
        [id]: String(data?.error ?? 'The run was refused.'),
      }
      return
    }
    const runId = String(data.run_id)
    runState.value = { ...runState.value, [id]: normalizeRun(data) }
    stopPolling(id)
    pollTimers.value[id] = setInterval(() => { void pollRun(id, runId) }, 2000)
    void pollRun(id, runId)
  } catch {
    runError.value = { ...runError.value, [id]: 'Could not reach uCore to start the run.' }
  } finally {
    runBusy.value = ''
  }
}

async function stopRun(id: string) {
  const run = runState.value[id]
  if (!run) return
  try {
    await fetch(`${UCORE_BASE}/api/catalogue/${id}/runs/${run.id}/cancel`, {
      method: 'POST',
      signal: AbortSignal.timeout(30000),
    })
    await pollRun(id, run.id)
  } catch {
    runError.value = { ...runError.value, [id]: 'Could not stop the run.' }
  }
}

onMounted(() => {
  void load()
})

onBeforeUnmount(() => {
  Object.keys(pollTimers.value).forEach(stopPolling)
})
</script>

<style scoped>
.apps { display: grid; gap: var(--usx-spacing-sm); min-width: 0; }
.apps header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--usx-spacing-sm); }
.apps h3 { display: inline-flex; align-items: center; gap: var(--usx-spacing-xs); margin: 0; font-size: var(--usx-font-size-sm); }
.apps p { margin: 0; }
.summary, .meta { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.catalogue { display: grid; gap: var(--usx-spacing-sm); list-style: none; margin: 0; padding: 0; }
.app { display: grid; gap: 4px; padding: var(--usx-spacing-sm) 0; border-bottom: 1px solid var(--usx-color-border); min-width: 0; }
.app-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--usx-spacing-sm); }
.app-head strong { font-size: var(--usx-font-size-sm); overflow-wrap: anywhere; }
.state { font-size: var(--usx-font-size-xs); }
.app--ready .state, .app--provided-by-host .state { color: var(--usx-color-success); }
.app--missing-runtime .state, .app--unavailable .state, .app--failed .state { color: var(--usx-color-warning); }
.app--unverified .state { color: var(--usx-color-danger); }
.description { font-size: var(--usx-font-size-xs); overflow-wrap: anywhere; }
.blocking, .steps { display: grid; gap: 2px; list-style: none; margin: 0; padding: 0; font-size: var(--usx-font-size-xs); }
.blocking small, .steps small { color: var(--usx-color-on-surface-muted); }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--usx-spacing-sm); }
.hosts { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.install-error { color: var(--usx-color-danger); font-size: var(--usx-font-size-xs); overflow-wrap: anywhere; }
.run-block { display: grid; gap: 4px; }
.run-input { display: grid; gap: 2px; font-size: var(--usx-font-size-xs); color: var(--usx-color-on-surface-muted); }
.run-input input { min-width: 0; }
.run-logs { margin: 0; padding: var(--usx-spacing-sm); background: var(--usx-color-surface-raised, transparent); border: 1px solid var(--usx-color-border); font-size: var(--usx-font-size-xs); overflow-x: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>

