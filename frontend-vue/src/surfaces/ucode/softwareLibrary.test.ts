import { describe, expect, it } from "vitest";
import {
  SOURCE_PREVIEW_LIMIT,
  filterSoftwareTitles,
  previewSource,
  type SoftwareTitle,
} from "./softwareLibrary";

function title(overrides: Partial<SoftwareTitle>): SoftwareTitle {
  return {
    id: "x",
    title: "Untitled",
    summary: "",
    year: 1984,
    platform: "Commodore 64",
    status: "verified",
    treatment: "authentic",
    runtime: "vice",
    entry: "game.d64",
    mediaPolicy: "bundled",
    lensCoverage: "full",
    skins: [],
    controls: [],
    available: true,
    launchable: true,
    ...overrides,
  };
}

const catalogue: SoftwareTitle[] = [
  title({ id: "elite", title: "Elite", summary: "Space trading", platform: "BBC Micro", launchable: true }),
  title({ id: "manic", title: "Manic Miner", platform: "ZX Spectrum", status: "research", launchable: false }),
  title({ id: "granny", title: "Granny's Garden", platform: "BBC Micro", treatment: "adapted", launchable: true }),
];

describe("software library filtering", () => {
  it("returns everything for an empty filter", () => {
    expect(filterSoftwareTitles(catalogue, { search: "", status: "all" })).toHaveLength(3);
  });

  it("treats launchable as a pseudo-status, not a stored one", () => {
    const launchable = filterSoftwareTitles(catalogue, { search: "", status: "launchable" });
    expect(launchable.map((item) => item.id)).toEqual(["elite", "granny"]);
  });

  it("matches a stored status exactly", () => {
    expect(filterSoftwareTitles(catalogue, { search: "", status: "research" }).map((item) => item.id))
      .toEqual(["manic"]);
  });

  it("searches title, summary, platform, treatment and runtime without case", () => {
    const search = (query: string) => filterSoftwareTitles(catalogue, { search: query, status: "all" }).map((item) => item.id);
    expect(search("manic")).toEqual(["manic"]);
    expect(search("SPACE")).toEqual(["elite"]);
    expect(search("spectrum")).toEqual(["manic"]);
    expect(search("adapted")).toEqual(["granny"]);
    expect(search("vice")).toHaveLength(3);
  });

  it("applies the search and the status together", () => {
    expect(filterSoftwareTitles(catalogue, { search: "bbc", status: "launchable" }).map((item) => item.id))
      .toEqual(["elite", "granny"]);
    expect(filterSoftwareTitles(catalogue, { search: "bbc", status: "research" })).toEqual([]);
  });
});

describe("source preview", () => {
  it("leaves short text alone", () => {
    expect(previewSource("10 PRINT")).toBe("10 PRINT");
  });

  it("clamps long text and says it did", () => {
    const long = "x".repeat(SOURCE_PREVIEW_LIMIT + 10);
    const preview = previewSource(long);
    expect(preview.startsWith("x".repeat(SOURCE_PREVIEW_LIMIT))).toBe(true);
    expect(preview.endsWith("… preview truncated")).toBe(true);
    expect(preview.length).toBe(SOURCE_PREVIEW_LIMIT + "\n… preview truncated".length);
  });
});
