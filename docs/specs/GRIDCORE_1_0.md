# GridCore 1.0

A lattice dot is 4×4 pixels at native scale. The shared register definitions live in `@udos/gridcore/coordinates/dot`.

| Surface | Register | Default extent |
| --- | --- | --- |
| Terminal | Square 8×8, 2×2 dots, Press Start 2P | 40×25 content cells plus a one-cell border |
| Teletext | Tall 12×20, 3×5 dots, Bedstead | 40×25 cells, 120×125 dots |
| Grid Editor | Square 8×8, 2×2 dots, Press Start 2P | 80×96 sub-cells, 120×160 dots |
| World maps | Tall 2×3 mosaic, 3×5 dots, Bedstead | 80×96 sub-cells, 120×160 dots |
| Pixel Editor | Square bitmap pixels | 24×24 pixels, 6×6 dots |

**Erratum (2026-12-02).** Grid Editor and World maps previously read 80×75 square cells /
160×150 dots and 40×25 cells / 80×50 dots. Both are superseded by the lock in
[`uCode/docs/GRID_UNIVERSE_MAP_SPEC.md`](../../../uCode/docs/GRID_UNIVERSE_MAP_SPEC.md):
**80 × 96 sub-cells (120 × 160 dots) is the singular grid**, because 160 divides by both the
2-dot square pitch and the 10-dot super-cell pitch while 125 divides by neither. A teletext
page is a window into that canvas, with 7–8 rows below it for a HUD.

The Grid Editor expands the 40×25 base at 2×3, producing an 80×75 canvas with a 16:15 aspect ratio. Each editable position occupies one square cell. Characters, icons, and sprites are centered in that square. Teletext graphics use the entire square and divide it into 2×3 sextants, so contiguous blocks can connect across cell edges. The surrounding editor panel centers the drawing area. A side-by-side world pair uses 80×25 square cells, and a four-map overview uses 80×50. Teletext layouts compose multiple independent pages and retain the tall register in every pane.

The Glyph Inspector defaults to Press Start 2P and uses square slots for mosaics, symbols, icons, emoji, and sprites. It contains each asset within its slot and preserves the proportions of the Bedstead font specimen. Pixel Editor and canvas text use the same atlas renderers. Teletext mosaics are 2×3 sextants within a cell. Contiguous mosaics share pixel boundaries and separated previews leave a one-pixel gap at native resolution. The half-block characters occupy half the cell.
