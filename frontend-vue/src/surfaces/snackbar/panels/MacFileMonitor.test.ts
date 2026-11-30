// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import MacFileMonitor from './MacFileMonitor.vue'
import { useIdentityStore } from '../../../stores/identity'

vi.mock('../../../stores/identity', async () => {
  const { reactive } = await import('vue')
  const store = reactive({ activeProfileId: 'profile-1' })
  return { useIdentityStore: () => store }
})

const observed = {
  configured: true,
  folders: {
    Documents: {
      state: 'observed',
      available_bytes: 536870912,
      evicted: 2,
      review_candidates: [{ path: 'reports/annual.pdf', allocated_bytes: 8388608 }],
    },
  },
  events: [
    { kind: 'moved', folder: 'Documents', path: 'b.txt', previous_path: 'a.txt', observed_at: '2026-11-30T09:00:00Z' },
    { kind: 'evicted', folder: 'Documents', path: 'c.txt', observed_at: '2026-11-30T09:01:00Z' },
  ],
}

function respond(body: unknown, ok = true) {
  return { ok, json: async () => body }
}

function setProfile(id: string) {
  (useIdentityStore() as unknown as { activeProfileId: string }).activeProfileId = id
}

beforeEach(() => {
  setProfile('profile-1')
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

it('shows observed folders, allocation candidates and readable events', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(observed)))
  const wrapper = mount(MacFileMonitor)
  await flushPromises()

  const text = wrapper.text()
  expect(text).toContain('Documents')
  expect(text).toContain('Watched')
  expect(text).toContain('2 in iCloud')
  expect(text).toContain('reports/annual.pdf')
  expect(text).toContain('8 MiB')
  expect(text).toContain('a.txt → b.txt')
  expect(text).toContain('evicted to iCloud')
  expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  wrapper.unmount()
})

it('explains how to switch monitoring on when it is unconfigured', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond({ configured: false })))
  const wrapper = mount(MacFileMonitor)
  await flushPromises()

  expect(wrapper.text()).toContain('Monitoring is off')
  expect(wrapper.text()).toContain('UCORE_MAC_MONITOR_PROFILE')
  wrapper.unmount()
})

it('stays hidden when the addon has no route for this host', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond({}, false)))
  const wrapper = mount(MacFileMonitor)
  await flushPromises()

  expect(wrapper.find('section').exists()).toBe(false)
  wrapper.unmount()
})

it('keeps the last observation and says so when a refresh fails', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce(respond(observed))
    .mockRejectedValueOnce(new Error('timeout')))
  const wrapper = mount(MacFileMonitor)
  await flushPromises()

  await wrapper.get('button').trigger('click')
  await flushPromises()

  expect(wrapper.text()).toContain('Monitor status unavailable')
  expect(wrapper.text()).toContain('reports/annual.pdf')
  wrapper.unmount()
})

it('reloads observations when the active profile changes', async () => {
  const fetchMock = vi.fn().mockResolvedValue(respond(observed))
  vi.stubGlobal('fetch', fetchMock)
  const wrapper = mount(MacFileMonitor)
  await flushPromises()
  expect(fetchMock).toHaveBeenCalledTimes(1)

  setProfile('profile-2')
  await flushPromises()
  expect(fetchMock).toHaveBeenCalledTimes(2)
  wrapper.unmount()
})
