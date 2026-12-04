<template>
  <section class="hosts" aria-label="Hosts">
    <header>
      <div>
        <h3><UIcon name="devices" aria-hidden="true" /> Hosts</h3>
        <p v-if="loaded && hosts.length" class="summary">{{ summary }}</p>
      </div>
    </header>

    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!loaded" role="status">Reading hosts…</p>
    <p v-else-if="!hosts.length" class="empty" role="status">No hosts configured.</p>

    <template v-else>
      <label class="picker">
        <small>Host</small>
        <select v-model="selected" aria-label="Choose a host">
          <option v-for="row in hosts" :key="row.host" :value="row.host">
            {{ row.host }} · {{ row.state }}
          </option>
        </select>
      </label>

      <article v-if="current" class="host" :class="`host--${current.state}`">
        <header class="host-head">
          <strong>{{ current.host }}</strong>
          <small>{{ current.role || 'role unknown' }} · {{ current.installation || 'installation unknown' }}</small>
        </header>

        <p class="as-of">{{ asOf }}</p>

        <ul class="facts">
          <li><small>agrees</small><span>{{ current.maintenance.verdicts.agrees }}</span></li>
          <li><small>owner-lagging</small><span>{{ current.maintenance.verdicts['owner-lagging'] }}</span></li>
          <li><small>blocked</small><span>{{ current.maintenance.verdicts.blocked }}</span></li>
          <li><small>ineligible-here</small><span>{{ current.maintenance.verdicts['ineligible-here'] }}</span></li>
        </ul>

        <ul v-if="claims.length" class="claims">
          <li v-for="claim in claims" :key="claim.job">
            <small>{{ claim.job.replaceAll('_', ' ') }} owned by {{ claim.owner }}</small>
          </li>
        </ul>

        <p class="probe" :class="`probe--${current.supervisor.status}`">{{ probeText }}</p>
        <p class="receipts">{{ receiptsText }}</p>
        <p v-if="current.maintenance.paused" class="paused"><small>Scheduler stopped on this host.</small></p>
      </article>
    </template>
  </section>
</template>


<script setup lang="ts">
/**
 * @component SnackbarHostsPanel
 * @description Read-only fleet view: one row per host, from `/api/system/hosts`.
 *
 * Snackbar is the operator client for two runtimes, but it is not a control plane.
 * The only interactive element here is the host selector, and it changes which row
 * is shown — nothing else. There is deliberately no trigger, no restart and no write
 * request: stale data shows its age rather than blocking, and an offline host stays
 * visible with the age of its last good row.
 *
 * The endpoint itself performs no network I/O while the transport is `loopback`, so
 * on a normal Mac this panel is the local host and nothing else.
 */
import { computed, onMounted, ref } from 'vue'
import { UCORE_BASE } from '../../../api/base'
import UIcon from '../../../skills/atoms/UIcon.vue'

interface Verdicts {
  agrees: number
  'owner-lagging': number
  blocked: number
  'ineligible-here': number
}

interface HostRow {
  host: string
  installation: string
  role: string
  state: string
  as_of: string
  stale: boolean
  age_seconds: number | null
  maintenance: { verdicts: Verdicts; owner: string; paused: boolean; claims?: Record<string, string> }
  supervisor: { status: string; pin_ok: boolean; version: string; reasons: string[] }
  receipts: { last_receipt_at: string; days: number; clean: boolean; disagreements_total: number }
}

const rows = ref<HostRow[]>([])
const transport = ref('loopback')
const selected = ref('')
const loaded = ref(false)
const error = ref('')

const hosts = computed(() => rows.value.filter((row) => !!row.host))
const current = computed(
  () => hosts.value.find((row) => row.host === selected.value) ?? hosts.value[0] ?? null,
)

const claims = computed(() =>
  Object.entries(current.value?.maintenance.claims ?? {}).map(([job, owner]) => ({ job, owner })),
)

const summary = computed(() => {
  const count = hosts.value.length
  const down = hosts.value.filter((row) => row.state === 'offline').length
  const hostWord = count === 1 ? 'host' : 'hosts'
  const parts = [`${count} ${hostWord}`, `transport ${transport.value}`]
  if (down) parts.push(`${down} offline`)
  return parts.join(' · ')
})

const asOf = computed(() => {
  const row = current.value
  if (!row) return ''
  if (!row.as_of) {
    return row.state === 'offline'
      ? 'No cached row yet; this host has never answered.'
      : 'Not reported'
  }
  const age = formatAge(row.age_seconds)
  if (row.stale) return `Stale — as of ${formatTime(row.as_of)} (${age}); showing the last good row.`
  return `As of ${formatTime(row.as_of)} (${age})`
})

const probeText = computed(() => {
  const probe = current.value?.supervisor
  if (!probe) return ''
  if (probe.status === 'not-configured') return 'Cronova not configured on this host.'
  const version = probe.version || 'version unknown'
  const pin = probe.pin_ok ? `pinned ${version}` : `${version} unpinned`
  const reasons = probe.reasons.length ? ` · ${probe.reasons.join(' · ')}` : ''
  return `Cronova ${probe.status} · ${pin}${reasons}`
})

