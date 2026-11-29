// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import ClipboardPanel from './ClipboardPanel.vue'

afterEach(() => vi.unstubAllGlobals())

it('browses copies by keyboard without changing the pasteboard until Enter', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ items: [
      { id: 'new', content: 'Latest copy', pinned: false },
      { id: 'old', content: 'Earlier copy', pinned: true },
    ] }) })
    .mockResolvedValueOnce({ ok: true })
  vi.stubGlobal('fetch', fetchMock)
  const wrapper = mount(ClipboardPanel)
  await flushPromises()
  const card = wrapper.get('.clipboard-card')
  expect(card.text()).toContain('Latest copy')
  await card.trigger('keydown', { key: 'ArrowRight' })
  expect(card.text()).toContain('Earlier copy')
  expect(fetchMock).toHaveBeenCalledTimes(1)
  await card.trigger('keydown', { key: 'Enter' })
  await flushPromises()
  expect(fetchMock).toHaveBeenLastCalledWith(
    expect.stringMatching(/\/clipboard\/old\/paste$/), { method: 'POST' },
  )
  expect(wrapper.get('[role="status"]').text()).toContain('Ready for your next paste')
  wrapper.unmount()
})
