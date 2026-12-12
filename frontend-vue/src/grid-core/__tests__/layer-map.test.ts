import { describe, expect, it } from "vitest";
import {
  colToLon,
  isLayerMap,
  latToRow,
  lonToCol,
  rowToLat,
  type LayerMap,
} from "@udos/gridcore/seeds/layer-map";
import moonMapSeed from "@ucode-seeds/layers/moon.json";
import regionMapSeed from "@ucode-seeds/layers/region.json";
import worldMapSeed from "@ucode-seeds/layers/world-map.json";
import { loadLayerMap, loadLayerMapBuffers, renderLayerMapResolution } from "../seeds/load-layer-map";

describe("layer maps (Sprint C)", () => {
  it.each([
    ["World", worldMapSeed],
    ["Moon", moonMapSeed],
    ["Region", regionMapSeed],
  ] as const)("aligns every %s seed layer to the 80×96 grid", (_, seed) => {
    const map = seed as LayerMap;
    expect(isLayerMap(map)).toBe(true);
    expect(isLayerMap({ ...map, cols: 40, rows: 25 })).toBe(false);
    const buffers = loadLayerMapBuffers(map);
    for (const layer of map.layers) {
      const buffer = buffers.get(layer.id)!;
      expect(buffer).toHaveLength(96);
      expect(buffer.every(row => row.length === 80)).toBe(true);
      const expected = new Map(layer.cells.map(cell => [cell.row * 80 + cell.col, cell]));
      for (const cell of layer.cells) {
        expect(cell.col >= 0 && cell.col < 80 && cell.row >= 0 && cell.row < 96).toBe(true);
      }
      const painted = buffer.flat().flatMap((cell, i) => cell.char !== " " || cell.bg !== 0
        ? [[i, cell.char, cell.fg, cell.bg]]
        : []);
      expect(painted).toEqual([...expected.entries()]
        .sort(([a], [b]) => a - b)
        .flatMap(([index, cell]) => {
          const char = cell.char || (cell.pattern ? "█" : " ");
          const bg = cell.bg ?? 0;
          return char !== " " || bg !== 0 ? [[index, char, cell.fg ?? layer.colour, bg]] : [];
        }));
    }
  });

  it("loads the world map as six independently editable buffers", () => {
    const map = worldMapSeed as LayerMap;
    const buffers = loadLayerMapBuffers(map);
    expect([...buffers.keys()]).toEqual([
      "terrain", "details", "foreground", "lighting", "collision", "entities",
    ]);
    const buf = buffers.get("terrain")!;
    expect(buf.length).toBe(map.rows);
    expect(buf[0].length).toBe(map.cols);

    const terrain = map.layers[0];
    expect(terrain.cells.length).toBeGreaterThan(300);
    // Adopted sextants already have their own layer cell and fill it.
    const filled = buf.flat().filter((c) => c.char !== " ");
    expect(filled.length).toBe(terrain.cells.length);
    expect(filled.every((c) => c.char === "█" && c.mosaic === true)).toBe(true);
    // Terrain colour (green=2).
    expect(filled.every((c) => c.fg === 2)).toBe(true);
    expect(buffers.get("entities")!.flat().filter((c) => c.char === "◆")).toHaveLength(5);
    expect(map.layers.find((layer) => layer.id === "lighting")).toMatchObject({
      visible: false,
      opacity: 0.35,
      blendMode: "overlay",
    });
  });

  it("maps gcell coordinates ↔ lat/lon (equirectangular round-trip)", () => {
    const map = worldMapSeed as LayerMap;
    // London ~ (lon -0.12, lat 51.5).
    const col = lonToCol(map, -0.12);
    const row = latToRow(map, 51.5);
    expect(col).toBeGreaterThan(0);
    expect(col).toBeLessThan(map.cols);
    expect(row).toBeGreaterThan(0);
    expect(row).toBeLessThan(map.rows);
    // Centre of that cell maps back near the input.
    expect(Math.abs(colToLon(map, col) + 0.12)).toBeLessThan(10);
    expect(Math.abs(rowToLat(map, row) - 51.5)).toBeLessThan(10);
  });

  it("Australia region map has land in the middle and sea at the edges", () => {
    const map = regionMapSeed as LayerMap;
    const buf = loadLayerMap(map);
    // Coordinates are dots now: a character cell (row 12, col 20) is the 2 × 3
    // sub-cell block at (row 36, col 40).
    const mid = buf[12 * 3][20 * 2];
    expect(mid.char).not.toBe(" ");
    // Top-left corner is ocean (Indian Ocean north-west of Australia).
    expect(buf[2 * 3][2 * 2].char).toBe(" ");
  });

  it("moon map is a filled disk with an empty surround", () => {
    const map = moonMapSeed as LayerMap;
    const buf = loadLayerMap(map);
    expect(buf[12 * 3][10 * 2].char).not.toBe(" "); // disk, clear of craters
    expect(buf[0][0].char).toBe(" "); // outside disk
    expect(buf[0][20 * 2].char).toBe(" "); // outside disk
  });
});

it("renders aligned guide blocks including the partial edge and keeps glyphs and source cells", () => {
  const land = { char: "█", fg: 2, bg: 0, mosaic: true };
  const water = { char: " ", fg: 7, bg: 0 };
  const marker = { char: "A", fg: 7, bg: 0 };
  const source = [[land, land, water], [land, marker, water]];
  const rendered = renderLayerMapResolution(source, { w: 2, h: 2 });
  expect(rendered.map(row => row.map(cell => cell.bg))).toEqual([[2, 2, 0], [2, 2, 0]]);
  expect(rendered[1][1]).toEqual({ ...marker, bg: 2 });
  expect(source[0][0]).toEqual(land);
  expect(source[1][1]).toEqual(marker);
});
