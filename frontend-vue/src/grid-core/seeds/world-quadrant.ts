import type { LayerMap, LayerMapCell } from "@udos/gridcore/seeds/layer-map";

/** Sample a child from the expanded layer raster at twice the parent's scale. */
export function worldQuadrant(map: LayerMap, side: 0 | 1, band: 0 | 1): LayerMap {
  const midLon = (map.bounds.lonMin + map.bounds.lonMax) / 2;
  const midLat = (map.bounds.latMin + map.bounds.latMax) / 2;
  return {
    ...map,
    bounds: {
      lonMin: side === 0 ? map.bounds.lonMin : midLon,
      lonMax: side === 0 ? midLon : map.bounds.lonMax,
      latMin: band === 0 ? midLat : map.bounds.latMin,
      latMax: band === 0 ? map.bounds.latMax : midLat,
    },
    layers: map.layers.map(layer => ({
      ...layer,
      cells: layer.cells.flatMap(source => {
        const cells: LayerMapCell[] = [];
        for (let dy = 0; dy < 2; dy++) for (let dx = 0; dx < 2; dx++) {
          const col = source.col * 2 + dx - side * map.cols;
          const row = source.row * 2 + dy - band * map.rows;
          if (col < 0 || col >= map.cols || row < 0 || row >= map.rows) continue;
          if (source.char) {
            if (dx === 0 && dy === 0) cells.push({ ...source, col, row });
            continue;
          }

          cells.push({ ...source, col, row });
        }
        return cells;
      }),
    })),
  };
}
