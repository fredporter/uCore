/**
 * Pixel Editor handoff for the After Hours approvals matrix.
 *
 * Step 5 of `uCodePlus/docs/AFTER_HOURS_TELETEXT.md`: open the selected layer region in
 * the Pixel Editor carrying its **source page, layer id, position, palette and 2 × 3 mask
 * data**, and return the edit as a new draft. The approved Reader edition is never
 * touched by this — it lives in `uCode/library/teletext/after-hours`, which the handoff
 * does not write to.
 *
 * A teletext cell is six dots: two across, three down, bit order `y * 2 + x` — the same
 * order the engine, GridCore and the layer map all use.
 */
import type { GridCell } from "@udos/gridcore/buffer/cell";
import { charToPattern } from "@udos/gridcore/seeds/render-seed";
import type { GridLayer, LayerId } from "./teletextGeneration";

/** Dots in one teletext cell. */
export const CELL_DOTS = 6;
export const CELL_COLS = 2;
export const CELL_ROWS = 3;

export interface HandoffCell {
  /** Cell position in the page. */
  x: number;
  y: number;
  /** 6-bit pattern, `y * 2 + x`; 0 is an empty cell. */
  mask: number;
  fg: number;
}

export interface TeletextHandoff {
  page: number;
  layer: LayerId;
  /** Where the region starts in the page, in cells. */
  origin: { x: number; y: number };
  /** Colours drawn in this layer's mosaic art, low to high, so a picker can offer them.
   *  Text labels are excluded: they are drawn with the character set, not the mosaic
   *  palette, and offering their colour would suggest the motif is drawn in it. */
  palette: number[];
  cell: HandoffCell;
}

/** The 6-bit pattern of a cell, or 0 when it holds text rather than a mosaic. */
export function maskOf(cell: Pick<GridCell, "char" | "mosaic">): number {
  if (!cell.mosaic) return 0;
  return charToPattern(cell.char) & 0x3f;
}

/** A mask as three rows of two, which is how a person reads it. */
export function maskRows(mask: number): string[] {
  return Array.from({ length: CELL_ROWS }, (_, y) =>
    Array.from({ length: CELL_COLS }, (_, x) => ((mask >> (y * CELL_COLS + x)) & 1 ? "#" : ".")).join(""),
  );
}

/**
 * The handoff for one cell, or null when the cell holds no mosaic.
 *
 * Text cells are refused rather than handed over blank: the Pixel Editor edits a motif,
 * and an empty motif would look like art that had been lost.
 */
export function handoffFromCell(
  page: number,
  layer: GridLayer,
  x: number,
  y: number,
): TeletextHandoff | null {
  const drawn = layer.cells.find((cell) => cell.x === x && cell.y === y);
  if (!drawn) return null;
  const mask = maskOf(drawn.cell);
  if (!mask) return null;
  const palette = [
    ...new Set(layer.cells.filter((cell) => maskOf(cell.cell) > 0).map((cell) => cell.cell.fg)),
  ].sort((a, b) => a - b);
  return { page, layer: layer.id, origin: { x, y }, palette, cell: { x, y, mask, fg: drawn.cell.fg } };
}

/** A returned edit, held as a draft until a reviewer accepts it. */
export interface HandoffDraft {
  handoff: TeletextHandoff;
  /** The edited pattern. */
  mask: number;
  fg: number;
}

/**
 * Build a draft from an edited mask. An empty mask is a legitimate edit — the reviewer
 * is allowed to delete the motif — so nothing is refused here; `draftProblem` is where a
 * caller decides what is worth reporting.
 */
export function draftFromEdit(handoff: TeletextHandoff, mask: number, fg: number): HandoffDraft {
  return { handoff, mask: mask & 0x3f, fg };
}

/** What a reviewer should know about a returned draft, or null when it is unremarkable. */
export function draftProblem(draft: HandoffDraft): string | null {
  if (draft.mask === draft.handoff.cell.mask && draft.fg === draft.handoff.cell.fg) {
    return "Nothing changed yet.";
  }
  if (draft.mask === 0) return "The motif is empty; approving this clears the cell.";
  return null;
}

/** How a handoff reads in the panel. */
export function describeHandoff(handoff: TeletextHandoff): string {
  return `P${handoff.page} · ${handoff.layer} · cell (${handoff.origin.x}, ${handoff.origin.y}) · 2×3 dots · colours ${handoff.palette.join("/")}`;
}

/**
 * Expand a mask into a pixel buffer for the Pixel Editor, nearest-neighbour, so a motif
 * six dots wide fills whatever buffer the editor is set to rather than sitting in a corner.
 * The editor's buffer is a `Uint8Array`, so that is what this returns.
 */
export function maskToPixels(mask: number, fg: number, width: number, height: number): Uint8Array {
  const buffer = new Uint8Array(width * height);
  for (let y = 0; y < height; y++) {
    const sourceY = Math.min(CELL_ROWS - 1, Math.floor((y * CELL_ROWS) / height));
    for (let x = 0; x < width; x++) {
      const sourceX = Math.min(CELL_COLS - 1, Math.floor((x * CELL_COLS) / width));
      if (mask & (1 << (sourceY * CELL_COLS + sourceX))) buffer[y * width + x] = fg;
    }
  }
  return buffer;
}

/** The colour most of a buffer is drawn in, so a recoloured motif keeps its new colour. */
export function dominantColour(buffer: ArrayLike<number>, fallback: number): number {
  const counts = new Map<number, number>();
  for (let index = 0; index < buffer.length; index++) {
    const value = buffer[index];
    if (!value) continue;
    counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  let best = fallback;
  let bestCount = 0;
  for (const [colour, count] of counts) {
    if (count > bestCount) {
      best = colour;
      bestCount = count;
    }
  }
  return best;
}

/** The reverse: read a motif back out of an edited buffer by sampling each dot. */
export function maskFromPixels(buffer: ArrayLike<number>, width: number, height: number): number {
  let mask = 0;
  for (let dotY = 0; dotY < CELL_ROWS; dotY++) {
    for (let dotX = 0; dotX < CELL_COLS; dotX++) {
      const x = Math.min(width - 1, Math.floor(((dotX + 0.5) * width) / CELL_COLS));
      const y = Math.min(height - 1, Math.floor(((dotY + 0.5) * height) / CELL_ROWS));
      if (buffer[y * width + x]) mask |= 1 << (dotY * CELL_COLS + dotX);
    }
  }
  return mask;
}
