// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import SnackbarContactsPanel from './SnackbarContactsPanel.vue'
import { useSnackbarOpsStore } from '../../../stores/snackbarOps'

vi.mock('../../../stores/snackbarOps', async () => {
  const { reactive } = await import('vue')
  const store = reactive({
    contactDuplicates: [] as any[],
    contactResults: [] as any[],
    contactStrong: 0,
    contactWeak: 0,
    contactBusy: false,
    contactNotice: '',
    contactError: '',
    fetchContactDuplicates: vi.fn(async () => {}),
    searchContacts: vi.fn(async () => {}),
    mergeContacts: vi.fn(async () => {}),
    linkContact: vi.fn(async () => {}),
    indexContact: vi.fn(async () => {}),
    bulkDeleteContacts: vi.fn(async () => {}),
  })
  return { useSnackbarOpsStore: () => store }
})

const stubs = {
  UButton: {
    props: ['disabled', 'variant', 'size', 'icon'],
    emits: ['click'],
    template: '<button :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
  UBadge: { props: ['type', 'size'], template: '<span class="badge"><slot /></span>' },
}

function srv() {
  return useSnackbarOpsStore() as unknown as Record<string, any>
}

beforeEach(() => {
  srv().contactDuplicates = []
  srv().contactResults = []
  srv().contactStrong = 0
  srv().contactWeak = 0
  srv().contactNotice = ''
  srv().contactError = ''
  srv().mergeContacts.mockClear()
})

it('shows the empty states and loads proposals on mount', async () => {
  const wrapper = mount(SnackbarContactsPanel, { global: { stubs } })
  await flushPromises()

  expect(wrapper.text()).toContain('No duplicate proposals')
  expect(wrapper.text()).toContain('No matches yet')
  expect(srv().fetchContactDuplicates).toHaveBeenCalled()
})

it('merges strong evidence and refuses a title-only proposal', async () => {
  srv().contactStrong = 1
  srv().contactWeak = 1
  srv().contactDuplicates = [
    {
      left: 'aaaa', right: 'bbbb', reason: 'email',
      right_card: { title: 'Alice Smith', sources: ['google'], emails: ['alice@example.com'], phones: [] },
    },
    { left: 'cccc', right: 'dddd', reason: 'similar title — review content' },
  ]

  const wrapper = mount(SnackbarContactsPanel, { global: { stubs } })
  await flushPromises()

  expect(wrapper.text()).toContain('Alice Smith')
  expect(wrapper.text()).toContain('alice@example.com')
  const merges = wrapper.findAll('button').filter((button) => button.text() === 'Keep second')
  expect(merges).toHaveLength(2)

  await merges[1].trigger('click')
  expect(srv().mergeContacts).not.toHaveBeenCalled()

  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
  try {
    await merges[0].trigger('click')
    expect(srv().mergeContacts).not.toHaveBeenCalled()
    confirm.mockReturnValue(true)
    await merges[0].trigger('click')
    expect(srv().mergeContacts).toHaveBeenCalledWith('bbbb', 'aaaa')
  } finally {
    confirm.mockRestore()
  }
})

it('surfaces an action error', async () => {
  srv().contactError = 'bulk delete needs explicit confirmation'

  const wrapper = mount(SnackbarContactsPanel, { global: { stubs } })
  await flushPromises()

  expect(wrapper.text()).toContain('bulk delete needs explicit confirmation')
})
