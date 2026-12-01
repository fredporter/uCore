---
name: teletext-graphics
description: Generate GridCore teletext mosaic graphics, maps, and stamps using 2×3 sextants and the Bedstead register.
---

Use `@udos/gridcore/teletext` graphics helpers for mosaic stamps, lines, rectangles, and image conversion. A stamp is a boolean raster in sextant coordinates. Each page cell encodes a 2×3 mask with bits 0–5 running left-to-right, top-to-bottom. Convert masks through the shared seed pattern codec and keep foreground and background in the GridCore palette.

Test graphics in the 12×20 Bedstead cell and preview contiguous and separated patterns using `frontend-vue/src/grid-core/mosaic-bitmap.ts`. Keep features that cross page boundaries on the same coordinate system and verify the join in the reader. When building flat world maps, keep the same logical map dimensions and render on the square 8×8 register.
