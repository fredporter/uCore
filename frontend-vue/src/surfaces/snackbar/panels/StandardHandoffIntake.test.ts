// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { createRouter, createMemoryHistory } from 'vue-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import StandardHandoffIntake from './StandardHandoffIntake.vue';
import { useIdentityStore } from '../../../stores/identity';

beforeEach(() => {
  setActivePinia(createPinia());
  vi.unstubAllGlobals();
  localStorage.clear();
});

async function mountPanel() {
  const pinia = createPinia();
  setActivePinia(pinia);
  const identity = useIdentityStore();
  (identity as unknown as { activeProfileId: string }).activeProfileId = 'default';
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: { template: '<div />' } }],
  });
  await router.push('/');
  const wrapper = mount(StandardHandoffIntake, { global: { plugins: [pinia, router] } });
  return wrapper;
}

describe('StandardHandoffIntake', () => {
  it('imports a .vcf via the standard endpoint and reports counts', async () => {
    const fetchMock = vi.fn(async (..._args: unknown[]) => ({
      ok: true,
      json: async () => ({ state: 'imported', imported: 2, updated: 0, matched: 2, kinds: { contacts: 2 } }),
    }));
    vi.stubGlobal('fetch', fetchMock);
    const wrapper = await mountPanel();
    const input = wrapper.find('input[type="file"]');
    const file = new File(['BEGIN:VCARD'], 'people.vcf');
    Object.defineProperty(input.element, 'files', { value: [file] });
    await input.trigger('change');
    await wrapper.find('form').trigger('submit');
    await flushPromises();
    const call = fetchMock.mock.calls[0] as unknown as [string, any];
    expect(call[0]).toContain('/api/snackbar/sync/standard/import?source=vcf');
    expect(call[1].method).toBe('POST');
    expect(wrapper.text()).toContain('Imported 2 new, updated 0 (2 contacts)');
    expect(wrapper.text()).toContain('Review in Feeds');
    wrapper.unmount();
  });

  it('routes .ics files with the ics source and surfaces endpoint errors', async () => {
    const fetchMock = vi.fn(async (..._args: unknown[]) => ({
      ok: false,
      json: async () => ({ error: 'That file is a calendar export, not a contacts file' }),
    }));
    vi.stubGlobal('fetch', fetchMock);
    const wrapper = await mountPanel();
    const input = wrapper.find('input[type="file"]');
    const file = new File(['BEGIN:VCALENDAR'], 'cal.ics');
    Object.defineProperty(input.element, 'files', { value: [file] });
    await input.trigger('change');
    await wrapper.find('form').trigger('submit');
    await flushPromises();
    expect((fetchMock.mock.calls[0] as unknown as [string])[0]).toContain('source=ics');
    expect(wrapper.text()).toContain('calendar export');
    wrapper.unmount();
  });
});
