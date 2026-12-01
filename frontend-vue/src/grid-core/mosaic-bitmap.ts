export const MOSAIC_COLS = 2;
export const MOSAIC_ROWS = 3;

// Rasterize each sextant against shared boundaries so adjoining blocks meet.
export function rasterizeMosaic(
  width: number,
  height: number,
  pattern: number,
  separated = false,
): Uint8Array {
  const bitmap = new Uint8Array(width * height);
  for (let bit = 0; bit < MOSAIC_COLS * MOSAIC_ROWS; bit++) {
    if ((pattern & (1 << bit)) === 0) continue;
    const col = bit % MOSAIC_COLS;
    const row = Math.floor(bit / MOSAIC_COLS);
    const left = Math.round(col * width / MOSAIC_COLS);
    const right = Math.round((col + 1) * width / MOSAIC_COLS) - Number(separated);
    const top = Math.round(row * height / MOSAIC_ROWS);
    const bottom = Math.round((row + 1) * height / MOSAIC_ROWS) - Number(separated);
    for (let y = top; y < bottom; y++) {
      bitmap.fill(1, y * width + left, y * width + right);
    }
  }
  return bitmap;
}
