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

it('selects the vault shell-browser mode on entry but opens the sidebar only on demand', async () => {
  const pinia = createPinia();
  setActivePinia(pinia);
  // Pre-set a different browser mode: direct /vault entry must re-select vault.
  useShellStore().setSidebarMode('binders');
  expect(useShellStore().sidebarMode).toBe('binders');

  const wrapper = mount(VaultRecordsSurface, {
    global: { plugins: [pinia], stubs: { ConnectionsPanel: { props: ['initialKind'], template: '<div data-test="records">{{ initialKind }}</div>' }, UIcon: true } },
  });
  await flushPromises();

  const shell = useShellStore();
  expect(shell.sidebarMode).toBe('vault');
  expect(shell.sidebarOpen).toBe(false);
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


// ---------------------------------------------------------------------------
// K06 subtask 5: bookmark / reading-list exchange section pins.
// The exchange section is the manual-file-exchange UI in VaultRecordsSurface:
// source select follows /api/apps platform, import posts {html, source},
// export downloads udos-bookmarks.html, and "Read locally" exists only on
// reading-list items. No UCodeSurface.vue involvement.
// ---------------------------------------------------------------------------

function mountVault(pinia = createPinia()) {
  setActivePinia(pinia);
  return mount(VaultRecordsSurface, {
    global: {
      plugins: [pinia],
      stubs: {
        ConnectionsPanel: { props: ['initialKind'], template: '<div data-test="records">{{ initialKind }}</div>' },
        UIcon: true,
      },
    },
  });
}

function jsonResponse(payload: unknown, ok = true) {
  return new Response(JSON.stringify(payload), {
    status: ok ? 200 : 400,
    headers: { 'Content-Type': 'application/json' },
  });
}

const bookmarkRecord = {
  id: 'b'.repeat(32),
  kind: 'bookmarks',
  data: { title: 'Example', url: 'https://example.com/', folders: ['Favorites'], favourite: true, read: false },
};
const readingRecord = {
  id: 'c'.repeat(32),
  kind: 'reading_list',
  data: { title: 'Read me', url: 'https://example.org/read', folders: ['Reading List'], favourite: false, read: false },
};

it('renders the browser exchange section with honest manual-exchange copy', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({ platform: 'macos', records: [] })));
  const wrapper = mountVault();
  await flushPromises();
  const section = wrapper.get('.browser-exchange');
  expect(section.text()).toContain('Bookmarks and reading lists');
  expect(section.text()).toContain('your browser owns continuous cloud sync');
  expect(section.get('#browser-source').element).toBeTruthy();
  expect(wrapper.get('#browser-export-file').attributes('accept')).toContain('.html');
  expect(wrapper.findAll('button').some((b) => b.text().includes('Export HTML'))).toBe(true);
  wrapper.unmount();
});

it('defaults the source select to Safari on macOS and Firefox elsewhere', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({ platform: 'macos', records: [] })));
  const mac = mountVault();
  await flushPromises();
  expect((mac.get('#browser-source').element as HTMLSelectElement).value).toBe('safari');
  mac.unmount();

  vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({ platform: 'linux', records: [] })));
  const linux = mountVault();
  await flushPromises();
  expect((linux.get('#browser-source').element as HTMLSelectElement).value).toBe('firefox');
  linux.unmount();
});

it('shows kind toggle counts and lists only the active kind', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      jsonResponse({ platform: 'macos', records: [bookmarkRecord, readingRecord] }),
    ),
  );
  const wrapper = mountVault();
  await flushPromises();
  const toggles = wrapper.findAll('button').filter((b) => b.attributes('aria-pressed') !== undefined);
  expect(toggles.map((b) => b.text())).toEqual([
    'Bookmarks / favourites · 1',
    'Reading list · 1',
  ]);
  // Default active kind is bookmarks: the reading-list title is not listed yet.
  expect(wrapper.text()).toContain('Example');
  expect(wrapper.text()).not.toContain('Read me');
  await toggles.find((b) => b.text().startsWith('Reading list'))!.trigger('click');
  expect(wrapper.text()).toContain('Read me');
  expect(wrapper.text()).not.toContain('Example');
  wrapper.unmount();
});

