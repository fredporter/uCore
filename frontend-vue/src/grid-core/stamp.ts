import type { GridBuffer, GridCell } from "@udos/gridcore/buffer/cell";

export interface StampSize {
  w: number;
  h: number;
}

export type GridStampCell = GridCell & { span?: StampSize };

export function stampFits(buffer: GridBuffer, col: number, row: number, size: StampSize): boolean {
  const line = buffer[row];
  return Boolean(line) && col >= 0 && row >= 0 && col + size.w <= line.length && row + size.h <= buffer.length;
}

/** Find multi-cell glyphs intersecting a rectangle, including their anchors. */
export function intersectingStamps(buffer: GridBuffer, x: number, y: number, size: StampSize) {
  const stamps: { x: number; y: number; cell: GridStampCell; span: StampSize }[] = [];
  for (let row = 0; row < y + size.h && row < buffer.length; row++) {
    for (let col = 0; col < x + size.w && col < buffer[row].length; col++) {
      const cell: GridStampCell = buffer[row][col];
      const span = cell.span;
      if (span && col + span.w > x && row + span.h > y) {
        stamps.push({ x: col, y: row, cell, span });
      }
    }
  }
  return stamps;
}

/** Write one glyph at the top-left of its clipped footprint. */
export function stampBuffer(
  buffer: GridBuffer,
  col: number,
  row: number,
  size: StampSize,
  brush: GridCell,
): void {
  if (!stampFits(buffer, col, row, { w: 1, h: 1 })) return;
  const w = Math.min(size.w, buffer[row].length - col);
  const h = Math.min(size.h, buffer.length - row);
  for (const stamp of intersectingStamps(buffer, col, row, { w, h })) {
    buffer[stamp.y][stamp.x] = { char: " ", fg: 7, bg: 0 };
  }
  for (let y = row; y < row + h; y++) {
    for (let x = col; x < col + w; x++) {
      buffer[y][x] = { char: " ", fg: 7, bg: 0 };
    }
  }
  const anchor: GridStampCell = { ...brush, span: w > 1 || h > 1 ? { w, h } : undefined };
  buffer[row][col] = anchor;
}
