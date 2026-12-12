// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import SnackbarKanbanPanel from './SnackbarKanbanPanel.vue'
import { useSettingsStore } from '../../../stores/settings'

const stopped = {
  running: false,
  url: 'http://127.0.0.1:3484/ucore',
  engineering_running: false,
  export_age_seconds: 30,
}

beforeEach(() => {
  localStorage.clear()
  setActivePinia(createPinia())
})

afterEach(() => vi.unstubAllGlobals())

function stubFetch(handler: (url: string, options?: RequestInit) => unknown) {
  const fetchMock = vi.fn(async (url: unknown, options?: RequestInit) => handler(String(url), options))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function mountOpen() {
  const wrapper = mount(SnackbarKanbanPanel)
  wrapper.get('details').element.open = true
  await wrapper.get('details').trigger('toggle')
  await flushPromises()
  return wrapper
}

describe('SnackbarKanbanPanel', () => {
  it('is hidden while Advanced is off and grants nothing', async () => {
    stubFetch(() => ({ ok: true, json: async () => stopped }))
    const wrapper = mount(SnackbarKanbanPanel)
    expect(wrapper.find('details').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Cline Kanban')
    wrapper.unmount()
  })

  it('shows Start, Top and Auto-Start under Advanced with the stop guidance', async () => {
    stubFetch(() => ({ ok: true, json: async () => stopped }))
    useSettingsStore().setAdvancedView(true)
    const wrapper = await mountOpen()
    expect(wrapper.text()).toContain('Cline Kanban')
    expect(wrapper.text()).toContain('Start')
    expect(wrapper.text()).toContain('Top')
    expect(wrapper.text()).toContain('Auto-Start')
    expect(wrapper.text()).toContain('To stop a board uCore started')
    wrapper.unmount()
  })

  it('Auto-Start persists through the settings preference and survives reload', async () => {
    const saved: Array<Record<string, unknown>> = []
    stubFetch((url, options) => {
      if (url.includes('/api/user/preferences') && options?.method === 'POST') {
        saved.push(JSON.parse(String(options.body)).preferences)
        return { ok: true, json: async () => ({ status: 'ok' }) }
      }
      return { ok: true, json: async () => stopped }
    })
    const store = useSettingsStore()
    store.setAdvancedView(true)
    const wrapper = await mountOpen()
    await wrapper.get('input[type="checkbox"]').setValue(true)
    await flushPromises()
    expect(store.kanbanAutoStart).toBe(true)
    expect(saved.some((p) => p.kanbanAutoStart === true)).toBe(true)

    // Preference reload: a fresh store applying the saved payload restores it.
    setActivePinia(createPinia())
    stubFetch(() => ({ ok: true, json: async () => ({ preferences: { kanbanAutoStart: true, advancedView: true } }) }))
    const reopened = useSettingsStore()
    await reopened.initialize()
    expect(reopened.kanbanAutoStart).toBe(true)
    wrapper.unmount()
  })

  it('Start and Top call the bounded ensure/open routes', async () => {
    const calls: string[] = []
    stubFetch((url) => {
      calls.push(url)
      if (url.endsWith('/ensure')) return { ok: true, json: async () => ({ ...stopped, running: true, success: true, message: 'Kanban is ready.' }) }
      if (url.includes('/open/')) return { ok: true, json: async () => ({ ...stopped, running: true, success: true, message: 'Kanban opened in Safari.' }) }
      return { ok: true, json: async () => stopped }
    })
    useSettingsStore().setAdvancedView(true)
    const wrapper = await mountOpen()
    const buttons = wrapper.findAll('button')
    await buttons[0].trigger('click')
    await flushPromises()
    await buttons[1].trigger('click')
    await flushPromises()
    expect(calls.some((u) => u.endsWith('/api/engineering/kanban/ensure'))).toBe(true)
    expect(calls.some((u) => u.endsWith('/api/engineering/kanban/open/ucore'))).toBe(true)
    wrapper.unmount()
  })

  it('turning Advanced off hides the section without changing Auto-Start', async () => {
    stubFetch(() => ({ ok: true, json: async () => stopped }))
    const store = useSettingsStore()
    store.setAdvancedView(true)
    store.setKanbanAutoStart(true)
    const wrapper = await mountOpen()
    expect(wrapper.find('details').exists()).toBe(true)
    store.setAdvancedView(false)
    await flushPromises()
    expect(wrapper.find('details').exists()).toBe(false)
    expect(store.kanbanAutoStart).toBe(true)
    wrapper.unmount()
  })
})