function fakeFile(name: string, content: string, type = 'text/html') {
  const file = {
    name,
    size: new TextEncoder().encode(content).length,
    text: async () => content,
  } as unknown as File;
  return file;
}

function setInputFile(wrapper: ReturnType<typeof mountVault>, file: File) {
  const input = wrapper.get('#browser-export-file').element as HTMLInputElement;
  Object.defineProperty(input, 'files', { value: [file], configurable: true });
  return input;
}

it('import posts {html, source} without selection and shows N added · M updated', async () => {
  const calls: Array<{ url: string; init?: any }> = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: any) => {
      calls.push({ url, init });
      if (url.endsWith('/api/apps')) return jsonResponse({ platform: 'macos', records: [] });
      if (url.endsWith('/api/snackbar/sync/browser/import')) {
        return jsonResponse({ imported: 2, updated: 1, matched: 3, skipped: 0, mode: 'manual-file-exchange' });
      }
      if (url.endsWith('/api/connections/records')) {
        return jsonResponse({ records: [bookmarkRecord, readingRecord] });
      }
      return jsonResponse({});
    }),
  );
  const wrapper = mountVault();
  await flushPromises();
  calls.length = 0;

  const html = '<DL><p><DT><A HREF="https://example.com/">Example</A></DL>';
  const input = setInputFile(wrapper, fakeFile('bookmarks.html', html));
  await wrapper.get('#browser-export-file').trigger('change');
  await flushPromises();

  const importCall = calls.find((c) => c.url.endsWith('/api/snackbar/sync/browser/import'));
  expect(importCall).toBeTruthy();
  expect(importCall!.init.method).toBe('POST');
  const body = JSON.parse(importCall!.init.body);
  expect(body).toEqual({ html, source: 'safari' });
  expect(body).not.toHaveProperty('selection');
  expect(wrapper.get('[role="status"]').text()).toBe(
    '2 added · 1 updated. No browser settings were changed.',
  );
  // The component clears the file input after import.
  expect(input.value).toBe('');
  wrapper.unmount();
});

it('rejects a file over 2 MB client-side without posting', async () => {
  const fetchMock = vi.fn(async (url: string) =>
    url.endsWith('/api/apps')
      ? jsonResponse({ platform: 'macos', records: [] })
      : jsonResponse({ records: [] }),
  );
  vi.stubGlobal('fetch', fetchMock);
  const wrapper = mountVault();
  await flushPromises();
  const importCallsBefore = fetchMock.mock.calls.filter(([u]) =>
    String(u).endsWith('/api/snackbar/sync/browser/import'),
  ).length;

  // A File-like object whose reported size exceeds the cap (no 2 MB body).
  const big = { name: 'big.html', size: 2_000_001, text: async () => '<DL></DL>' } as unknown as File;
  setInputFile(wrapper, big);
  await wrapper.get('#browser-export-file').trigger('change');
  await flushPromises();

  expect(wrapper.get('[role="alert"]').text()).toContain('under 2 MB');
  const importCallsAfter = fetchMock.mock.calls.filter(([u]) =>
    String(u).endsWith('/api/snackbar/sync/browser/import'),
  ).length;
  expect(importCallsAfter).toBe(importCallsBefore);
  wrapper.unmount();
});

it('shows the backend error text when import fails', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) =>
      url.endsWith('/api/apps')
        ? jsonResponse({ platform: 'macos', records: [] })
        : url.endsWith('/api/snackbar/sync/browser/import')
          ? new Response('Choose a bookmark HTML export under 2 MB', { status: 400 })
          : jsonResponse({ records: [] }),
    ),
  );
  const wrapper = mountVault();
  await flushPromises();
  setInputFile(wrapper, fakeFile('bookmarks.html', '<DL><p></DL>'));
  await wrapper.get('#browser-export-file').trigger('change');
  await flushPromises();
  expect(wrapper.get('[role="alert"]').text()).toContain('under 2 MB');
  wrapper.unmount();
});

