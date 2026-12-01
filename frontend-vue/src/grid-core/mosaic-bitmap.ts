// Rasterize each sextant against shared boundaries so adjoining blocks meet.
export function rasterizeMosaic(
  width: number,
  height: number,
  pattern: number,
  separated = false,
): Uint8Array {
  const bitmap = new Uint8Array(width * height);
  for (let bit = 0; bit < 6; bit++) {
    if ((pattern & (1 << bit)) === 0) continue;
    const col = bit % 2;
    const row = Math.floor(bit / 2);
    const left = Math.round(col * width / 2);
    const right = Math.round((col + 1) * width / 2) - Number(separated);
    const top = Math.round(row * height / 3);
    const bottom = Math.round((row + 1) * height / 3) - Number(separated);
    for (let y = top; y < bottom; y++) {
      bitmap.fill(1, y * width + left, y * width + right);
    }
  }
  return bitmap;
}
