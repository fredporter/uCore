// @vitest-environment jsdom
import { beforeEach, expect, it } from 'vitest';
import { router } from './index';

beforeEach(async () => {
  await router.replace('/');
});

it('sends a legacy provider entry to the workspace that owns the provider', async () => {
  await router.replace('/system?tab=apps&workspace=google');
  expect(router.currentRoute.value.path).toBe('/google');
  expect(router.currentRoute.value.query.tab).toBe('connections');

  await router.replace('/system?tab=connections&workspace=linux');
  expect(router.currentRoute.value.path).toBe('/linux');
});

// N01 §3.3 — memory-router half of the legacy matrix: the real router guard,
// not just the pure helper. Provider entries must never land on /vault.
it.each(['google', 'apple', 'linux'] as const)(
  'sends workspace=%s entries to /%s, never /vault',
  async (provider) => {
    await router.replace(`/system?tab=apps&workspace=${provider}&collection=tasks&record=record-7`);
    expect(router.currentRoute.value.path).toBe(`/${provider}`);
    expect(router.currentRoute.value.path).not.toBe('/vault');
    expect(router.currentRoute.value.query).toMatchObject({ collection: 'tasks', record: 'record-7' });
  },
);

it.each(['local', 'vault'] as const)(
  'sends workspace=%s entries to /vault with full context preserved',
  async (workspace) => {
    await router.replace(`/system?tab=connections&workspace=${workspace}&collection=mail&account=account-2&record=record-7`);
    expect(router.currentRoute.value.path).toBe('/vault');
    expect(router.currentRoute.value.query).toMatchObject({
      collection: 'mail', account: 'account-2', record: 'record-7',
    });
  },
);

it('leaves a bare connections entry on /system', async () => {
  await router.replace('/system?tab=connections');
  expect(router.currentRoute.value.path).toBe('/system');
});

it('keeps local and account links on Vault with their context', async () => {
  await router.replace('/system?tab=apps&workspace=local&collection=mail&record=record-7');
  expect(router.currentRoute.value.path).toBe('/vault');
  expect(router.currentRoute.value.query).toMatchObject({ collection: 'mail', record: 'record-7' });
});

it('resolves the Google studio aliases onto the AI Studio tab', async () => {
  await router.replace('/google-studio');
  expect(router.currentRoute.value.path).toBe('/google');
  expect(router.currentRoute.value.query.tab).toBe('studio');

  await router.replace('/google/studio');
  expect(router.currentRoute.value.path).toBe('/google');
  expect(router.currentRoute.value.query.tab).toBe('studio');

  await router.replace('/apple');
  expect(router.currentRoute.value.name).toBe('apple');
  expect(router.currentRoute.value.meta.title).toBe('Apple Workspace');
});
