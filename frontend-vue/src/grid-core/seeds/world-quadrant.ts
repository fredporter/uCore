import type { LayerMap, LayerMapCell } from "./layer-map";

/** Sample a child from the common sextant raster at twice the parent's scale. */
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

          let pattern = 0;
          for (let y = 0; y < 3; y++) {
            const oldRow = Math.floor((dy * 3 + y) / 2);
            const oldBit = oldRow * 2 + dx;
            if ((source.pattern ?? 0) & (1 << oldBit)) pattern |= 3 << (y * 2);
          }
          cells.push({ ...source, col, row, pattern });
        }
        return cells;
      }),
    })),
  };
}