const receiptsText = computed(() => {
  const receipts = current.value?.receipts
  if (!receipts) return ''
  const last = receipts.last_receipt_at ? formatTime(receipts.last_receipt_at) : 'none'
  const verdict = receipts.clean ? 'clean' : `${receipts.disagreements_total} disagreement(s)`
  return `Receipts: ${receipts.days} day(s), last ${last} · ${verdict}`
})

function formatTime(value: string) {
  const stamp = new Date(value)
  return Number.isNaN(stamp.getTime()) ? value : stamp.toLocaleString()
}

function formatAge(seconds: number | null) {
  if (seconds === null || seconds === undefined) return 'age unknown'
  if (seconds < 90) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 90) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 36) return `${hours} h ago`
  return `${Math.round(hours / 24)} d ago`
}

function normalize(row: Partial<HostRow>): HostRow {
  const maintenance = row.maintenance ?? ({} as HostRow['maintenance'])
  const supervisor = row.supervisor ?? ({} as HostRow['supervisor'])
  const receipts = row.receipts ?? ({} as HostRow['receipts'])
  return {
    host: String(row.host ?? ''),
    installation: String(row.installation ?? ''),
    role: String(row.role ?? ''),
    state: String(row.state ?? 'unknown'),
    as_of: String(row.as_of ?? ''),
    stale: Boolean(row.stale),
    age_seconds: row.age_seconds ?? null,
    maintenance: {
      verdicts: {
        agrees: Number(maintenance.verdicts?.agrees ?? 0),
        'owner-lagging': Number(maintenance.verdicts?.['owner-lagging'] ?? 0),
        blocked: Number(maintenance.verdicts?.blocked ?? 0),
        'ineligible-here': Number(maintenance.verdicts?.['ineligible-here'] ?? 0),
      },
      owner: String(maintenance.owner ?? ''),
      paused: Boolean(maintenance.paused),
      claims: maintenance.claims ?? {},
    },
    supervisor: {
      status: String(supervisor.status ?? 'unknown'),
      pin_ok: Boolean(supervisor.pin_ok),
      version: String(supervisor.version ?? ''),
      reasons: (supervisor.reasons ?? []).map(String),
    },
    receipts: {
      last_receipt_at: String(receipts.last_receipt_at ?? ''),
      days: Number(receipts.days ?? 0),
      clean: Boolean(receipts.clean),
      disagreements_total: Number(receipts.disagreements_total ?? 0),
    },
  }
}

async function load() {
  try {
    const response = await fetch(`${UCORE_BASE}/api/system/hosts`, {
      cache: 'no-store',
      signal: AbortSignal.timeout(10000),
    })
    if (!response.ok) throw new Error('Hosts unavailable.')
    const data = await response.json()
    if (!Array.isArray(data?.hosts)) throw new Error('The host list was not reported.')
    rows.value = data.hosts
      .filter((row: unknown) => !!row)
      .map((row: Partial<HostRow>) => normalize(row))
    transport.value = String(data?.transport ?? 'loopback')
    if (!selected.value || !rows.value.some((row) => row.host === selected.value)) {
      selected.value = rows.value[0]?.host ?? ''
    }
  } catch {
    error.value = 'Could not reach uCore to read the host fleet.'
  } finally {
    loaded.value = true
  }
}

onMounted(() => {
  void load()
})
</script>

<style scoped>
.hosts { display: grid; gap: var(--usx-spacing-sm); min-width: 0; }
.hosts header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--usx-spacing-sm); }
.hosts h3 { display: inline-flex; align-items: center; gap: var(--usx-spacing-xs); margin: 0; font-size: var(--usx-font-size-sm); }
.hosts p { margin: 0; }
.summary, .as-of, .paused small { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.picker { display: grid; gap: 2px; max-width: 22rem; }
.picker small { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.picker select { width: 100%; }
.host { display: grid; gap: var(--usx-spacing-sm); padding: var(--usx-spacing-sm) 0; border-bottom: 1px solid var(--usx-color-border); min-width: 0; }
.host-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--usx-spacing-sm); }
.host-head strong { font-size: var(--usx-font-size-sm); overflow-wrap: anywhere; }
.host-head small { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.host--offline .host-head strong { color: var(--usx-color-warning); }
.facts { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-md); list-style: none; margin: 0; padding: 0; }
.facts li { display: grid; gap: 2px; min-width: 0; }
.facts small { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.facts span { font-size: var(--usx-font-size-sm); }
.claims { display: grid; gap: 2px; list-style: none; margin: 0; padding: 0; }
.claims small { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); overflow-wrap: anywhere; }
.probe, .receipts { font-size: var(--usx-font-size-xs); overflow-wrap: anywhere; }
.probe--up { color: var(--usx-color-success); }
.probe--degraded { color: var(--usx-color-warning); }
.probe--down { color: var(--usx-color-danger); }
.probe--not-configured { color: var(--usx-color-on-surface-muted); }
</style>
