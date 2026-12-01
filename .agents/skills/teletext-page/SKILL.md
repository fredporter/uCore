---
name: teletext-page
description: Generate or update GridCore teletext pages, linked spreads, companion pages, and Fastext navigation in uCode.
---

Build content as a 40×25 Bedstead page using the GridCore reader model. Read the page builders in `@udos/gridcore/teletext` and the page dispatch and companion mappings in `frontend-vue/src/surfaces/ucode/UCodeSurface.vue` before allocating page numbers. Reuse the existing header, status, and Fastext rows. Wrap content by display cell, count astral characters as one code point, and use the existing paired rows for double-height text.

Link each companion page back to its primary page. Assemble the same logical pages as an 80×25 spread or an 80×50 wall when the reader has room. Check that page number entry, click targets, and Fastext resolve to the same destinations at narrow and wide sizes. Use supplied or original copy and retain provenance for archive material.
