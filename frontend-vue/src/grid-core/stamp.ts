/**
 * Stamping — write a glyph's footprint into a layer buffer.
 *
 * A glyph occupies its own size on the layer, not one cell: a 12 × 20 px character is
 * 2 × 3 sub-cells, an 8 × 8 px terminal glyph is 2 × 2, a 2 × 3 mosaic ornament is
 * itself. The stamp is clipped at the layer edge rather than wrapped or rejected, and
 * every written cell carries the asset id so the glyph can be picked up again.
 */
import type { GridBuffer, GridCell } from "@udos/gridcore/buffer/cell";

export interface StampSize {
  w: number;
  h: number;
}

/** Cells written by the last stamp, for a caller that wants to report a miss. */
export interface StampResult {
  written: number
  /** Cells the footprint wanted to touch but could not, because of the layer edge. */
  clipped: number
}

/**
 * Write `brush` across a `size` footprint anchored at (col,row).
 *
 * Clipping is silent per cell but counted, so a caller can say "doesn't fit" instead of
 * discovering a half-drawn glyph later.
 */
export function stampBuffer(
  buffer: GridBuffer,
  col: number,
  row: number,
  size: StampSize,
  brush: GridCell,
): StampResult {
  let written = 0;
  let clipped = 0;
  for (let dy = 0; dy < size.h; dy++) {
    for (let dx = 0; dx < size.w; dx++) {
      const targetRow = row + dy;
      const targetCol = col + dx;
      const line = buffer[targetRow];
      if (!line || targetCol < 0 || targetCol >= line.length) {
        clipped++;
        continue;
      }
      line[targetCol] = { ...brush };
      written++;
    }
  }
  return { written, clipped };
}

/** Does the whole footprint fit? */
export function stampFits(buffer: GridBuffer, col: number, row: number, size: StampSize): boolean {
  const line = buffer[row];
  return Boolean(line) && col >= 0 && row >= 0 && col + size.w <= line.length && row + size.h <= buffer.length;
}
