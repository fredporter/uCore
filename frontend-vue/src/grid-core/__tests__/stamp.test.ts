import { describe, expect, it } from "vitest";
import { createBuffer } from "../buffer";
import { stampBuffer, stampFits } from "../stamp";

const brush = { char: "█", fg: 3, bg: 0 };

describe("glyph stamping", () => {
  it("writes the glyph's own footprint, not one cell", () => {
    const buffer = createBuffer(80, 75);
    const result = stampBuffer(buffer, 10, 10, { w: 2, h: 3 }, brush);
    expect(result).toEqual({ written: 6, clipped: 0 });
    for (let dy = 0; dy < 3; dy++) {
      for (let dx = 0; dx < 2; dx++) {
        expect(buffer[10 + dy][10 + dx]).toMatchObject({ char: "█", fg: 3 });
      }
    }
    // Outside the footprint is untouched.
    expect(buffer[10][12].char).toBe(" ");
    expect(buffer[13][10].char).toBe(" ");
  });

  it("carries the asset id on every cell so the glyph can be picked up again", () => {
    const buffer = createBuffer(80, 75);
    stampBuffer(buffer, 0, 0, { w: 2, h: 2 }, { ...brush, assetId: "glyph-42" } as never);
    expect((buffer[0][0] as unknown as { assetId?: string }).assetId).toBe("glyph-42");
    expect((buffer[1][1] as unknown as { assetId?: string }).assetId).toBe("glyph-42");
  });

  it("clips at the layer edge and counts what it could not draw", () => {
    const buffer = createBuffer(80, 75);
    const result = stampBuffer(buffer, 79, 74, { w: 2, h: 3 }, brush);
    // Only the anchor cell fits in a 2 × 3 footprint at the far corner.
    expect(result).toEqual({ written: 1, clipped: 5 });
    expect(buffer[74][79].char).toBe("█");
  });

  it("reports whether a footprint fits before drawing", () => {
    const buffer = createBuffer(80, 75);
    expect(stampFits(buffer, 78, 72, { w: 2, h: 3 })).toBe(true);
    expect(stampFits(buffer, 79, 72, { w: 2, h: 3 })).toBe(false);
    expect(stampFits(buffer, 0, 75, { w: 1, h: 1 })).toBe(false);
  });
});
