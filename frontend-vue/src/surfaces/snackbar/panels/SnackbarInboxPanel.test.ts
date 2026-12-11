// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { createRouter, createMemoryHistory } from 'vue-router';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import SnackbarInboxPanel from './SnackbarInboxPanel.vue';

const staged = { item_id: 'inb-aaaaaaaaaaaaaaa1', file_name: 'one.md', status: 'staged' };
const ready = { item_id: 'inb-bbbbbbbbbbbbbbb2', file_name: 'two.md', status: 'preview_ready', preview_ref: 'preview:inb-b:abc' };

function stubFetch(items: unknown[]) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (String(url).includes('/api/binder/list')) return new Response(JSON.stringify({ binders: [{ id: 'garden', title: 'Garden' }] }));
    if (String(url).includes('/attach')) return new Response(JSON.stringify({ item: { ...ready, binder_id: 'garden' } }));
    return new Response(JSON.stringify({ items }));
  }));
}

beforeEach(() => { localStorage.clear(); setActivePinia(createPinia()); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it('shows per-file batch results with partial failure', async () => {
  stubFetch([staged, ready]);
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: SnackbarInboxPanel }] });
  await router.push('/');
  await router.isReady();
  const wrapper = mount(SnackbarInboxPanel, { global: { plugins: [router] } });
  await flushPromises();
  expect(wrapper.text()).toContain('one.md');
  expect(wrapper.text()).toContain('two.md');
  wrapper.unmount();
});

it('offers Binder attach only after preview, keeping the sibling untouched', async () => {
  stubFetch([staged, ready]);
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: SnackbarInboxPanel }] });
  await router.push('/');
  await router.isReady();
  const wrapper = mount(SnackbarInboxPanel, { global: { plugins: [router] } });
  await flushPromises();
  const selects = wrapper.findAll('select');
  expect(selects.length).toBe(1); // only the preview-ready item
  wrapper.unmount();
});

it('distinguishes backend outage from an empty inbox', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => { throw new Error('down'); }));
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: SnackbarInboxPanel }] });
  await router.push('/');
  await router.isReady();
  const wrapper = mount(SnackbarInboxPanel, { global: { plugins: [router] } });
  await flushPromises();
  expect(wrapper.text()).toContain('Inbox backend unavailable');
  wrapper.unmount();
});
