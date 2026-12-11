/**
 * @module utils/editorActions
 * @description Shared, testable editor document actions used by both
 * EditorPanel (toolbar) and ResearchPanel so the two entry points cannot
 * diverge: copy-to-Binder payload, Archive folder resolution, the single
 * research-synthesis destination, and recursive research-file collection.
 */
import { SNACKBAR_BASE } from "../api/base";
import type { FileNode } from "../stores/workspace";
import { parseDocument } from "./frontmatterParser";

/** Folder a document is moved into by the toolbar Archive action. */
export const ARCHIVE_FOLDER = "/Archive";
/** Fixed fallback synthesis folder when no file is selected. */
export const RESEARCH_SYNTHESIS_FOLDER = "/research";

export interface CopyToBinderResult {
  ok: boolean;
  message: string;
}

/**
 * POST the serialized document to the Binder endpoint, mirroring the payload
 * ResearchPanel has always sent ({ title, content, source }).
 */
export async function copyDocumentToBinder(
  title: string,
  content: string,
  fetchFn: typeof fetch = fetch,
): Promise<CopyToBinderResult> {
  try {
    const res = await fetchFn(`${SNACKBAR_BASE}/api/editor/save-to-binder`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, content, source: "markdown-editor" }),
      signal: AbortSignal.timeout(10000),
    });
    return res.ok
      ? { ok: true, message: `"${title}" saved to Binder` }
      : { ok: false, message: "Failed to save to Binder" };
  } catch {
    return { ok: false, message: "Backend unavailable" };
  }
}

/** Parent folder of an Archive target; null when already archived or rootless. */
export function archiveFolderForPath(path: string | null | undefined): string | null {
  if (!path || path === "/") return null;
  const parent = path.slice(0, path.lastIndexOf("/")) || "/";
  return parent === ARCHIVE_FOLDER ? null : ARCHIVE_FOLDER;
}

/**
 * Single synthesis destination (Q7): the selected file's folder, falling
 * back to /research when nothing is selected. Both EditorPanel and
 * ResearchPanel must use this so combine lands in one place.
 */
export function synthesisFolderForSelection(selectedPath: string | null | undefined): string {
  if (!selectedPath) return RESEARCH_SYNTHESIS_FOLDER;
  return selectedPath.slice(0, selectedPath.lastIndexOf("/")) || "/";
}

/** Recursively collect workspace files whose frontmatter is `type: research`. */
export function collectResearchFiles(nodes: FileNode[]): FileNode[] {
  const result: FileNode[] = [];
  const visit = (items: FileNode[]) => {
    for (const node of items) {
      if (
        node.type === "file" &&
        parseDocument(node.content ?? "").frontmatter.type === "research"
      ) {
        result.push(node);
      }
      if (node.children?.length) visit(node.children);
    }
  };
  visit(nodes);
  return result;
}
