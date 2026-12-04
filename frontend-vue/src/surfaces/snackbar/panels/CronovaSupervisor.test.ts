// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import CronovaSupervisor from './CronovaSupervisor.vue'

function respond(supervisor: Record<string, unknown>) {
  vi.stubGlobal('fetch', vi.fn(async () => ({
    ok: true,
    json: async () => ({ schema: 'ucore.ops/1', supervisor }),
  })))
}

afterEach(() => {
  vi.unstubAllGlobals()
})

it('says the supervisor is not configured when the backend reports nothing', async () => {
  respond({ status: 'not-configured', base_url: '' })

  const wrapper = mount(CronovaSupervisor)
  await flushPromises()

  expect(wrapper.text()).toContain('Cronova not configured')
  expect(wrapper.findAll('pre')).toHaveLength(0)
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('summarises a pinned, healthy supervisor', async () => {
  respond({
    status: 'up',
    version: '0.5.0',
    expected_version: '0.5.0',
    pin_ok: true,
    next_wakeup: 'in 1m',
    last_state: 'success',
    last_run: '2026-12-04T09:41:03Z',
    dags: 1,
    activity: 24,
    failing: 0,
    reasons: [],
    notes: ['console authentication disabled; loopback binding is load-bearing'],
    failures: [],
    attempt: {},
  })

  const wrapper = mount(CronovaSupervisor)
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('Cronova')
  expect(text).toContain('up')
  expect(text).toContain('pinned 0.5.0')
  expect(text).toContain('in 1m')
  expect(text).toContain('success')
  expect(text).toContain('loopback binding is load-bearing')
  expect(wrapper.findAll('pre')).toHaveLength(0)
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('names the drift and shows the failing attempt tail', async () => {
  respond({
    status: 'degraded',
    version: '0.4.9',
    expected_version: '0.5.0',
    pin_ok: false,
    next_wakeup: 'due',
    last_state: 'failed',
    failing: 1,
    dags: 1,
    activity: 6,
    reasons: ['version 0.4.9 drifted from pinned 0.5.0', '1 failing run(s)'],
    notes: [],
    failures: [{ dag_id: 'ucore_maintenance_shadow', run_id: 'run-1', finished: '2026-12-04T09:00:00Z' }],
    attempt: { task_id: 'project', run_id: 'run-1', try_number: 3, max_retries: 2, state: 'failed', tail: 'curl failed: connection refused' },
  })

  const wrapper = mount(CronovaSupervisor)
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('degraded')
  expect(text).toContain('0.4.9 vs expected 0.5.0')
  expect(text).toContain('drifted from pinned 0.5.0')
  expect(text).toContain('run-1')
  expect(text).toContain('Attempt 3 of 3')
  expect(wrapper.find('pre').text()).toContain('connection refused')
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('renders one compact line on the dashboard', async () => {
  respond({
    status: 'up', version: '0.5.0', expected_version: '0.5.0', pin_ok: true,
    next_wakeup: 'in 1m', last_state: 'success', failing: 0, dags: 1, activity: 24,
    reasons: [], notes: [], failures: [], attempt: {},
  })

  const wrapper = mount(CronovaSupervisor, { props: { compact: true } })
  await flushPromises()

  expect(wrapper.text()).toContain('Cronova up · pinned 0.5.0 · next wakeup in 1m · last run success')
  expect(wrapper.findAll('pre')).toHaveLength(0)
  expect(wrapper.findAll('button')).toHaveLength(0)
})
