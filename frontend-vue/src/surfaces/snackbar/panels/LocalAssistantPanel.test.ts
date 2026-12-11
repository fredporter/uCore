// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import LocalAssistantPanel from './LocalAssistantPanel.vue'

const { route } = vi.hoisted(() => ({ route: { query: {} as Record<string, string> } }))
vi.mock('vue-router', () => ({
  useRoute: () => route,
  RouterLink: { template: '<a><slot /></a>' },
}))

const SETTINGS = {
  preferences: { chat_mode: 'ollama', verbose: false, model: 'local:small' },
  capabilities: { edit_preferences: true, local_models: true, manage_models: true },
}
const LIBRARY = {
  online: true,
  models: [{ name: 'local:small', size: 1000, local_chat: true, coding_focused: false }],
  library: [],
  host_memory_bytes: null,
}
const COMPLETED = {
  id: 'rt-1', job_id: 'rt-1', kind: 'roundtable', state: 'completed',
  progress: 100, model: 'local:small', purpose: 'project',
  content: 'Final draft\n\n## Sources\n\n- Garden Notes\n\n## Uncertainties and gaps\n\ngap',
  outputs: [
    { role: 'research', name: 'Researcher', content: 'evidence', tokens: { prompt_eval_count: 3, eval_count: 2 } },
    { role: 'create', name: 'Creator', content: 'draft', tokens: { prompt_eval_count: null, eval_count: null } },
    { role: 'review', name: 'Reviewer', content: 'Final draft', tokens: { prompt_eval_count: 5, eval_count: 4 } },
  ],
  sources: [{ label: 'Garden Notes', kind: 'document', url: 'https://example.com/n', uid: 'web:abc', source_revision: 'rev1', licence: 'CC-BY' }],
  citation_check: { cited: ['Garden Notes'], unknown: ['Invented'], uncited_sources: [] },
  grounding: null,
  error: null,
}

beforeEach(() => {
  route.query = {}
  setActivePinia(createPinia())
})

afterEach(() => vi.unstubAllGlobals())

function mountWith(fetchMock: ReturnType<typeof vi.fn>) {
  vi.stubGlobal('fetch', fetchMock)
  return mount(LocalAssistantPanel, {
    global: { plugins: [createPinia()], stubs: { RouterLink: { template: '<a><slot /></a>' } } },
  })
}

function baseFetch(roundtableHandler: (url: string, options?: any) => any) {
  return vi.fn(async (url: string, options?: any) => {
    const target = String(url)
    if (target.includes('/api/assistant/settings')) return { ok: true, status: 200, json: async () => SETTINGS }
    if (target.includes('/api/assistant/library')) return { ok: true, status: 200, json: async () => LIBRARY }
    if (target.includes('/api/assistant/models/pull')) return { ok: true, status: 200, json: async () => ({ jobs: [] }) }
    return roundtableHandler(target, options)
  })
}

it('creates a durable job, polls to completion, and renders draft + sources', async () => {
  let statusCalls = 0
  const fetchMock = baseFetch((url, options) => {
    if (url.endsWith('/api/assistant/roundtable') && options?.method === 'POST') {
      return { ok: true, status: 202, json: async () => ({ ...COMPLETED, state: 'queued', progress: 0, content: null, outputs: [] }) }
    }
    if (url.includes('/api/assistant/roundtable/rt-1/cancel')) return { ok: true, json: async () => ({ ...COMPLETED, state: 'cancelled' }) }
    if (url.includes('/api/assistant/roundtable/rt-1')) {
      statusCalls++
      return { ok: true, json: async () => COMPLETED }
    }
    if (url.includes('/api/assistant/roundtable')) return { ok: true, json: async () => ({ jobs: [] }) }
    return { ok: true, json: async () => ({}) }
  })
  const wrapper = mountWith(fetchMock)
  await flushPromises()
  await wrapper.get('input[placeholder*="What would you like"]').setValue('Plan a garden')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(fetchMock.mock.calls.some(([url, options]) => String(url).endsWith('/api/assistant/roundtable') && options?.method === 'POST')).toBe(true)
  expect(statusCalls).toBeGreaterThan(0)
  expect(wrapper.text()).toContain('Final draft')
  expect(wrapper.text()).toContain('Garden Notes')
  expect(wrapper.text()).toContain('Citation check (coverage only, not verification)')
  expect(wrapper.text()).toContain('unknown Invented')
  wrapper.unmount()
})

