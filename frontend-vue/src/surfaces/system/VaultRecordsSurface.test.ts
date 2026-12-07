// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { reactive } from 'vue';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useShellStore } from '../../stores/shell';
import VaultRecordsSurface from './VaultRecordsSurface.vue';

const routing = vi.hoisted(() => ({ route: {} as any, replace: vi.fn() }));
vi.mock('vue-router', () => ({
  useRoute: () => routing.route,
  useRouter: () => ({ replace: routing.replace }),
}));

beforeEach(() => {
  localStorage.clear();
  setActivePinia(createPinia());
  routing.replace.mockClear();
  routing.route = reactive({ query: { collection: 'contacts', record: 'record-7', account: 'account-2' } });
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ platform: 'macos', records: [] }))));
});
afterEach(() => vi.unstubAllGlobals());

it('browses the selected collection and opens the shared Vault sidebar on demand', async () => {
  const wrapper = mount(VaultRecordsSurface, {
    global: { stubs: { ConnectionsPanel: { props: ['initialKind'], template: '<div data-test="records">{{ initialKind }}</div>' }, UIcon: true } },
  });
  await flushPromises();

  const shell = useShellStore();
  expect(wrapper.get('[data-test="records"]').text()).toBe('contacts');
  expect(wrapper.get('a[aria-current="page"]').attributes('aria-label')).toBe('Contacts');
  await wrapper.get('a[aria-label="Notes"]').trigger('click');
  expect(routing.replace).toHaveBeenCalledWith({ query: { collection: 'notes', account: 'account-2' } });
  expect(shell.sidebarOpen).toBe(false);
  await wrapper.findAll('button').find(button => button.text() === 'Browse Vault')!.trigger('click');
  expect(shell.sidebarOpen).toBe(true);
  expect(shell.sidebarMode).toBe('vault');

  await wrapper.findAll('button').find(button => button.text() === 'All connected records')!.trigger('click');
  expect(routing.replace).toHaveBeenCalledWith({ query: { collection: 'contacts' } });
  wrapper.unmount();
});
