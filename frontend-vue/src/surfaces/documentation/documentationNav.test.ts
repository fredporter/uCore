import { describe, expect, it } from "vitest";
import {
  buildDocumentationGroups,
  countDocuments,
  extractDocumentOutline,
  findDocument,
  resolveRelativeDocPath,
  type DocumentationTreeItem,
} from "./documentationNav";

const doc = (name: string, path: string, source = "ucore-docs"): DocumentationTreeItem => ({
  name,
  path,
  source,
  is_dir: false,
});

const folder = (
  name: string,
  source: string,
  children: DocumentationTreeItem[],
  path = "",
): DocumentationTreeItem => ({ name, path, source, is_dir: true, children });

const vaults = [
  {
    id: "public",
    source: "public",
    items: [
      folder("Global Knowledge", "public", [doc("README.md", "global-knowledge/README.md", "public")], "global-knowledge"),
      folder("uDOS Documentation", "public", [
        folder("uCore", "ucore-docs", [
          folder("Guides", "ucore-docs", [doc("QUICKSTART.md", "Guides/QUICKSTART.md")]),
          doc("README.md", "README.md"),
        ]),
        folder("uCode", "ucode-docs", [
          folder("Manual", "ucode-docs", [doc("01-first-steps.md", "Manual/01-first-steps.md", "ucode-docs")]),
        ]),
      ]),
    ],
  },
];

describe("documentation navigation", () => {
  it("counts documents through folders", () => {
    expect(countDocuments(vaults[0].items)).toBe(4);
  });

  it("builds repository groups from the public documentation folder", () => {
    const groups = buildDocumentationGroups(vaults);
    expect(groups.map((group) => group.name)).toEqual(["uCore", "uCode"]);
    expect(groups[0].documentCount).toBe(2);
    expect(groups[1].documentCount).toBe(1);
    expect(groups[0].items[0].name).toBe("Guides");
  });

  it("finds a document by source and path", () => {
    const groups = buildDocumentationGroups(vaults);
    expect(findDocument(groups, "ucode-docs", "Manual/01-first-steps.md")?.name)
      .toBe("01-first-steps.md");
    expect(findDocument(groups, "ucode-docs", "missing.md")).toBeNull();
  });

  it("resolves relative Markdown links safely", () => {
    expect(resolveRelativeDocPath("uCode/Manual/01-first-steps.md", "../02-control-flow.md"))
      .toBe("uCode/02-control-flow.md");
    expect(resolveRelativeDocPath("uCode/Manual/01-first-steps.md", "./02.md"))
      .toBe("uCode/Manual/02.md");
    expect(resolveRelativeDocPath("uCode/Manual/01.md", "/etc/passwd")).toBeNull();
    expect(resolveRelativeDocPath("uCode/Manual/01.md", "https://example.org/a.md")).toBeNull();
    expect(resolveRelativeDocPath("uCode/Manual/01.md", "../../../outside.md")).toBeNull();
    expect(resolveRelativeDocPath("uCode/Manual/01.md", "a%2Fb.md")).toBeNull();
  });

  it("extracts the heading order DocumentArticle uses for ids", () => {
    const outline = extractDocumentOutline("---\ntitle: Guide\n---\n# Guide\n## Next\n### Detail\n");
    expect(outline).toEqual([
      { id: "reading-section-0", text: "Guide", level: 1 },
      { id: "reading-section-1", text: "Next", level: 2 },
      { id: "reading-section-2", text: "Detail", level: 3 },
    ]);
  });
});
