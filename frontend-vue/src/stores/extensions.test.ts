// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createPinia, setActivePinia } from 'pinia';
import { useExtensionStore } from './extensions';

/**
 * The store may only report what the backend confirmed.
 *
 * A refused toggle leaves the status untouched and surfaces the message; a
 * successful one records the operator's preference. There is no install or repair
 * action left to flip anything optimistically — those live in the application
 * catalogue, where a release has to be verified before it is offered.
 */
beforeEach(() => {
  setActivePinia(createPinia());
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function respond(status: number, body: unknown = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  );
}

it('leaves status unchanged and never reports running when the toggle is refused', async () => {
  respond(500, { error: 'boom' });
  const store = useExtensionStore();
  const before = store.getStatus('browserui');

  await store.toggleExtension('browserui', true);

  expect(store.getStatus('browserui')).toBe(before);
  expect(store.getStatus('browserui')).not.toBe('running');
  expect(store.localEnabled['browserui']).toBeUndefined();
  expect(store.actionMessage).toContain('refused (500)');
});

it('surfaces the backend refusal message instead of claiming success', async () => {
  respond(200, { success: false, message: 'Installation requires a reviewed catalogue release' });
  const store = useExtensionStore();

  await store.toggleExtension('browserui', true);

  expect(store.getStatus('browserui')).not.toBe('running');
  expect(store.actionMessage).toBe('Installation requires a reviewed catalogue release');
});

it('records the preference only after the backend accepts', async () => {
  respond(200, { success: true, message: "Extension 'browserui' enabled" });
  const store = useExtensionStore();

  await store.toggleExtension('browserui', true);

  expect(store.localEnabled['browserui']).toBe(true);
  expect(store.actionMessage).toBe("Extension 'browserui' enabled");
});

it('leaves status unchanged when uCore cannot be reached', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => {
      throw new Error('offline');
    }),
  );
  const store = useExtensionStore();

  await store.toggleExtension('browserui', true);

  expect(store.getStatus('browserui')).not.toBe('running');
  expect(store.actionMessage).toContain('Could not reach uCore');
});

it('has no install or repair action to simulate with', () => {
  const store = useExtensionStore() as unknown as Record<string, unknown>;

  expect(store.installExtension).toBeUndefined();
  expect(store.repairExtension).toBeUndefined();
});

it('never derives running from a persisted enable preference on refresh', async () => {
  respond(200, {
    extensions: [
      { id: 'browserui', enabled: true, is_installed: true, status: 'installed' },
    ],
  });
  const store = useExtensionStore();

  await store.fetchCatalogue();

  expect(store.runtimeCatalogue).toHaveLength(1);
  expect(store.getStatus('browserui')).not.toBe('running');
});