it('tags roundtable and model-pull POSTs with an explicit mission prop only', async () => {
  const MISSION = 'b03bbc72-3588-413c-a398-4d2da1efaa2c'
  const bodies: Array<{ url: string; body: any }> = []
  const fetchMock = baseFetch((url, options) => {
    if (url.endsWith('/api/assistant/roundtable') && options?.method === 'POST') {
      bodies.push({ url, body: JSON.parse(options.body) })
      return { ok: true, status: 202, json: async () => ({ ...COMPLETED, state: 'queued', progress: 0, content: null, outputs: [] }) }
    }
    if (url.includes('/api/assistant/roundtable/rt-1/cancel')) return { ok: true, json: async () => ({ ...COMPLETED, state: 'cancelled' }) }
    if (url.includes('/api/assistant/roundtable/rt-1')) return { ok: true, json: async () => COMPLETED }
    if (url.includes('/api/assistant/roundtable')) return { ok: true, json: async () => ({ jobs: [] }) }
    return { ok: true, json: async () => ({}) }
  })
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('confirm', vi.fn(() => true))
  const wrapper = mount(LocalAssistantPanel, {
    props: { missionId: MISSION },
    global: { plugins: [createPinia()], stubs: { RouterLink: { template: '<a><slot /></a>' } } },
  })
  await flushPromises()
  await wrapper.get('input[placeholder*="What would you like"]').setValue('Plan a garden')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(bodies).toHaveLength(1)
  expect(bodies[0].body.mission_id).toBe(MISSION)
  wrapper.unmount()

  // Model pull carries the same explicit mission when provided.
  bodies.length = 0
  const pullFetch = vi.fn(async (url: string, options?: any) => {
    const target = String(url)
    if (target.includes('/api/assistant/settings')) return { ok: true, status: 200, json: async () => SETTINGS }
    if (target.includes('/api/assistant/library')) return { ok: true, status: 200, json: async () => LIBRARY }
    if (target.includes('/api/assistant/models/pull') && options?.method === 'POST') {
      bodies.push({ url: target, body: JSON.parse(options.body) })
      return { ok: true, status: 202, json: async () => ({ id: 'dl-1', job_id: 'dl-1', model_ref: 'qwen2.5:3b', state: 'queued', progress_pct: 0 }) }
    }
    if (target.includes('/api/assistant/models/pull')) return { ok: true, status: 200, json: async () => ({ jobs: [] }) }
    return { ok: true, json: async () => ({}) }
  })
  vi.stubGlobal('fetch', pullFetch)
  const wrapper2 = mount(LocalAssistantPanel, {
    props: { missionId: MISSION },
    global: { plugins: [createPinia()], stubs: { RouterLink: { template: '<a><slot /></a>' } } },
  })
  await flushPromises()
  // The by-tag pull form is modelsOnly-gated; drive pull() directly.
  await (wrapper2.vm as any).pull('qwen2.5:3b')
  await flushPromises()
  expect(bodies.some(b => b.body.mission_id === MISSION)).toBe(true)
  wrapper2.unmount()
})

it('omits mission_id from roundtable POSTs when no mission is provided', async () => {
  const bodies: any[] = []
  const fetchMock = baseFetch((url, options) => {
    if (url.endsWith('/api/assistant/roundtable') && options?.method === 'POST') {
      bodies.push(JSON.parse(options.body))
      return { ok: true, status: 202, json: async () => ({ ...COMPLETED, state: 'queued', progress: 0, content: null, outputs: [] }) }
    }
    if (url.includes('/api/assistant/roundtable/rt-1')) return { ok: true, json: async () => COMPLETED }
    if (url.includes('/api/assistant/roundtable')) return { ok: true, json: async () => ({ jobs: [] }) }
    return { ok: true, json: async () => ({}) }
  })
  const wrapper = mountWith(fetchMock)
  await flushPromises()
  await wrapper.get('input[placeholder*="What would you like"]').setValue('Plan a garden')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(bodies).toHaveLength(1)
  expect(bodies[0]).not.toHaveProperty('mission_id')
  wrapper.unmount()
})

it('Stop calls the cancel endpoint', async () => {
  const active = { ...COMPLETED, state: 'creating', progress: 66, content: null, outputs: COMPLETED.outputs.slice(0, 2) }
  let cancelCalls = 0
  const fetchMock = baseFetch((url) => {
    if (url.includes('/api/assistant/roundtable/rt-1/cancel')) {
      cancelCalls++
      return { ok: true, json: async () => ({ ...active, state: 'cancelled', error: 'Cancelled' }) }
    }
    if (url.includes('/api/assistant/roundtable/rt-1')) return { ok: true, json: async () => active }
    if (url.includes('/api/assistant/roundtable')) return { ok: true, json: async () => ({ jobs: [active] }) }
    return { ok: true, json: async () => ({}) }
  })
  const wrapper = mountWith(fetchMock)
  await flushPromises()
  const stop = wrapper.findAll('button').find(button => button.text().includes('Stop'))
  expect(stop).toBeTruthy()
  await stop!.trigger('click')
  await flushPromises()
  expect(cancelCalls).toBe(1)
  wrapper.unmount()
})

it('resumes an active job on load and shows partials on failure', async () => {
  const failed = {
    ...COMPLETED, state: 'failed', progress: 66, content: null,
    error: 'Creator exploded',
    outputs: COMPLETED.outputs.slice(0, 2),
  }
  const fetchMock = baseFetch((url) => {
    if (url.includes('/api/assistant/roundtable/rt-1')) return { ok: true, json: async () => failed }
    if (url.includes('/api/assistant/roundtable')) return { ok: true, json: async () => ({ jobs: [{ ...failed, state: 'creating', error: null }] }) }
    return { ok: true, json: async () => ({}) }
  })
  const wrapper = mountWith(fetchMock)
  await flushPromises()
  expect(wrapper.text()).toContain('Creator exploded')
  expect(wrapper.text()).toContain('evidence')
  expect(wrapper.text()).toContain('Retry from saved passes')
  wrapper.unmount()
})
