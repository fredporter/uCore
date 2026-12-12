import { expect, it } from 'vitest';
import {
  normaliseSystemQuery,
  workspaceForProvider,
  workspacePath,
  workspaceTab,
  workspaceTabs,
} from './workspaceRoutes';

it('gives each provider its own workspace and tabs', () => {
  expect(workspacePath('google')).toBe('/google');
  expect(workspacePath('apple')).toBe('/apple');
  expect(workspaceForProvider('linux')).toBe('linux');
  expect(workspaceForProvider('vault')).toBeNull();
  expect(workspaceForProvider(undefined)).toBeNull();
  expect(workspaceTabs('google')).toEqual(['collections', 'connections', 'studio']);
  expect(workspaceTabs('apple')).toEqual(['collections', 'connections']);
});

it('never resolves an unknown tab to an AI surface', () => {
  expect(workspaceTab('google', 'studio')).toBe('studio');
  expect(workspaceTab('apple', 'studio')).toBe('collections');
  expect(workspaceTab('linux', 'connections')).toBe('connections');
  expect(workspaceTab('google', undefined)).toBe('collections');
});

it('routes a legacy workspace entry to the provider route that owns it', () => {
  expect(normaliseSystemQuery({ tab: 'apps', workspace: 'google' })).toEqual({
    path: '/google',
    query: { tab: 'connections' },
  });
  expect(normaliseSystemQuery({ tab: 'apps', workspace: 'apple' })).toEqual({
    path: '/apple',
    query: { tab: 'connections' },
  });
  expect(normaliseSystemQuery({ tab: 'connections', workspace: 'linux' })).toEqual({
    path: '/linux',
    query: { tab: 'connections' },
  });
  expect(
    normaliseSystemQuery({ tab: 'apps', workspace: 'google', account: 'google-fixture', collection: 'contacts' }),
  ).toEqual({
    path: '/google',
    query: { account: 'google-fixture', collection: 'contacts', tab: 'collections' },
  });
});

it('keeps local and account context on Vault rather than a provider workspace', () => {
  expect(normaliseSystemQuery({ tab: 'apps', workspace: 'local' })).toEqual({
    path: '/vault',
    query: {},
  });
  expect(normaliseSystemQuery({ tab: 'apps', workspace: 'vault', collection: 'mail' })).toEqual({
    path: '/vault',
    query: { collection: 'mail' },
  });
  expect(normaliseSystemQuery({ tab: 'connections', record: 'record-7' })).toEqual({
    path: '/vault',
    query: { record: 'record-7' },
  });
});

// N01 §3.3 — full legacy link matrix. A provider entry must never land on
// /vault; local/vault entries keep account/record/collection context there.
it.each([
  ['local', 'apps'], ['local', 'connections'],
  ['vault', 'apps'], ['vault', 'connections'],
] as const)('workspace=%s tab=%s lands on /vault with full context preserved', (workspace, tab) => {
  expect(normaliseSystemQuery({
    tab, workspace, account: 'account-2', record: 'record-7', collection: 'mail',
  })).toEqual({
    path: '/vault',
    query: { account: 'account-2', record: 'record-7', collection: 'mail' },
  });
});

it.each([
  ['google', 'apps', 'collections'], ['google', 'connections', 'collections'],
  ['apple', 'apps', 'collections'], ['apple', 'connections', 'collections'],
  ['linux', 'apps', 'collections'], ['linux', 'connections', 'collections'],
] as const)('workspace=%s tab=%s lands on its own workspace, never /vault', (provider, tab, landingTab) => {
  const result = normaliseSystemQuery({
    tab, workspace: provider, account: 'account-2', record: 'record-7', collection: 'mail',
  });
  expect(result?.path).toBe(`/${provider}`);
  expect(result?.path).not.toBe('/vault');
  expect(result).toEqual({
    path: `/${provider}`,
    query: { account: 'account-2', record: 'record-7', collection: 'mail', tab: landingTab },
  });
});

it('resolves a provider connections entry without browsing context to the connections tab', () => {
  expect(normaliseSystemQuery({ tab: 'connections', workspace: 'google' })).toEqual({
    path: '/google', query: { tab: 'connections' },
  });
  expect(normaliseSystemQuery({ tab: 'apps', workspace: 'linux' })).toEqual({
    path: '/linux', query: { tab: 'connections' },
  });
});

it.each(['google', 'apple', 'linux'] as const)(
  'provider entry workspace=%s never lands on /vault with collection context',
  (provider) => {
    expect(normaliseSystemQuery({ tab: 'apps', workspace: provider, collection: 'tasks' })?.path)
      .not.toBe('/vault');
  },
);

it('leaves an ordinary connections entry where it is', () => {
  expect(normaliseSystemQuery({ tab: 'connections' })).toBeNull();
  expect(normaliseSystemQuery({ tab: 'preferences' })).toBeNull();
  expect(normaliseSystemQuery({ tab: 'apps' })).toEqual({
    path: '/system',
    query: { tab: 'connections' },
  });
});
