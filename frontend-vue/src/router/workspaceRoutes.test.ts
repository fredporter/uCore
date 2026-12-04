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

it('leaves an ordinary connections entry where it is', () => {
  expect(normaliseSystemQuery({ tab: 'connections' })).toBeNull();
  expect(normaliseSystemQuery({ tab: 'preferences' })).toBeNull();
  expect(normaliseSystemQuery({ tab: 'apps' })).toEqual({
    path: '/system',
    query: { tab: 'connections' },
  });
});
