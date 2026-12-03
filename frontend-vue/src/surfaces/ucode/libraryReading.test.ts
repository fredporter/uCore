import { describe, expect, it } from "vitest";
import {
  buildLibraryReadingQueue,
  buildLibraryReadingReferences,
} from "./libraryReading";
import type { SoftwareTitleDetail } from "./softwareLibrary";

const detail: SoftwareTitleDetail = {
  format: "ucode-library-title/1",
  title: {
    id: "basic-lab",
    title: "BBC BASIC Lab",
    summary: "A learning capsule.",
    year: 2026,
    platform: "uCode / BBC BASIC",
    status: "verified",
    treatment: "authentic",
    runtime: "bbc-console",
    entry: "programs/basic-lab/src/basic_lab.bbc",
    mediaPolicy: "catalogue-owned",
    lensCoverage: "input-aware",
    skins: [],
    controls: [],
    available: true,
    launchable: true,
  },
  source: {
    path: "programs/basic-lab/src/basic_lab.bbc",
    available: true,
    text: '10 PRINT "HELLO"\n20 END',
  },
  learning: [
    {
      path: "programs/basic-lab/notes/README.md",
      available: true,
      text: "# Notes\n\nRead me.",
    },
  ],
  evidence: { edition: "1.0", engine: "bbc-console", licence: "MIT", entrySha256: "abc" },
  media: { policy: "catalogue-owned", state: "ready" },
};

describe("library reading queue", () => {
  it("orders learning notes, source and evidence", () => {
    const queue = buildLibraryReadingQueue(detail);
    expect(queue.map((document) => document.key)).toEqual([
      "programs/basic-lab/notes/README.md",
      "programs/basic-lab/src/basic_lab.bbc",
      "compatibility-evidence",
    ]);
    expect(queue[0].format).toBe("prose");
    expect(queue[1]).toMatchObject({ format: "code", language: "basic" });
    expect(queue[2].content).toContain('"entrySha256": "abc"');
  });

  it("still offers source for a title without learning notes", () => {
    const queue = buildLibraryReadingQueue({
      ...detail,
      learning: [],
      evidence: null,
    });
    expect(queue).toHaveLength(1);
    expect(queue[0].title).toBe("BBC BASIC Lab · Source");
  });

  it("returns no queue without a title record", () => {
    expect(buildLibraryReadingQueue(null)).toEqual([]);
  });

  it("maps queue references for the drawer controls", () => {
    const references = buildLibraryReadingReferences(buildLibraryReadingQueue(detail));
    expect(references[1]).toMatchObject({
      title: "BBC BASIC Lab · Source",
      source: "ucode-library",
      path: "programs/basic-lab/src/basic_lab.bbc",
    });
  });
});
