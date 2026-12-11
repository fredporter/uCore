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
 */
import { computed, onMounted, ref } from 'vue'
import { UCORE_BASE } from '../../../api/base'
import UIcon from '../../../skills/atoms/UIcon.vue'

interface BlockingReason {
  kind: string
  detail: string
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

onMounted(() => {
  void load()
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
</style>

