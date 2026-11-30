import { describe, expect, it } from "vitest";
import {
  composeTeletextGeneration,
  runTeletextGeneration,
  type GenerationPage,
} from "./teletextGeneration";

describe("After Hours Teletext runner", () => {
  it.each<GenerationPage>([301, 302])("generates independent 80 × 24 layers for P%s", (page) => {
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
    expect(buffer[0].map(({ char }) => char).join("")).toMatch(/^P30[12] AFTER HOURS/);
    expect(composeTeletextGeneration([subject])[0].every(({ char }) => char === " ")).toBe(true);
    expect(buffer.some((row) => row.some(({ mosaic }) => mosaic))).toBe(true);
  });
});
