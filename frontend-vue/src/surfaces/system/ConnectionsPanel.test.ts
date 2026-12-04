// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ConnectionsPanel from './ConnectionsPanel.vue';
const { route } = vi.hoisted(() => ({ route: { query: {} as Record<string, string> } }));
vi.mock('vue-router',()=>({useRouter:()=>({push:vi.fn()}),useRoute:()=>route}));

beforeEach(()=>{
  route.query = {};
  vi.stubGlobal('localStorage',{getItem:()=>null,setItem:vi.fn()});
});
describe('connection setup',()=>{
  it('does not import or enable sources just by opening setup',async()=>{
    const fetchMock=vi.fn(async(url:string)=>({ok:true,json:async()=>url.endsWith('/records')?{records:[]}:{setup:{completed:false},connections:[],counts:{},duplicates:[],conflicts:[]}}));
    vi.stubGlobal('fetch',fetchMock);
    const wrapper=mount(ConnectionsPanel,{global:{plugins:[createPinia()]}});
    await flushPromises();
    expect(wrapper.text()).toContain('Set up your workspace');
    expect(wrapper.text()).toContain('Add Workspace');
    expect(wrapper.text()).toContain('Add Gmail');
    expect(fetchMock.mock.calls.every(call=>!call[0].includes('/sync')&&!call[0].includes('/discover'))).toBe(true);
    wrapper.unmount();
  });
  it.each([
    ['Add Workspace', 'workspace', 'tasks'],
    ['Add Gmail', 'gmail', 'mail'],
  ])('%s creates a disabled scoped connection and leaves sign-in explicit', async (label, purpose, collection) => {
    const fetchMock=vi.fn(async(url:string,options?:any)=>({ok:true,json:async()=>url.endsWith('/records')?{records:[]}:options?.method==='POST'?{id:'created'}:{setup:{completed:true},connections:[],counts:{},duplicates:[],conflicts:[]}}));
    vi.stubGlobal('fetch',fetchMock);
    const wrapper=mount(ConnectionsPanel,{global:{plugins:[createPinia()]}});
    await flushPromises();
    const button=wrapper.findAll('button').find(button=>button.text().includes(label))!;
    await button.trigger('click');await flushPromises();
    const post=fetchMock.mock.calls.find(call=>call[1]?.method==='POST')!;
    const body=JSON.parse(post[1].body);
    expect(body.provider).toBe('google');
    expect(body.config.enabled).toBe(false);
    expect(body.config.oauth_purpose).toBe(purpose);
    expect(Object.keys(body.config.collections)).toEqual([collection]);
    expect(body.config.collections[collection].lists).toEqual([]);
    expect(fetchMock.mock.calls.some(call=>call[0].includes('/authorize'))).toBe(false);
    wrapper.unmount();
  });
});

it('records native identity, unsupported state and truthful operations from the contract', async () => {
  const collection = (extra: Record<string, unknown>) => ({
    supported: true,
    available: true,
    read_only: false,
    preconditions: [] as string[],
    ...extra,
  });
  const state = {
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
          account_identity_detail: 'health.account records the profile email',
          collections: {
            tasks: collection({ state: 'read-write', read: true, create: true, update: true, delete: false, native_identity: "TaskList.id + '/' + Task.id", limitations: 'Native field round-trip qualification pending.' }),
            notes: collection({ supported: false, available: false, state: 'unsupported', read: false, create: false, update: false, delete: false, native_identity: 'none: no adapter path', limitations: 'No Drive notes adapter exists. Use Snackbar file handoff for Drive notes.' }),
            mail: collection({ state: 'read-write', read: true, create: false, update: true, delete: false, native_identity: 'Gmail message id (users/me/messages/<id>)', limitations: 'Existing message flags and read state only.' }),
          },
        },
      },
      apple: {
        available: false,
        mode: 'local-apps',
        capabilities: {
          adapter_available: false,
          qualified: false,
          account_identity: 'host_local_account_not_recorded',
          account_identity_detail: 'the adapter is scoped to the apps on this Mac',
          collections: {
            mail: collection({ available: false, state: 'unavailable', read: false, create: false, update: false, delete: false, native_identity: 'RFC Message-ID header of the message (not mailbox-unique)', limitations: 'Inbox only, first 200 messages.' }),
          },
        },
      },
    },
  };
  const fetchMock = vi.fn(async (url: string) => ({
    ok: true,
    json: async () => (url.endsWith('/records') ? { records: [] } : state),
  }));
  vi.stubGlobal('fetch', fetchMock);
  const wrapper = mount(ConnectionsPanel, { global: { plugins: [createPinia()] } });
  await flushPromises();
  const card = (provider: string) => wrapper.findAll('section.connection-card')
    .find(section => section.find('h3').text().includes(provider))!;
  const google = card('Google').find('details.connection-capabilities');
  expect(google.text()).toContain('Account identity: the signed-in Google profile email');
  expect(google.text()).toContain("Native identity: TaskList.id + '/' + Task.id");
  expect(google.text()).toContain('Native identity: none: no adapter path');
  expect(google.text()).toContain('Not supported');
  expect(google.text()).toContain('Snackbar file handoff');
  const mail = google.findAll('dd').find(row => row.text().includes('Gmail message id'))!;
  expect(mail.text()).toContain('Create unavailable');
  expect(mail.text()).not.toMatch(/· Create ·/);
  expect(google.text()).toContain('Delete unavailable');
  expect(google.text()).not.toMatch(/· Delete ·/);
  const apple = card('Local Mac apps').find('details.connection-capabilities');
  expect(apple.text()).toContain('Unavailable on this host.');
  expect(apple.text()).toContain('Account identity: not recorded');
  expect(apple.text()).toContain('not mailbox-unique');
  expect(apple.text()).not.toMatch(/· (Create|Update) ·/);
  wrapper.unmount();
});

it('keeps same-name task lists separate within an account', async () => {
  route.query = { account: 'google-fixture' };
  const records = [
    { id: 'tasks:list-1/one', kind: 'tasks', data: { title: 'First task', list: 'Today', source_list_id: 'list-1' } },
    { id: 'tasks:list-2/two', kind: 'tasks', data: { title: 'Second task', list: 'Today', source_list_id: 'list-2' } },
  ];
  const fetchMock = vi.fn(async (url: string) => ({
    ok: true,
    json: async () => url.endsWith('/records?account=google-fixture')
      ? { records }
      : { setup: { completed: true }, connections: [], counts: {} },
  }));
  vi.stubGlobal('fetch', fetchMock);
  const wrapper = mount(ConnectionsPanel, {
    props: { collectionOnly: true, initialKind: 'tasks' },
    global: { plugins: [createPinia()] },
  });
  await flushPromises();
  const lists = wrapper.findAll('ul');
  expect(lists.map(list => list.text())).toEqual(['First task', 'Second task']);
  wrapper.unmount();
});
