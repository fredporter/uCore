// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia } from 'pinia';
import { beforeEach, expect, it, vi } from 'vitest';
import ConnectionsPanel from './ConnectionsPanel.vue';

const { route, push } = vi.hoisted(() => ({ route: { query: {} as Record<string, string> }, push: vi.fn() }));
vi.mock('vue-router', () => ({ useRouter: () => ({ push }), useRoute: () => route }));

beforeEach(() => {
  route.query = {};
  push.mockClear();
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: vi.fn() });
});

function providerState(extra: Record<string, unknown> = {}) {
  return {
    setup: { completed: true, display_name: 'Fixture' },
    connections: [],
    counts: {},
    duplicates: [],
    conflicts: [],
    providers: {
      google: {
        available: true,
        mode: 'direct-cloud',
        direct_access_allowed: true,
        capabilities: {
          adapter_available: true,
          qualified: false,
          account_identity: 'oauth_profile_email_and_subject',
          collections: {
            tasks: { supported: true, available: true, state: 'read-write', read: true, create: true, update: true, delete: false, native_identity: 'TaskList.id', limitations: '' },
            notes: { supported: false, available: false, state: 'unsupported', read: false, create: false, update: false, delete: false, native_identity: 'none', limitations: 'Use Snackbar file handoff for Drive notes.' },
          },
        },
      },
      apple: {
        available: true,
        mode: 'local-apps',
        capabilities: {
          adapter_available: true,
          qualified: false,
          account_identity: 'host_local_account_not_recorded',
          collections: {
            contacts: { supported: true, available: true, state: 'read-write', read: true, create: true, update: true, delete: false, native_identity: 'Contact id', limitations: '' },
          },
        },
      },
    },
    ...extra,
  };
}

const googleConnection = { id: 'google-fixture', provider: 'google', health: { account: 'alice@example.com', state: 'connected' }, config: { collections: { tasks: { lists: [] } } } };
const appleConnection = { id: 'apple-fixture', provider: 'apple', health: { account: '', state: 'connected' }, config: { collections: { contacts: { lists: [] } } } };

it('lists only the workspace provider and offers an explicit account choice', async () => {
  const fetchMock = vi.fn(async (url: string) => ({
    ok: true,
    json: async () => (url.includes('/records') ? { records: [] } : providerState({ connections: [googleConnection, appleConnection] })),
  }));
  vi.stubGlobal('fetch', fetchMock);
  const wrapper = mount(ConnectionsPanel, {
    props: { providerMode: 'cloud', collectionOnly: true },
    global: { plugins: [createPinia()] },
  });
  await flushPromises();
  expect(wrapper.text()).toContain('alice@example.com');
  expect(wrapper.text()).not.toContain('Apple on this Mac');
  expect(wrapper.text()).toContain('Choose an account before browsing');
  expect(fetchMock.mock.calls.some(call => String(call[0]).includes('/records'))).toBe(false);
  expect(wrapper.text()).toContain('Google collections');
  wrapper.unmount();
});

it('names the provider when browsing an account snapshot and hides unsupported kinds', async () => {
  route.query = { account: 'google-fixture' };
  const fetchMock = vi.fn(async (url: string) => ({
    ok: true,
    json: async () => (url.includes('/records')
      ? { records: [{ id: 'tasks:list-1/one', kind: 'tasks', data: { title: 'First task', source_list_id: 'list-1' } }] }
      : providerState({ connections: [googleConnection, appleConnection] })),
  }));
  vi.stubGlobal('fetch', fetchMock);
  const wrapper = mount(ConnectionsPanel, {
    props: { providerMode: 'cloud', collectionOnly: true },
    global: { plugins: [createPinia()] },
  });
  await flushPromises();
  expect(fetchMock.mock.calls.some(call => String(call[0]).includes('/records?account=google-fixture&provider=google'))).toBe(true);
  expect(wrapper.text()).toContain('Native records from alice@example.com');
  expect(wrapper.text()).toContain('First task');
  expect(wrapper.text()).not.toContain('Notes');
  wrapper.unmount();
});

it('states a cross-provider account link instead of fetching that account', async () => {
  route.query = { account: 'apple-fixture' };
  const fetchMock = vi.fn(async (url: string) => ({
    ok: true,
    json: async () => (url.includes('/records') ? { records: [] } : providerState({ connections: [googleConnection, appleConnection] })),
  }));
  vi.stubGlobal('fetch', fetchMock);
  const wrapper = mount(ConnectionsPanel, {
    props: { providerMode: 'cloud', collectionOnly: true },
    global: { plugins: [createPinia()] },
  });
  await flushPromises();
  const alert = wrapper.get('[role="alert"]').text();
  expect(alert).toContain('not a Google one');
  expect(wrapper.text()).toContain('Account link not accepted');
  expect(fetchMock.mock.calls.some(call => String(call[0]).includes('/records'))).toBe(false);
  wrapper.unmount();
});

it('browses the first supported collection of the chosen account', async () => {
  const connection = {
    id: 'google-fixture', provider: 'google',
    health: { account: 'alice@example.com', state: 'connected' },
    config: { collections: { notes: { lists: [] }, tasks: { lists: [] } } },
  };
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
    ok: true,
    json: async () => (url.includes('/records') ? { records: [] } : providerState({ connections: [connection] })),
  })));
  const wrapper = mount(ConnectionsPanel, {
    props: { providerMode: 'cloud', collectionOnly: true },
    global: { plugins: [createPinia()] },
  });
  await flushPromises();
  await wrapper.get('.connection-chooser button').trigger('click');
  expect(push).toHaveBeenCalledWith({
    path: '/vault',
    query: { account: 'google-fixture', collection: 'tasks' },
  });
  wrapper.unmount();
});

it('labels the local combined collection and keeps each row source visible', async () => {
  const records = [{
    id: 'tasks:one', kind: 'tasks',
    data: { title: 'Shared task', flags: ['yellow'] },
    sources: [{ provider: 'google', account: 'alice@example.com', connection: 'google-fixture' }],
  }];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
    ok: true,
    json: async () => (url.includes('/records') ? { records } : providerState()),
  })));
  const wrapper = mount(ConnectionsPanel, {
    props: { providerMode: 'all', collectionOnly: true },
    global: { plugins: [createPinia()] },
  });
  await flushPromises();
  expect(wrapper.text()).toContain('Local combined records');
  expect(wrapper.text()).toContain('alice@example.com');
  expect(wrapper.text()).toContain('yellow');
  wrapper.unmount();
});
