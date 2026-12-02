import { describe, expect, it } from "vitest";
import {
  composeTeletextGeneration,
  runTeletextGeneration,
  teletextPages,
  type GenerationPage,
} from "./teletextGeneration";

const pages: GenerationPage[] = [300, 301, 302, 303, 304, 305];

describe("After Hours Teletext runner", () => {
  it("draws every shared fixture once", () => {
    expect(Object.keys(teletextPages).map(Number)).toEqual(pages);
  });

  it.each(pages)("generates independent 80 × 24 layers for P%s", (page) => {
    const draft = runTeletextGeneration(page);
    expect(draft).toEqual(runTeletextGeneration(page));
    const [header, scene, subject] = draft.layers;
    expect(header.cells.every(({ y }) => y === 0)).toBe(true);
    for (const layer of [scene, subject]) {
      expect(layer.cells.length).toBeGreaterThan(0);
      expect(layer.cells.every(({ x, y }) => x >= 0 && x < 80 && y > 0 && y < 24)).toBe(true);
    }

    const buffer = composeTeletextGeneration(draft.layers);
    expect(buffer).toHaveLength(24);
    expect(buffer.every((row) => row.length === 80)).toBe(true);
    expect(buffer[0].map(({ char }) => char).join("")).toMatch(/^P3\d\d AFTER HOURS/);
    expect(composeTeletextGeneration([subject])[0].every(({ char }) => char === " ")).toBe(true);
    expect(buffer.some((row) => row.some(({ mosaic }) => mosaic))).toBe(true);
  });

  it("keeps the P302 subject current instead of a stale copy", () => {
    // The matrix used to draw its own P302 subject; the engine's dragon is far
    // denser than the 60-cell diagram it replaced. A range, not an exact count,
    // so art edits do not fail the wiring test.
    const dragon = runTeletextGeneration(302).layers[2];
    expect(dragon.cells.length).toBeGreaterThan(150);
  });

  it("refuses a page it has no fixture for", () => {
    expect(() => runTeletextGeneration(399)).toThrow(/no page 399/);
  });
});
