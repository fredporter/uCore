// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import SnackbarMenu from './SnackbarMenu.vue'

afterEach(() => vi.unstubAllGlobals())

it('saves native menu order, names and visibility to the host', async () => {
  const fields = { services: 'Services Health', clipboard: 'Clipboard' }
  const fetchMock = vi.fn().mockImplementation(async (_url, options) => ({
    ok: true,
    json: async () => ({
      fields,
      items: options.method === 'PUT' ? JSON.parse(options.body).items : [
        { id: 'services', label: '', visible: true },
        { id: 'clipboard', label: '', visible: true },
      ],
    }),
  }))
  vi.stubGlobal('fetch', fetchMock)

  const wrapper = mount(SnackbarMenu)
  wrapper.get('details').element.open = true
  await wrapper.get('details').trigger('toggle')
  await flushPromises()
  await wrapper.get('input[aria-label="Label for Clipboard"]').setValue('Recent copies')
  await wrapper.get('input[type="checkbox"]').setValue(false)
  await wrapper.get('button[aria-label="Move Clipboard up"]').trigger('click')
  await wrapper.get('form').trigger('submit')
  await flushPromises()

  const [url, options] = fetchMock.mock.lastCall!
  expect(url).toMatch(/\/api\/surfaces\/popcorn\/menu$/)
  expect(options.method).toBe('PUT')
  expect(JSON.parse(options.body).items).toEqual([
    { id: 'clipboard', label: 'Recent copies', visible: true },
    { id: 'services', label: '', visible: false },
  ])
  expect(wrapper.text()).toContain('Popcorn applies changes on its next refresh.')
  wrapper.unmount()
})
