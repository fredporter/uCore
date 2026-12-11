import { describe, expect, it, vi } from "vitest";
import {
  archiveFolderForPath,
  collectResearchFiles,
  copyDocumentToBinder,
  synthesisFolderForSelection,
} from "./editorActions";
import type { FileNode } from "../stores/workspace";

function file(name: string, path: string, content = ""): FileNode {
  return { id: path, name, type: "file", path, content };
}

describe("editorActions", () => {
  it("posts the serialized document to the Binder endpoint", async () => {
    const fetchFn = vi.fn(async () => ({ ok: true }) as Response);
    const result = await copyDocumentToBinder(
      "notes.md",
      "---\ntitle: Notes\n---\n\nBody",
      fetchFn as typeof fetch,
    );
    expect(result).toEqual({ ok: true, message: '"notes.md" saved to Binder' });
    const [url, init] = (fetchFn.mock.calls as unknown as Array<[string, RequestInit]>)[0];
    expect(String(url)).toContain("/api/editor/save-to-binder");
    expect(JSON.parse(String(init.body))).toEqual({
      title: "notes.md",
      content: "---\ntitle: Notes\n---\n\nBody",
      source: "markdown-editor",
    });
  });

  it("reports failure instead of throwing when Binder is unavailable", async () => {
    const fetchFn = vi.fn(async () => { throw new Error("offline"); });
    await expect(
      copyDocumentToBinder("a.md", "body", fetchFn as typeof fetch),
    ).resolves.toEqual({ ok: false, message: "Backend unavailable" });
  });

  it("resolves the Archive folder and refuses double-archiving", () => {
    expect(archiveFolderForPath("/Notes/today.md")).toBe("/Archive");
    expect(archiveFolderForPath("/Archive/today.md")).toBeNull();
    expect(archiveFolderForPath(null)).toBeNull();
    expect(archiveFolderForPath("/")).toBeNull();
  });

  it("uses the selected file's folder as the single synthesis destination", () => {
    expect(synthesisFolderForSelection("/Notes/current.md")).toBe("/Notes");
    expect(synthesisFolderForSelection("/current.md")).toBe("/");
    expect(synthesisFolderForSelection(null)).toBe("/research");
    expect(synthesisFolderForSelection(undefined)).toBe("/research");
  });

  it("finds research docs at any tree depth", () => {
    const tree: FileNode[] = [
      {
        id: "/research", name: "research", type: "folder", path: "/research",
        children: [
          {
            id: "/research/deep", name: "deep", type: "folder", path: "/research/deep",
            children: [
              file("nested.md", "/research/deep/nested.md", "---\ntype: research\n---\n\n# Nested"),
              file("plain.md", "/research/deep/plain.md", "# Plain"),
            ],
          },
          file("top.md", "/research/top.md", "---\ntype: research\n---\n\n# Top"),
        ],
      },
    ];
    expect(collectResearchFiles(tree).map((n) => n.name)).toEqual(["nested.md", "top.md"]);
  });
});
