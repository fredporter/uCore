/**
 * Layer Map Loader — compose a layer map into a frontend GridBuffer.
 *
 * Layers are composed bottom-up (earlier layers first, later layers paint over
 * them). A v2/v3 seed already places each occupied sextant dot in its own layer
 * cell, so it fills the entire cell in the square editor register.
 *
 * NOTE (canonical migration, Phase B): @udos/gridcore/seeds/load-layer-map is
 * NOT yet a drop-in for this file. Verified divergence on the v3 seeds in use:
 * the canonical loader ignores `cell.char` (entities/glyphs like ◆ become
 * spaces) and maps single-bit patterns to sextant chars instead of the solid
 * █ block an occupied dot cell needs here. Until the canonical loader honours
 * `char` and the expanded-map pattern-63 mapping, this local loader stays.
 *
 * @see @udos/gridcore/seeds/load-layer-map
 */

import type { GridBuffer, GridCell } from "@udos/gridcore/buffer/cell";
import { createBuffer } from "@udos/gridcore/buffer/cell";
import { isExpandedLayerMap, type LayerMap } from "@udos/gridcore/seeds/layer-map";
import { patternToChar } from "@udos/gridcore/seeds/render-seed";
import type { GridStampCell, StampSize } from "../stamp";

/** Compose all layers of a map into a GridBuffer. */
export function loadLayerMap(map: LayerMap): GridBuffer {
  const buf = createBuffer(map.cols, map.rows);
  const expanded = isExpandedLayerMap(map);
  for (const layer of map.layers) if (layer.visible !== false) applyLayer(buf, layer, expanded);
  return buf;
}

/** Materialise each sparse source layer as its own editable buffer. */
export function loadLayerMapBuffers(map: LayerMap): Map<string, GridBuffer> {
  const buffers = new Map<string, GridBuffer>();
  const expanded = isExpandedLayerMap(map);
  for (const layer of map.layers) {
    const buffer = createBuffer(map.cols, map.rows);
    applyLayer(buffer, layer, expanded);
    buffers.set(layer.id, buffer);
  }
  return buffers;
}

function applyLayer(buf: GridBuffer, layer: LayerMap["layers"][number], expanded: boolean): void {
  for (const cell of layer.cells) {
    if (cell.col < 0 || cell.col >= (buf[0]?.length ?? 0)) continue;
    if (cell.row < 0 || cell.row >= buf.length) continue;
    const pattern = cell.pattern ?? 0;
    const fg = cell.fg ?? layer.colour;
    const bg = cell.bg ?? 0;
    const gc: GridCell =
      cell.char
        ? { char: cell.char, fg, bg }
        : pattern === 0
        ? { char: " ", fg, bg }
        : { char: patternToChar(expanded ? 63 : pattern), fg, bg, mosaic: true };
    buf[cell.row][cell.col] = gc;
  }
}

/** Render each guide block in its most common terrain colour while keeping map glyphs legible. */
export function renderLayerMapResolution(buffer: GridBuffer, { w, h }: StampSize): GridBuffer {
  if (w === 1 && h === 1) return buffer;
  const cols = buffer[0]?.length ?? 0;
  const result = buffer.map(row => row.slice());
  const isTerrain = (cell: GridStampCell) => cell.mosaic && cell.char === "█" && !cell.span;
  for (let top = 0; top < buffer.length; top += h) {
    for (let left = 0; left < cols; left += w) {
      const bottom = Math.min(top + h, buffer.length);
      const right = Math.min(left + w, cols);
      const counts = new Map<number, number>();
      for (let row = top; row < bottom; row++) {
        for (let col = left; col < right; col++) {
          const cell = buffer[row][col];
          const color = isTerrain(cell) ? cell.fg : cell.bg;
          counts.set(color, (counts.get(color) ?? 0) + 1);
        }
      }
      let color = 0;
      let highest = 0;
      for (const [candidate, count] of counts) {
        if (count <= highest) continue;
        color = candidate;
        highest = count;
      }
      for (let row = top; row < bottom; row++) {
        for (let col = left; col < right; col++) {
          const cell: GridStampCell = buffer[row][col];
          result[row][col] = isTerrain(cell)
            ? { char: " ", fg: cell.fg, bg: color }
            : { ...cell, bg: color };
        }
      }
    }
  }
  return result;
}
