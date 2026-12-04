// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { reactive } from 'vue';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import WorkspaceSurface from './WorkspaceSurface.vue';

const routing = vi.hoisted(() => ({ route: {} as any, replace: vi.fn() }));
vi.mock('vue-router', () => ({
  useRoute: () => routing.route,
  useRouter: () => ({ replace: routing.replace }),
}));

const TabNav = {
  props: ['tabs', 'modelValue'],
  emits: ['update:modelValue'],
  template:
    '<nav><button v-for="tab in tabs" :key="tab.id" :data-tab="tab.id" @click="$emit(\'update:modelValue\', tab.id)">{{ tab.label }}</button></nav>',
};

function mountWorkspace(provider: 'google' | 'apple' | 'linux', query: Record<string, string> = {}) {
  routing.route = reactive({ path: `/${provider}`, query });
  return mount(WorkspaceSurface, {
    props: { provider },
    global: {
      stubs: {
        SurfaceTabNav: TabNav,
        ConnectionsPanel: {
          props: {
            collectionOnly: { type: Boolean, default: false },
            providerMode: { type: String, default: '' },
            browsePath: { type: String, default: '' },
          },
          template: '<div data-test="collections" :data-mode="providerMode" :data-only="String(collectionOnly)" :data-browse="browsePath" />',
        },
        RouterLink: { template: '<a><slot /></a>' },
        ConnectionSettingsPanel: {
          props: ['providerMode'],
          template: '<div data-test="connections" :data-mode="providerMode" />',
        },
        GoogleStudioSurface: { template: '<div data-test="studio" />' },
        UIcon: true,
      },
    },
  });
}

beforeEach(() => {
  localStorage.clear();
  setActivePinia(createPinia());
  routing.replace.mockClear();
});

describe('provider workspace', () => {
  it('lists only Google collections and keeps the local combined view out of the workspace', async () => {
    const wrapper = mountWorkspace('google');
    await flushPromises();
    expect(wrapper.get('[data-test="collections"]').attributes('data-mode')).toBe('cloud');
    expect(wrapper.get('[data-test="collections"]').attributes('data-only')).toBe('true');
    expect(wrapper.get('[data-test="collections"]').attributes('data-browse')).toBe('/google');
    expect(wrapper.find('[data-test="connections"]').exists()).toBe(false);
    expect(wrapper.text()).not.toContain('Local Mac apps');
    wrapper.unmount();
  });

  it('reaches the AI Studio tab without losing the account context', async () => {
    const wrapper = mountWorkspace('google', { account: 'google-fixture', collection: 'contacts' });
    await flushPromises();
    await wrapper.get('[data-tab="studio"]').trigger('click');
    expect(routing.replace).toHaveBeenCalledWith({
      path: '/google',
      query: { account: 'google-fixture', collection: 'contacts', tab: 'studio' },
    });
    wrapper.unmount();

    const studio = mountWorkspace('google', { tab: 'studio' });
    await flushPromises();
    expect(studio.find('[data-test="studio"]').exists()).toBe(true);
    expect(studio.find('[data-test="collections"]').exists()).toBe(false);
    studio.unmount();
  });

  it('keeps Apple on its local provider and refuses the Google-only studio tab', async () => {
    const wrapper = mountWorkspace('apple', { tab: 'studio' });
    await flushPromises();
    expect(wrapper.get('[data-test="collections"]').attributes('data-mode')).toBe('local');
    expect(wrapper.find('[data-tab="studio"]').exists()).toBe(false);
    expect(wrapper.find('[data-test="studio"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it('shows the Apple connections settings only on the connections tab', async () => {
    const wrapper = mountWorkspace('apple', { tab: 'connections' });
    await flushPromises();
    expect(wrapper.get('[data-test="connections"]').attributes('data-mode')).toBe('local');
    expect(wrapper.find('[data-test="collections"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it('states that Linux is unavailable and mounts no connection list', async () => {
    const wrapper = mountWorkspace('linux');
    await flushPromises();
    expect(wrapper.text()).toContain('Linux is unavailable until it is qualified');
    expect(wrapper.text()).toContain('No Linux adapter is qualified');
    expect(wrapper.find('[data-test="collections"]').exists()).toBe(false);
    expect(wrapper.find('[data-test="connections"]').exists()).toBe(false);
    expect(wrapper.findAll('.connection-card')).toHaveLength(0);
    wrapper.unmount();
  });
});
