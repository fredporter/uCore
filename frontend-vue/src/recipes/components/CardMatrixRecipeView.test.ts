// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import type { CardMatrixRecipe } from '../recipes'
import CardMatrixRecipeView from './CardMatrixRecipeView.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

it('keeps pins in pinning order and restores the view and pins after remounting', async () => {
  const recipe: CardMatrixRecipe = {
    id: 'test-installed-surfaces',
    recipe: 'card-matrix',
    paradigm: 'usx',
    version: 1,
    title: 'Installed Surfaces',
    description: 'Available surfaces',
    cards: ['Zebra', 'Apple', 'Mango'].map(title => ({
      id: title, title, icon: 'dashboard', description: title, metric: 'Available',
    })),
  }
  const render = () => mount(CardMatrixRecipeView, { props: { recipe } })
  let wrapper = render()
  const titles = () => wrapper.findAll('h3').map(heading => heading.text())
  const pin = (title: string) => wrapper.get(`button[aria-label="Pin ${title}"]`).trigger('click')

  expect(titles()).toEqual(['Apple', 'Mango', 'Zebra'])
  expect(wrapper.get('.u-badge--pill').text()).toBe('Available')
  await pin('Zebra')
  await pin('Mango')
  await wrapper.findAll('.matrix-views button')[1].trigger('click')
  expect(titles()).toEqual(['Zebra', 'Mango', 'Apple'])
  wrapper.unmount()

  wrapper = render()
  expect(wrapper.find('.matrix-grid--list').exists()).toBe(true)
  expect(titles()).toEqual(['Zebra', 'Mango', 'Apple'])
  await pin('Zebra')
  expect(titles()).toEqual(['Mango', 'Apple', 'Zebra'])

  wrapper.unmount()
  localStorage.removeItem('ucore:card-matrix:test-installed-surfaces')
})
