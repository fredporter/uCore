// @vitest-environment jsdom
import { mount, RouterLinkStub } from '@vue/test-utils'
import { beforeEach, expect, it } from 'vitest'
import SnackbarMenu from './SnackbarMenu.vue'

beforeEach(() => localStorage.clear())

it('keeps renamed and reordered destination mappings after reopening the menu', async () => {
  const options = { global: { stubs: { RouterLink: RouterLinkStub } } }
  const wrapper = mount(SnackbarMenu, options)
  await wrapper.get('input[aria-label="Label for Services health"]').setValue('Server status')
  await wrapper.get('input[type="checkbox"]').setValue(false)
  await wrapper.get('button[aria-label="Move Services health up"]').trigger('click')
  wrapper.unmount()

  const restored = mount(SnackbarMenu, options)
  const links = restored.findAllComponents(RouterLinkStub)
  expect(links[0].text()).toContain('Server status')
  expect(links[0].props('to')).toBe('/server?tab=services')
  expect(links.some(link => link.props('to') === '/')).toBe(false)
  restored.unmount()
})