it('export fetches the export endpoint and downloads udos-bookmarks.html', async () => {
  const created: string[] = [];
  const realCreate = URL.createObjectURL;
  const realRevoke = URL.revokeObjectURL;
  URL.createObjectURL = vi.fn(() => {
    const url = 'blob:mock-export';
    created.push(url);
    return url;
  }) as typeof URL.createObjectURL;
  URL.revokeObjectURL = vi.fn() as typeof URL.revokeObjectURL;
  const clicks: Array<{ href: string; download: string }> = [];
  const realClick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    clicks.push({ href: (this as HTMLAnchorElement).href, download: (this as HTMLAnchorElement).download });
  };

  const fetchMock = vi.fn(async (url: string, _init?: any) => {
    void _init;
    if (url.endsWith('/api/apps')) return jsonResponse({ platform: 'macos', records: [] });
    if (url.endsWith('/api/snackbar/sync/browser/export')) {
      return new Response('<!DOCTYPE NETSCAPE-Bookmark-file-1>', { status: 200 });
    }
    return jsonResponse({ records: [] });
  });
  vi.stubGlobal('fetch', fetchMock);

  try {
    vi.useFakeTimers();
    const wrapper = mountVault();
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
    // Let onMounted settle without advancing the fake clock yet.
    await Promise.resolve();
    await Promise.resolve();

    const exportButton = wrapper.findAll('button').find((b) => b.text().includes('Export HTML'))!;
    await exportButton.trigger('click');
    // Flush the async exportFile promise chain under fake timers.
    await vi.waitFor(() => expect(created).toHaveLength(1));
    expect(clicks).toEqual([{ href: 'blob:mock-export', download: 'udos-bookmarks.html' }]);
    const exportCalls = fetchMock.mock.calls.filter(([u]) =>
      String(u).endsWith('/api/snackbar/sync/browser/export'),
    );
    expect(exportCalls).toHaveLength(1);
    // The export fetch is a bare GET: no init argument is passed.
    expect((exportCalls[0] as unknown as any[])[1]).toBeUndefined();
    vi.runAllTimers();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:mock-export');
    wrapper.unmount();
  } finally {
    vi.useRealTimers();
    URL.createObjectURL = realCreate;
    URL.revokeObjectURL = realRevoke;
    HTMLAnchorElement.prototype.click = realClick;
  }
});

it('shows "Read locally" only on reading-list items and saves the flag', async () => {
  const seen: Array<{ url: string; body: any }> = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: any) => {
      if (url.endsWith('/api/apps')) return jsonResponse({ platform: 'macos', records: [] });
      if (url.endsWith('/api/connections/records') && init?.method === 'POST') {
        seen.push({ url, body: JSON.parse(init.body) });
        return jsonResponse({ records: [bookmarkRecord, { ...readingRecord, data: { ...readingRecord.data, read: true } }] });
      }
      if (url.endsWith('/api/connections/records')) {
        return jsonResponse({ records: [bookmarkRecord, readingRecord] });
      }
      return jsonResponse({});
    }),
  );
  const wrapper = mountVault();
  await flushPromises();

  // Bookmarks active by default: no "Read locally" anywhere.
  expect(wrapper.text()).not.toContain('Read locally');
  const toggle = wrapper.findAll('button').find((b) => b.text().startsWith('Reading list'))!;
  await toggle.trigger('click');
  expect(wrapper.text()).toContain('Read locally');

  const checkbox = wrapper.find('input[type="checkbox"]');
  expect(checkbox.exists()).toBe(true);
  await checkbox.setValue(true);
  await flushPromises();

  expect(seen).toHaveLength(1);
  expect(seen[0].body.id).toBe(readingRecord.id);
  expect(seen[0].body.kind).toBe('reading_list');
  expect(seen[0].body.data.read).toBe(true);
  expect(seen[0].body.data.url).toBe(readingRecord.data.url);
  wrapper.unmount();
});
