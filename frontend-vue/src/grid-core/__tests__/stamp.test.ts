import { describe, expect, it } from "vitest";
import { createBuffer } from "@udos/gridcore/buffer/cell";
import { intersectingStamps, stampBuffer, stampFits } from "../stamp";

const brush = { char: "█", fg: 3, bg: 0, assetId: "glyph-42" };

describe("glyph stamping", () => {
  it("stores one glyph that can be picked up from any cell it covers", () => {
    const buffer = createBuffer(80, 75);
    stampBuffer(buffer, 10, 10, { w: 2, h: 3 }, brush);
    expect(buffer[10][10]).toEqual({ ...brush, span: { w: 2, h: 3 } });
    expect(buffer[12][11].char).toBe(" ");
    expect(intersectingStamps(buffer, 11, 12, { w: 1, h: 1 })).toMatchObject([
      { x: 10, y: 10, cell: brush },
    ]);
    expect(intersectingStamps(buffer, 12, 12, { w: 1, h: 1 })).toEqual([]);
  });

  it("replaces the entire previous glyph when a covered cell is edited", () => {
    const buffer = createBuffer(80, 75);
    stampBuffer(buffer, 10, 10, { w: 2, h: 3 }, brush);
    stampBuffer(buffer, 11, 12, { w: 3, h: 2 }, { ...brush, char: "A" });
    expect(buffer[10][10].char).toBe(" ");
    expect(buffer[12][11]).toMatchObject({ char: "A", span: { w: 3, h: 2 } });
  });

  it("clips the footprint at the layer edge", () => {
    const buffer = createBuffer(80, 75);
    stampBuffer(buffer, 78, 74, { w: 3, h: 2 }, brush);
    expect(buffer[74][78]).toEqual({ ...brush, span: { w: 2, h: 1 } });
  });

  it("reports whether a footprint fits before drawing", () => {
    const buffer = createBuffer(80, 75);
    expect(stampFits(buffer, 78, 72, { w: 2, h: 3 })).toBe(true);
    expect(stampFits(buffer, 79, 72, { w: 2, h: 3 })).toBe(false);
    expect(stampFits(buffer, 0, 75, { w: 1, h: 1 })).toBe(false);
  });
});
