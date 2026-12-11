// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import SnackbarAppsPanel from './SnackbarAppsPanel.vue'

/**
 * The panel may only offer what the resolver says is installable.
 *
 * Four states from fixtures — available, provided-by-host, missing-runtime and
 * unavailable — plus an install receipt. The important assertion is the disabled
 * button: an operator can install only a row that reports `installable: true`.
 */
function row(overrides: Record<string, unknown> = {}) {
  return {
    id: 'demo-app',
    name: 'Demo App',
    type: 'application',
    owner: 'uCore Engineering',
    licence: 'MIT',
    description: 'A demo application.',
    review_status: 'reviewed',
    state: 'available',
    installable: true,
    blocking: [],
    platform: { os: ['macos'], cpu: ['arm64'] },
    requirements: { host_tools: [], runtime: 'native-binary', disk_bytes: 1024 },
    ...overrides,
  }
}

function respond(entries: unknown[], install: unknown = { success: true, steps: [] }) {
  const fetchMock = vi.fn(async (url: string) => {
    if (String(url).includes('/install')) {
      return new Response(JSON.stringify(install), { status: 200 })
    }
    return new Response(
      JSON.stringify({
        schema: 'ucore-app-catalogue/1',
        reviewed: '2026-12-10',
        owner: 'uCore Engineering',
        entries,
        count: entries.length,
      }),
      { status: 200 },
    )
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

it('says the catalogue is empty when it is', async () => {
  respond([])

  const wrapper = mount(SnackbarAppsPanel)
  await flushPromises()

  expect(wrapper.text()).toContain('No applications are catalogued')
  expect(wrapper.findAll('button')).toHaveLength(0)
})

it('shows a tool the host already provides and does not offer to install it', async () => {
  respond([
    row({
      id: 'ollama',
      name: 'Ollama',
      state: 'provided-by-host',
      installable: false,
      requirements: { host_tools: ['ollama'], runtime: 'native-binary', disk_bytes: 0 },
    }),
  ])

  const wrapper = mount(SnackbarAppsPanel)
  await flushPromises()
  const text = wrapper.text()
  const button = wrapper.find('button')

  expect(text).toContain('provided-by-host')
  expect(text).toContain('licence MIT')
  expect(text).toContain('needs ollama')
  expect(button.attributes('disabled')).toBeDefined()
})

it('names the missing runtime and keeps Install disabled', async () => {
  respond([
    row({
      state: 'missing-runtime',
      installable: false,
      blocking: [{ kind: 'runtime', detail: "host tool 'ollama' is not installed" }],
      requirements: { host_tools: ['ollama'], runtime: 'native-binary', disk_bytes: 0 },
    }),
  ])

  const wrapper = mount(SnackbarAppsPanel)
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('missing-runtime')
  expect(text).toContain("host tool 'ollama' is not installed")
  expect(wrapper.find('button').attributes('disabled')).toBeDefined()
})

it('shows a platform refusal and keeps Install disabled', async () => {
  respond([
    row({
      state: 'unavailable',
      installable: false,
      blocking: [{ kind: 'platform', detail: 'declared for macos/arm64; this host is linux/x86_64' }],
    }),
  ])

  const wrapper = mount(SnackbarAppsPanel)
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('unavailable')
  expect(text).toContain('this host is linux/x86_64')
  expect(wrapper.find('button').attributes('disabled')).toBeDefined()
})

it('offers Install for a row the resolver marked installable', async () => {
  respond([row()])

  const wrapper = mount(SnackbarAppsPanel)
  await flushPromises()

  expect(wrapper.find('button').attributes('disabled')).toBeUndefined()
})

it('renders the returned steps after a successful install', async () => {
  respond([row()], {
    success: true,
    id: 'demo-app',
    version: '1.0.0',
    state: 'ready',
    steps: [
      { step: 'admit', state: 'completed', detail: 'reserved 1024 bytes' },
      { step: 'verify', state: 'completed', detail: 'sha256 abc' },
      { step: 'activate', state: 'completed', detail: 'demo-app 1.0.0 is ready' },
    ],
  })

  const wrapper = mount(SnackbarAppsPanel)
  await flushPromises()
  await wrapper.find('button').trigger('click')
  await flushPromises()
  const text = wrapper.text()

  expect(text).toContain('admit')
  expect(text).toContain('reserved 1024 bytes')
  expect(text).toContain('demo-app 1.0.0 is ready')
})

it('shows a refusal from the API instead of a success', async () => {
  respond([row({ id: 'ollama', state: 'available', installable: true })], {
    error: "ollama: provided by the host; installing a second copy beside 'ollama' is not offered",
  })

  const wrapper = mount(SnackbarAppsPanel)
  await flushPromises()
  await wrapper.find('button').trigger('click')
  await flushPromises()

  expect(wrapper.text()).toContain('provided by the host')
})

it('sends mission_id on install only when an explicit mission prop is given', async () => {
  const MISSION = 'b03bbc72-3588-413c-a398-4d2da1efaa2c'
  const bodies: Array<{ url: string; body?: string; headers?: any }> = []
  const fetchMock = vi.fn(async (url: string, options?: any) => {
    if (String(url).includes('/install')) {
      bodies.push({ url: String(url), body: options?.body, headers: options?.headers })
      return new Response(JSON.stringify({ success: true, steps: [] }), { status: 200 })
    }
    return new Response(JSON.stringify({
      schema: 'ucore-app-catalogue/1', reviewed: '2026-12-10', owner: 'uCore Engineering',
      entries: [row()], count: 1,
    }), { status: 200 })
  })
  vi.stubGlobal('fetch', fetchMock)

  const withMission = mount(SnackbarAppsPanel, { props: { missionId: MISSION } })
  await flushPromises()
  await withMission.find('button').trigger('click')
  await flushPromises()
  expect(bodies).toHaveLength(1)
  expect(JSON.parse(bodies[0].body!)).toEqual({ mission_id: MISSION })
  expect(bodies[0].headers).toMatchObject({ 'Content-Type': 'application/json' })
  withMission.unmount()

  bodies.length = 0
  const withoutMission = mount(SnackbarAppsPanel)
  await flushPromises()
  await withoutMission.find('button').trigger('click')
  await flushPromises()
  expect(bodies).toHaveLength(1)
  expect(bodies[0].body).toBeUndefined()
  withoutMission.unmount()
})

function executionRow(overrides: Record<string, unknown> = {}) {
  return row({
    state: 'ready',
    installable: false,
    execution: {
      kind: 'container',
      image: 'example.test/demo@sha256:' + 'a'.repeat(64),
      network: 'none',
      mounts: [
        { name: 'input', kind: 'input', target: '/data/in', access: 'ro' },
        { name: 'output', kind: 'output', target: '/data/out', access: 'rw' },
      ],
    },
    ...overrides,
  })
}

it('keeps Run disabled without an execution block or when not ready', async () => {
  respond([row({ state: 'ready', installable: false })])
  const noBlock = mount(SnackbarAppsPanel)
  await flushPromises()
  expect(noBlock.text()).not.toContain('Run')
  noBlock.unmount()

  respond([executionRow({ state: 'available' })])
  const notReady = mount(SnackbarAppsPanel)
  await flushPromises()
  const runButton = notReady.find('[aria-label="Run Demo App"]')
  expect(runButton.exists()).toBe(true)
  expect(runButton.attributes('disabled')).toBeDefined()
  expect(notReady.text()).toContain('install and verify first')
  notReady.unmount()
})

it('starts a run with entered inputs, forwards mission_id, polls and shows logs/outputs', async () => {
  const MISSION = 'b03bbc72-3588-413c-a398-4d2da1efaa2c'
  const calls: Array<{ url: string; body?: string }> = []
  const fetchMock = vi.fn(async (url: string, options?: any) => {
    const target = String(url)
    calls.push({ url: target, body: options?.body })
    if (target.includes('/runs') && options?.method === 'POST') {
      return new Response(JSON.stringify({ run_id: 'run-1', id: 'run-1', state: 'queued', outputs: [] }), { status: 202 })
    }
    if (target.includes('/logs')) {
      return new Response(JSON.stringify({ lines: ['hello from container'], total_lines: 1 }), { status: 200 })
    }
    if (target.includes('/runs/run-1')) {
      return new Response(JSON.stringify({ id: 'run-1', state: 'completed', outputs: [{ path: 'result.txt', bytes: 12 }] }), { status: 200 })
    }
    if (target.includes('/cancel')) {
      return new Response(JSON.stringify({ success: true }), { status: 200 })
    }
    return new Response(JSON.stringify({ schema: 'ucore-app-catalogue/1', reviewed: '2026-12-10', owner: 'uCore Engineering', entries: [executionRow()], count: 1 }), { status: 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  const wrapper = mount(SnackbarAppsPanel, { props: { missionId: MISSION } })
  await flushPromises()
  await wrapper.find('input').setValue('/vault/note.md')
  await wrapper.find('[aria-label="Run Demo App"]').trigger('click')
  await flushPromises()
  await flushPromises()
  const create = calls.find((call) => call.url.includes('/runs') && call.body)
  expect(create).toBeDefined()
  expect(JSON.parse(create!.body!)).toEqual({ inputs: [{ mount: 'input', path: '/vault/note.md' }], mission_id: MISSION })
  const text = wrapper.text()
  expect(text).toContain('completed')
  expect(text).toContain('result.txt')
  expect(text).toContain('hello from container')
  wrapper.unmount()
})

it('shows a verbatim run refusal from the API', async () => {
  const fetchMock = vi.fn(async (url: string, options?: any) => {
    const target = String(url)
    if (target.includes('/runs') && options?.method === 'POST') {
      return new Response(JSON.stringify({ error: 'demo-app: Docker daemon is not reachable' }), { status: 409 })
    }
    return new Response(JSON.stringify({ schema: 'ucore-app-catalogue/1', reviewed: '2026-12-10', owner: 'uCore Engineering', entries: [executionRow()], count: 1 }), { status: 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  const wrapper = mount(SnackbarAppsPanel)
  await flushPromises()
  await wrapper.find('input').setValue('/etc/passwd')
  await wrapper.find('[aria-label="Run Demo App"]').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('Docker daemon is not reachable')
  wrapper.unmount()
})
