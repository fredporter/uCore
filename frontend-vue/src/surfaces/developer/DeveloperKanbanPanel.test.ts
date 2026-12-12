// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import DeveloperKanbanPanel from './DeveloperKanbanPanel.vue'

afterEach(() => vi.unstubAllGlobals())

const stopped = {
  running: false,
  url: 'http://127.0.0.1:3484/ucore',
  engineering_url: 'http://127.0.0.1:3486/?board=ucore',
  engineering_running: true,
  export: '/Users/example/Code/kanban.json',
  export_modified: '2026-12-12T00:00:00Z',
  export_age_seconds: 125,
  boards: { ucore: 'http://127.0.0.1:3484/ucore', ucode: 'http://127.0.0.1:3484/ucode' },
}

function stubFetch(handler: (url: string, options?: RequestInit) => unknown) {
  const fetchMock = vi.fn(async (url: unknown, options?: RequestInit) => handler(String(url), options))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('DeveloperKanbanPanel', () => {
  it('shows stopped availability with Start and both board routes', async () => {
    stubFetch(() => ({ ok: true, json: async () => stopped }))
    const wrapper = mount(DeveloperKanbanPanel)
    await flushPromises()
    expect(wrapper.text()).toContain('Stopped')
    expect(wrapper.text()).toContain('http://127.0.0.1:3484/ucore')
    expect(wrapper.text()).toContain('2m ago')
    expect(wrapper.text()).toContain('Open uCore board')
    expect(wrapper.text()).toContain('Open uCode board')
    wrapper.unmount()
  })

  it('Start posts to ensure and surfaces the ready message', async () => {
    const calls: string[] = []
    stubFetch((url) => {
      calls.push(url)
      if (url.endsWith('/ensure')) {
        return { ok: true, json: async () => ({ ...stopped, running: true, success: true, started: true, message: 'Kanban is ready.' }) }
      }
      return { ok: true, json: async () => stopped }
    })
    const wrapper = mount(DeveloperKanbanPanel)
    await flushPromises()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(calls.some((u) => u.endsWith('/api/engineering/kanban/ensure'))).toBe(true)
    expect(wrapper.text()).toContain('Kanban is ready.')
    wrapper.unmount()
  })

  it('Top action opens the selected board route', async () => {
    const calls: string[] = []
    stubFetch((url) => {
      calls.push(url)
      if (url.includes('/open/')) {
        return { ok: true, json: async () => ({ ...stopped, running: true, success: true, message: 'Kanban opened in Safari.' }) }
      }
      return { ok: true, json: async () => stopped }
    })
    const wrapper = mount(DeveloperKanbanPanel)
    await flushPromises()
    const buttons = wrapper.findAll('button')
    await buttons[2].trigger('click') // Open uCode board
    await flushPromises()
    expect(calls.some((u) => u.endsWith('/api/engineering/kanban/open/ucode'))).toBe(true)
    wrapper.unmount()
  })

  it('shows an actionable error when the board is unavailable', async () => {
    stubFetch(() => ({ ok: false, json: async () => ({ message: 'Kanban could not be started. Port 3484 is held.' }) }))
    const wrapper = mount(DeveloperKanbanPanel)
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Port 3484 is held')
    wrapper.unmount()
  })
})
