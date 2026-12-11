// @vitest-environment jsdom
import { createPinia, setActivePinia } from 'pinia';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  DEFAULT_VAULT_PATH_DISPLAY,
  useVaultPathsStore,
} from './vaultPaths';

beforeEach(() => {
  localStorage.clear();
  setActivePinia(createPinia());
});
afterEach(() => vi.unstubAllGlobals());

it('shows the documented defaults before the configuration loads', () => {
  const store = useVaultPathsStore();
  expect(store.effective.user).toBe(DEFAULT_VAULT_PATH_DISPLAY.user);
  expect(store.effective.user).toBe('~/Documents/Vault');
  expect(store.effective.shared).toBe('~/Documents/Shared');
  expect(store.loaded).toBe(false);
});

it('adopts the effective roots from GET /api/system/vault-paths', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      new Response(
        JSON.stringify({
          effective: {
            user: '/tmp/disposable/Personal',
            shared: '/tmp/disposable/Community',
            public: '/tmp/disposable/Reference',
          },
          persisted: {},
          defaults: {},
          environment_overrides: { user: null, shared: null, public: null },
          restart_required: true,
        }),
      ),
    ),
  );

  const store = useVaultPathsStore();
  await store.load();

  expect(store.effective.user).toBe('/tmp/disposable/Personal');
  expect(store.effective.shared).toBe('/tmp/disposable/Community');
  expect(store.effective.public).toBe('/tmp/disposable/Reference');
  expect(store.loaded).toBe(true);

  // A second load is a no-op once loaded.
  const fetchMock = fetch as ReturnType<typeof vi.fn>;
  const calls = fetchMock.mock.calls.length;
  await store.load();
  expect(fetchMock.mock.calls.length).toBe(calls);
});

it('keeps the documented defaults when the endpoint is unavailable', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response('unavailable', { status: 503 })),
  );

  const store = useVaultPathsStore();
  await store.load();

  expect(store.effective.user).toBe('~/Documents/Vault');
  expect(store.loaded).toBe(false);
});
