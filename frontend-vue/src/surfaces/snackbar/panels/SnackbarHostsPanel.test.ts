// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import SnackbarHostsPanel from './SnackbarHostsPanel.vue'

/**
 * Five states from fixtures: empty, healthy, lagging, ineligible and offline.
 *
 * Every case also asserts there is no trigger path — no button anywhere in the
 * panel. That is the card's rule, and it is cheaper to check it here than to
 * notice it in review.
 */
function respond(hosts: unknown[], transport = 'tailnet') {
  vi.stubGlobal('fetch', vi.fn(async () => ({
    ok: true,
    json: async () => ({ schema: 'ucore.hosts/1', at: '2026-12-04T09:00:00Z', transport, requires_auth: transport !== 'loopback', hosts }),
  })))
}

function row(overrides: Record<string, unknown> = {}) {
  return {
    host: 'cmmint-drone',
    installation: 'macbook.local-arm64-af6f24a3',
    role: 'drone',
    state: 'online',
    as_of: '2026-12-04T09:00:00+00:00',
    stale: false,
    age_seconds: 30,
    maintenance: {
      verdicts: { agrees: 9, 'owner-lagging': 0, blocked: 0, 'ineligible-here': 1 },
      owner: 'inproc',
      paused: false,
      claims: {},
    },
    supervisor: { status: 'up', pin_ok: true, version: '0.5.0', reasons: [] },
    receipts: {
      last_receipt_at: '2026-12-04T08:59:00+00:00',
      days: 7,
      clean: true,
      disagreements_total: 0,
    },
    ...overrides,
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

it('says there are no hosts when the fleet is empty', async () => {
  respond([])

  const wrapper = mount(SnackbarHostsPanel)
  await flushPromises()

  expect(wrapper.text()).toContain('No hosts configured')
  expect(wrapper.findAll('select')).toHaveLength(0)
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('shows a healthy host: all agreeing, probe up, pinned', async () => {
  respond([row({ supervisor: { status: 'up', pin_ok: true, version: '0.5.0', reasons: [] } })])

  const wrapper = mount(SnackbarHostsPanel)
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('cmmint-drone')
  expect(text).toContain('agrees')
  expect(text).toContain('9')
  expect(text).toContain('Cronova up')
  expect(text).toContain('pinned 0.5.0')
  expect(text).toContain('7 day(s)')
  expect(text).toContain('clean')
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('shows a lagging host with its owner-lagging count and a degraded probe', async () => {
  respond([
    row({
      maintenance: {
        verdicts: { agrees: 6, 'owner-lagging': 3, blocked: 0, 'ineligible-here': 0 },
        owner: 'inproc',
        paused: false,
        claims: {},
      },
      supervisor: {
        status: 'degraded',
        pin_ok: false,
        version: '0.4.9',
        reasons: ['version 0.4.9 drifted from pinned 0.5.0'],
      },
    }),
  ])

  const wrapper = mount(SnackbarHostsPanel)
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('owner-lagging')
  expect(text).toContain('3')
  expect(text).toContain('Cronova degraded')
  expect(text).toContain('0.4.9 unpinned')
  expect(text).toContain('drifted from pinned 0.5.0')
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('names the owning host for a job that is ineligible here', async () => {
  respond([
    row({
      host: 'this-mac',
      role: 'laptop',
      maintenance: {
        verdicts: { agrees: 8, 'owner-lagging': 0, blocked: 0, 'ineligible-here': 1 },
        owner: 'inproc',
        paused: false,
        claims: { backup: 'cmmint-drone#drone' },
      },
    }),
  ])

  const wrapper = mount(SnackbarHostsPanel)
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('ineligible-here')
  expect(text).toContain('backup owned by cmmint-drone')
  expect(text).toContain('owned by cmmint-drone#drone')
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('shows an offline host as stale with the age of its last good row', async () => {
  respond([
    row({
      state: 'offline',
      stale: true,
      as_of: '2026-12-04T08:30:00+00:00',
      age_seconds: 1800,
    }),
  ])

  const wrapper = mount(SnackbarHostsPanel)
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('Stale')
  expect(text).toContain('showing the last good row')
  expect(text).toContain('30 min ago')
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('offers only the host selector as an interactive element', async () => {
  respond([row(), row({ host: 'this-mac', role: 'laptop' })])

  const wrapper = mount(SnackbarHostsPanel)
  await flushPromises()

  expect(wrapper.findAll('select')).toHaveLength(1)
  expect(wrapper.findAll('button')).toHaveLength(0)
  expect(wrapper.findAll('a')).toHaveLength(0)
})
