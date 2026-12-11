import { UCORE_BASE } from "./base";

const WORKSPACES = `${UCORE_BASE}/api/system/social/workspaces`;

export interface SocialFeedSettings {
  title: string;
  description: string;
  language: string;
  tags: string[];
  cta: { label: string; url: string };
}

export interface SocialCapabilities {
  cogsend: { owner: string; rest: boolean; mcp: boolean; endpoint: string; secret: string | null };
  media_library: { owner: string; remote: boolean; local_sync: boolean; secret: string | null };
  feed: { owner: string; indexed: boolean; secret: string | null };
  scheduling: { owner: string; ready: boolean; secret: string | null };
}

export interface SocialWorkspace {
  name: string;
  account_id: string;
  worker: string;
  url: string;
  profile: string;
  has_key: boolean;
  has_api_key: boolean;
  vault: string;
  feed: SocialFeedSettings;
  feed_url: string;
  capabilities?: SocialCapabilities;
}

export interface SocialMediaItem {
  id: string;
  title: string;
  source: "cogsend" | "local";
  mime: string;
  size: number;
  width?: number;
  height?: number;
  alt_text?: string;
  preview_url?: string;
  path?: string;
  area?: string;
  sha256?: string;
  r2_key?: string;
  storage_key?: string;
  last_used_at?: string;
  synced: boolean;
}

export type SocialSetupKind = "workspace" | "media";

export interface SocialReadiness {
  workspace: boolean;
  feedTitle: boolean;
  feedDescription: boolean;
  encryptionKey: boolean;
  apiKey: boolean;
  vault: boolean;
  url: boolean;
  /** Required items still missing for the requested story. */
  remaining: number;
  complete: boolean;
}

/**
 * The single readiness model for every workspace. Dashboard, Settings and
 * the Setup Story all read from here so fredporter and fitzroysttheatre
 * behave identically.
 */
export function socialReadiness(
  workspace: SocialWorkspace,
  kind: SocialSetupKind = "workspace",
): SocialReadiness {
  const checks = {
    workspace: Boolean(workspace.name && workspace.worker && workspace.account_id),
    feedTitle: Boolean(workspace.feed.title.trim()),
    feedDescription: Boolean(workspace.feed.description.trim()),
    encryptionKey: workspace.has_key,
    apiKey: workspace.has_api_key,
    vault: Boolean(workspace.vault.trim()),
    url: Boolean(workspace.url.trim()),
  };
  const required =
    kind === "media"
      ? [checks.apiKey, checks.vault, checks.url]
      : [checks.workspace, checks.feedTitle, checks.feedDescription, checks.encryptionKey, checks.url];
  const remaining = required.filter((value) => !value).length;
  return { ...checks, remaining, complete: remaining === 0 };
}

export interface SocialFeedItem {
  id: string;
  path: string;
  title: string;
  meta_description: string;
  tags: string[];
  cta: { label: string; url: string };
  status: "draft" | "ready" | "scheduled" | "published";
  body: string;
  media: string[];
}

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error((await response.text()).slice(0, 500));
  return response.json();
}

export async function listSocialWorkspaces(): Promise<SocialWorkspace[]> {
  const report = await request<{ workspaces: SocialWorkspace[] }>(WORKSPACES);
  return report.workspaces;
}

export async function getSocialMedia(name: string): Promise<{
  items: SocialMediaItem[];
  warning: string;
}> {
  return request(`${WORKSPACES}/${encodeURIComponent(name)}/media`);
}

export async function getSocialFeed(name: string): Promise<{
  workspace: SocialWorkspace;
  feed: SocialFeedSettings;
  items: SocialFeedItem[];
}> {
  return request(`${WORKSPACES}/${encodeURIComponent(name)}/feed`);
}

export interface SocialConnection {
  id: string;
  platform?: string;
  handle?: string;
  status?: string;
}

export async function getSocialConnections(name: string): Promise<SocialConnection[]> {
  const report = await request<{ connections?: SocialConnection[] }>(
    `${WORKSPACES}/${encodeURIComponent(name)}/connections`,
  );
  return report.connections || [];
}

export async function queueCogsendSchedule(body: {
  workspace: string;
  feed_id: string;
  run_at: string;
  connection_ids: string[];
  task_id?: string;
}): Promise<{ id: string }> {
  return request(`${UCORE_BASE}/api/snacks/cogsend`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ snack: "cogsend.schedule", ...body }),
  });
}

export async function socialAction<T = SocialWorkspace>(
  name: string,
  action: string,
  body: Record<string, unknown> = {},
): Promise<T> {
  return request(`${WORKSPACES}/${encodeURIComponent(name)}/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
