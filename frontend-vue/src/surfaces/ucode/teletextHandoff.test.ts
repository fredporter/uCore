import { describe, expect, it } from "vitest";
import {
  CELL_DOTS,
  dominantColour,
  describeHandoff,
  draftFromEdit,
  draftProblem,
  handoffFromCell,
  maskFromPixels,
  maskOf,
  maskRows,
  maskToPixels,
  type TeletextHandoff,
} from "./teletextHandoff";
import type { GridLayer } from "./teletextGeneration";

/** A layer with a full cell and a partial one, both mosaic; plus a text cell. */
const layer: GridLayer = {
  id: "scene",
  cells: [
    { x: 4, y: 9, cell: { char: "█", fg: 6, bg: 0, mosaic: true } },
    { x: 5, y: 9, cell: { char: "🬂", fg: 3, bg: 0, mosaic: true } },
    { x: 6, y: 9, cell: { char: "A", fg: 7, bg: 0, mosaic: false } },
  ],
};

describe("teletext handoff", () => {
  it("carries six dots per cell", () => {
    expect(CELL_DOTS).toBe(6);
    expect(maskOf(layer.cells[0].cell)).toBe(0x3f);
  });

  it("refuses a text cell instead of handing over a blank motif", () => {
    expect(handoffFromCell(301, layer, 6, 9)).toBeNull();
    expect(handoffFromCell(301, layer, 20, 20)).toBeNull();
  });

  it("hands over the selected cell with its page, layer, position and palette", () => {
    const handoff = handoffFromCell(301, layer, 5, 9);
    expect(handoff).not.toBeNull();
    expect(handoff).toMatchObject({
      page: 301,
      layer: "scene",
      origin: { x: 5, y: 9 },
      palette: [3, 6],
      cell: { x: 5, y: 9, fg: 3 },
    });
    // The partial cell is not the full mask.
    expect(handoff!.cell.mask).not.toBe(0x3f);
    expect(handoff!.cell.mask).toBeGreaterThan(0);
  });

  it("reads a mask as three rows of two", () => {
    expect(maskRows(0b000000)).toEqual(["..", "..", ".."]);
    expect(maskRows(0b111111)).toEqual(["##", "##", "##"]);
    // Bit order is y * 2 + x, so bit 0 is top-left and bit 5 is bottom-right.
    expect(maskRows(0b100001)).toEqual(["#.", "..", ".#"]);
  });

  it("describes a handoff without inventing detail", () => {
    const handoff = handoffFromCell(301, layer, 4, 9)!;
    expect(describeHandoff(handoff)).toBe("P301 · scene · cell (4, 9) · 2×3 dots · colours 3/6");
  });

  it("round-trips a motif exactly when the buffer is one pixel per dot", () => {
    for (const mask of [0b100000, 0b010101, 0b111111, 0b100001]) {
      const pixels = maskToPixels(mask, 4, 2, 3);
      expect(pixels).toHaveLength(6);
      expect(maskFromPixels(pixels, 2, 3)).toBe(mask);
    }
  });

  it("round-trips a motif through a scaled editor buffer", () => {
    const handoff = handoffFromCell(301, layer, 5, 9)!;
    const pixels = maskToPixels(handoff.cell.mask, handoff.cell.fg, 24, 24);
    expect(pixels).toHaveLength(576);
    expect(new Set(pixels.filter(Boolean))).toEqual(new Set([handoff.cell.fg]));
    expect(maskFromPixels(pixels, 24, 24)).toBe(handoff.cell.mask);
  });

  it("keeps the colour a motif was redrawn in", () => {
    const handoff = handoffFromCell(301, layer, 4, 9)!;
    const redrawn = maskToPixels(0b000111, 2, 24, 24);
    expect(dominantColour(redrawn, handoff.cell.fg)).toBe(2);
    // An empty buffer keeps the handoff's colour rather than inventing black.
    expect(dominantColour(new Array(576).fill(0), handoff.cell.fg)).toBe(handoff.cell.fg);
  });

  it("clamps a draft to six bits", () => {
    const handoff = handoffFromCell(301, layer, 4, 9)!;
    expect(draftFromEdit(handoff, 0b11000000 | 0b100000, 6).mask).toBe(0b100000);
  });

  it("tells a reviewer what changed, and warns when nothing did", () => {
    const handoff = handoffFromCell(301, layer, 4, 9)!;
    expect(draftProblem(draftFromEdit(handoff, handoff.cell.mask, handoff.cell.fg)))
      .toBe("Nothing changed yet.");
    expect(draftProblem(draftFromEdit(handoff, 0, handoff.cell.fg)))
      .toBe("The motif is empty; approving this clears the cell.");
    expect(draftProblem(draftFromEdit(handoff, 0b000001, handoff.cell.fg))).toBeNull();
    expect(draftProblem(draftFromEdit(handoff, handoff.cell.mask, 2))).toBeNull();
  });
});
