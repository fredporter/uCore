/**
 * Provider workspaces own one path each, so a Google, Apple or Linux entry can
 * never be mistaken for another provider's connections.
 *
 * These helpers are pure on purpose: the router guard, the workspace surface and
 * the tests share one definition of which workspaces exist and which tabs they
 * offer. Kernels and adapters are unchanged by any of it.
 */
export type WorkspaceProvider = 'google' | 'apple' | 'linux';
export type WorkspaceTab = 'collections' | 'connections' | 'studio';

export const WORKSPACE_PROVIDERS: readonly WorkspaceProvider[] = ['google', 'apple', 'linux'];

/** A workspace's own path. Legacy `?workspace=` values never reach these. */
export function workspaceForProvider(value: unknown): WorkspaceProvider | null {
  return typeof value === 'string' && (WORKSPACE_PROVIDERS as readonly string[]).includes(value)
    ? (value as WorkspaceProvider)
    : null;
}

export function workspacePath(provider: WorkspaceProvider): string {
  return `/${provider}`;
}

/** Only Google carries an AI surface today; Apple and Linux have no AI Studio tab. */
export function workspaceTabs(provider: WorkspaceProvider): WorkspaceTab[] {
  return provider === 'google'
    ? ['collections', 'connections', 'studio']
    : ['collections', 'connections'];
}

/** Unknown or unavailable tabs fall back to collections, never to an AI surface. */
export function workspaceTab(provider: WorkspaceProvider, value: unknown): WorkspaceTab {
  const tab = String(value ?? '');
  return (workspaceTabs(provider) as string[]).includes(tab) ? (tab as WorkspaceTab) : 'collections';
}

export interface WorkspaceRedirect {
  path: string;
  query: Record<string, string | string[]>;
}

/** Query context that must survive a redirect: collection, account and record. */
function carriedQuery(query: Record<string, unknown>): Record<string, string | string[]> {
  const carried: Record<string, string | string[]> = {};
  for (const [key, value] of Object.entries(query)) {
    if (key === 'tab' || key === 'workspace') continue;
    if (typeof value === 'string') carried[key] = value;
    else if (Array.isArray(value)) {
      carried[key] = value.filter((item): item is string => typeof item === 'string');
    }
  }
  return carried;
}

/**
 * Normalise the legacy `/system?tab=apps` and `tab=connections` entries.
 *
 * Returns the redirect target, or `null` when the route already points where it
 * should. A provider workspace takes precedence over the Vault redirect so an
 * account-qualified link keeps its workspace; a link without a provider keeps
 * its collection/record/account context on Vault.
 */
export function normaliseSystemQuery(query: Record<string, unknown>): WorkspaceRedirect | null {
  const tab = typeof query.tab === 'string' ? query.tab : '';
  if (tab !== 'apps' && tab !== 'connections') return null;

  const carried = carriedQuery(query);
  const provider = workspaceForProvider(query.workspace);
  if (provider) {
    const browsing = Boolean(carried.collection || carried.account || carried.record);
    return {
      path: workspacePath(provider),
      query: { ...carried, tab: browsing ? 'collections' : 'connections' },
    };
  }

  if (
    query.workspace === 'vault' ||
    query.workspace === 'local' ||
    carried.collection ||
    carried.account ||
    carried.record
  ) {
    return { path: '/vault', query: carried };
  }

  if (tab === 'connections') return null;

  const passthrough: Record<string, string | string[]> = { ...carried };
  if (typeof query.workspace === 'string') passthrough.workspace = query.workspace;
  return { path: '/system', query: { ...passthrough, tab: 'connections' } };
}
