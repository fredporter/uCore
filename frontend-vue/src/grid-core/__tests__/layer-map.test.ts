import { describe, expect, it } from "vitest";
import {
  colToLon,
  isLayerMap,
  latToRow,
  lonToCol,
  rowToLat,
  type LayerMap,
} from "../seeds/layer-map";
import moonMapSeed from "@ucode-seeds/layers/moon.json";
import regionMapSeed from "@ucode-seeds/layers/region.json";
import worldMapSeed from "@ucode-seeds/layers/world-map.json";
import { loadLayerMap, loadLayerMapBuffers } from "../seeds/load-layer-map";

describe("layer maps (Sprint C)", () => {
  it("validates the ucode-layer-map-v2 documents at the pinned layer grid", () => {
    expect(isLayerMap(worldMapSeed)).toBe(true);
    expect(isLayerMap(moonMapSeed)).toBe(true);
    expect(isLayerMap(regionMapSeed)).toBe(true);
    // Pinned: 80 × 75 mosaic sub-cells, and a 40 × 25 document is no longer valid.
    expect((worldMapSeed as LayerMap).cols).toBe(80);
    expect((worldMapSeed as LayerMap).rows).toBe(75);
    expect(isLayerMap({ ...(worldMapSeed as LayerMap), cols: 40, rows: 25 })).toBe(false);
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
    // Every terrain cell is non-empty and flagged mosaic.
    const filled = buf.flat().filter((c) => c.char !== " ");
    expect(filled.length).toBe(terrain.cells.length);
    expect(filled.every((c) => c.mosaic === true)).toBe(true);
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
