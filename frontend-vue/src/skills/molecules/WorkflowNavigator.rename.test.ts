// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import WorkflowNavigator from './WorkflowNavigator.vue';
import { useWorkflowStore } from '../../stores/workflow';

vi.mock('@/api/preflight', () => ({
  ensureCapabilityReady: vi.fn(async (capability: string) => ({ capability, ready: true, repair: [] })),
}));

beforeEach(() => { setActivePinia(createPinia()); });
afterEach(() => { vi.unstubAllGlobals(); });

it('renames through the HTTP route and re-renders the Binder under its stable ID', async () => {
  let title = 'Garden';
  const calls: Array<{ path: string; init?: RequestInit }> = [];
  vi.stubGlobal('fetch', vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(String(url), 'http://localhost').pathname;
    calls.push({ path, init });
    if (path === '/api/binder/list') {
      return new Response(JSON.stringify({ binders: [{ id: 'garden', title, documents: [{ filename: 'seeds.md' }] }] }));
    }
    if (path === '/api/binder/garden/title') {
      title = JSON.parse(String(init?.body)).title;
      return new Response(JSON.stringify({ success: true, binder: { id: 'garden', title } }));
    }
    return new Response(JSON.stringify({}), { status: 404 });
  }));

  const store = useWorkflowStore();
  store.activeBinderId = 'garden';
  await store.fetchBinders(true);

  const wrapper = mount(WorkflowNavigator);
  await flushPromises();
  await wrapper.findAll('button').find(button => button.text().includes('Rename Binder'))!.trigger('click');
  await wrapper.get('form input').setValue('  Spring garden  ');
  await wrapper.get('form').trigger('submit');
  await flushPromises();

  const rename = calls.find(call => call.path === '/api/binder/garden/title');
  expect(rename?.init).toMatchObject({ method: 'PATCH', body: JSON.stringify({ title: 'Spring garden' }) });
  expect(wrapper.find('form').exists()).toBe(false);
  expect(wrapper.text()).toContain('Spring garden');
  expect(store.activeBinderId).toBe('garden');
  expect(store.binderChoices).toHaveLength(1);
  expect(store.binderChoices[0]).toMatchObject({ id: 'garden', title: 'Spring garden' });

  wrapper.unmount();
});
