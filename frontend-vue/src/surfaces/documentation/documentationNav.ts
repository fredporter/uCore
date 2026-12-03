/**
 * Documentation navigation helpers.
 *
 * The documentation tree arrives from `GET /api/docs/wiki/tree`. These helpers
 * turn it into groups a sidebar can render and resolve links without mounting a
 * Vue component, which keeps the behaviour testable on its own.
 */

export interface DocumentationTreeItem {
  name: string;
  title?: string;
  path: string;
  source: string;
  is_dir: boolean;
  children?: DocumentationTreeItem[];
}

export interface DocumentationVault {
  id?: string;
  source: string;
  items: DocumentationTreeItem[];
}

export interface DocumentationGroup {
  id: string;
  name: string;
  source: string;
  items: DocumentationTreeItem[];
  documentCount: number;
}

export interface DocumentationSelection {
  source: string;
  path: string;
  title: string;
}

export interface DocumentationOutlineItem {
  id: string;
  text: string;
  level: number;
}

/** One canon topic rendered by the Knowledge index page. */
export interface KnowledgeTopicView {
  name: string;
  path: string;
  count: number;
  overviewPath?: string;
}

/** One document rendered by the Knowledge index page. */
export interface KnowledgeDocumentView {
  name: string;
  title?: string;
  path: string;
  source: string;
}

/** Deep document counts for the three knowledge layers. */
export interface KnowledgeLayerCounts {
  personal: number;
  shared: number;
  public: number;
}

/** The tree groups every repository's docs under this folder. */
export const DOCUMENTATION_ROOT_NAME = "uDOS Documentation";

/** Count Markdown documents below a tree node. */
export function countDocuments(items: readonly DocumentationTreeItem[]): number {
  return items.reduce(
    (total, item) => total + (item.is_dir ? countDocuments(item.children ?? []) : 1),
    0,
  );
}

/** Flatten every document below a tree node, depth first. */
export function flattenDocuments(
  items: readonly DocumentationTreeItem[],
): DocumentationTreeItem[] {
  return items.flatMap((item) =>
    item.is_dir ? flattenDocuments(item.children ?? []) : [item],
  );
}

/**
 * Build the four repository groups shown in the Documentation sidebar.
 * The public vault is the only source for this grouping.
 */
export function buildDocumentationGroups(
  vaults: readonly DocumentationVault[],
): DocumentationGroup[] {
  const publicVault =
    vaults.find((vault) => vault.id === "public") ??
    vaults.find((vault) => vault.source === "public");
  const root = publicVault?.items.find(
    (item) => item.is_dir && item.name === DOCUMENTATION_ROOT_NAME,
  );
  if (!root) return [];
  return (root.children ?? [])
    .filter((item) => item.is_dir)
    .map((item) => {
      const items = item.children ?? [];
      return {
        id: item.source || item.name,
        name: item.name,
        source: item.source,
        items,
        documentCount: countDocuments(items),
      };
    });
}

/** Find one document by source and path. */
export function findDocument(
  groups: readonly DocumentationGroup[],
  source: string,
  path: string,
): DocumentationTreeItem | null {
  for (const group of groups) {
    const match = flattenDocuments(group.items).find(
      (item) => item.source === source && item.path === path,
    );
    if (match) return match;
  }
  return null;
}

/**
 * Resolve a relative Markdown link against the open document.
 * Rejects absolute, scheme-bearing, traversing and encoded-separator paths.
 */
export function resolveRelativeDocPath(
  basePath: string,
  href: string,
): string | null {
  if (!/^(?:[^:/?#\\]+\/)*[^:/?#\\]+\.md$/i.test(href)) return null;
  const parts = basePath.split("/").slice(0, -1);
  try {
    for (const encoded of href.split("/")) {
      const part = decodeURIComponent(encoded);
      if (part.includes("/") || part.includes("\\") || part.includes("\u0000")) return null;
      if (part === ".") continue;
      if (part === "..") {
        if (!parts.length) return null;
        parts.pop();
      } else {
        parts.push(part);
      }
    }
  } catch {
    return null;
  }
  return parts.join("/");
}

/**
 * Extract the same heading order `DocumentArticle` assigns ids to, so an
 * "On this page" rail can scroll an already rendered document.
 */
export function extractDocumentOutline(markdown: string): DocumentationOutlineItem[] {
  const body = markdown
    .replace(/^\uFEFF/, "")
    .replace(/^---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/, "");
  return [...body.matchAll(/^(#{1,3})\s+(.+)$/gm)].map((match, index) => ({
    id: `reading-section-${index}`,
    level: match[1].length,
    text: match[2].trim().replace(/[#*_`]/g, ""),
  }));
}

/** A stable key for de-duplicating nav selections. */
export function documentKey(source: string, path: string): string {
  return `${source}:${path}`;
}
