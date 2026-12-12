import { expect, it } from "vitest";
import type { LayerMap } from "@udos/gridcore/seeds/layer-map";
import { worldQuadrant } from "./world-quadrant";

it("splits the source at shared bounds and preserves a solid layer cell across the north–south seam", () => {
  const parent: LayerMap = {
    format: "ucode-layer-map-v2",
    name: "Seam fixture",
    projection: "equirectangular",
    bounds: { lonMin: -180, lonMax: 180, latMin: -60, latMax: 85 },
    cols: 2,
    rows: 1,
    layers: [{ id: "terrain", name: "Terrain", colour: 2, cells: [{ col: 0, row: 0, pattern: 1 }] }],
  };

  const northwest = worldQuadrant(parent, 0, 0);
  const northeast = worldQuadrant(parent, 1, 0);
  const southwest = worldQuadrant(parent, 0, 1);
  expect(northwest.bounds.lonMax).toBe(northeast.bounds.lonMin);
  expect(northwest.bounds.latMin).toBe(southwest.bounds.latMax);
  expect(northwest.layers[0].cells.map(cell => cell.pattern)).toEqual([1, 1]);
  expect(southwest.layers[0].cells.map(cell => cell.pattern)).toEqual([1, 1]);
});
