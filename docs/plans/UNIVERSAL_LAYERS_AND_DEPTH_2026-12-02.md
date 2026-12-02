# Universal layers and depth for the uCore Map Spec

Status: proposed · 2 December 2026 · owner uCore (Map) with GridCore as the authority for
grid, layers and addresses.

> **Deferred 2026-12-02.** The address, depth and grid questions in this plan were settled in
> [`uCode/docs/GRID_UNIVERSE_MAP_SPEC.md`](../../../uCode/docs/GRID_UNIVERSE_MAP_SPEC.md):
> level means scale, the trailing groups are a prefix UID, and the grid is 80 × 96. The depth
> table below (built on 80 × 75 and absolute column/row codes) is history. What still stands
> here is the channel vocabulary and the elevation work.

## Taken up 2 December 2026 — the Z axis

The elevation question was answered by building it rather than deciding it: `ucode-layer-map-v3`
carries optional `z` per cell, `adoptLayerMapV2` relabels a v2 document losslessly, and
`layers/relief.ts` shades from it (`uCode 3c3c0ef`). Elevation stays optional rather than
defaulting to 0, because "surveyed flat" and "never surveyed" are different answers and a
default would silently claim a survey.

What this does **not** include is data. The canon seeds are migrated to v3 structurally and
carry no survey, so they shade as unsurveyed — a real elevation dataset for Layer 0 is now
the blocking input, not the code. That matters for the phases below: P1 and P3 remain
unbuilt, and P3's decoding does not need elevation at all.

## Why this exists

A location has to decode the same way on every surface: the Map tab, the teletext reader,
a world stack grid, and anything that later asks "what is at this point?". Today the pieces
exist but are not bound together — the lattice is pinned, layers have names, addresses
parse, and quadrant subdivision works, yet nothing states what the layer vocabulary *is*,
how deep the ladder may go, or what "decode a location" returns.

This plan fixes the vocabulary, measures the depth that is actually available, and sets out
five phases with checks that can fail.

## What exists today

| Piece | Where | Facts |
| --- | --- | --- |
| Lattice | `uCode/packages/gridcore/src/layers/layer-grid.ts` | `LAYER_GRID` 80 × 75 sub-cells, `LAYER_DOTS` 120 × 125 dots, page 40 × 25, mosaic 2 × 3 |
| Layer names | `layers/LayerComposer.ts:45` | `BASELINE_LAYER_NAMES` = `terrain, details, foreground, lighting, collision, entities` |
| Layer map | `seeds/layer-map.ts` | `ucode-layer-map-v2`, 80 × 75, `bounds` + equirectangular projection, `colToLon`/`rowToLat`/`lonToCol`/`latToRow` |
| World stack | `world/world-stack.ts` | `ucode-world-stack-v3`, addresses `L{level}-{cc}{rr}`, level step 100, 2 × 2 children, `links` |
| Seams | `layers/edge-links.ts` | cardinal reciprocity, offset bounds, `worldStackLinkProblems` |
| Seeds | `uCode/seeds/gridcore/layers/` | `world-map` (−180..180, −60..85, six layers), `region` (110..155, −45..−10, terrain), `moon` (±180, ±90, terrain) |
| Quadrants | `uCore/.../grid-core/seeds/world-quadrant.ts` | child quadrant derived from the parent raster at 2× scale with bounds halved |

The world seed already carries exactly the six baseline layers, so the vocabulary is not new
— it is unnamed and unenforced.

## Definitions

- **Cell** — one 2 × 3 mosaic sub-cell; the unit `layer-map` cells use.
- **Dot** — one sixth of a cell; `LAYER_DOTS` 120 × 125 is the drawing authority.
- **Layer** — one named plane of cells with a draw order and blend mode.
- **Depth** — one step of 2 × 2 subdivision, one per 100 levels of address.
- **Address** — `L200-5533` = level 200, column 185, row 111 (two base36 characters per axis).

## The depth ladder, measured

Each depth step halves coverage in both axes while the grid stays 80 × 75, so a cell halves
in angular size and the address doubles per level:

| Level | Coverage | Cell span (lon) | Cell ≈ km at equator | Addressable from `L200-5533` |
| --- | --- | --- | --- | --- |
| L200 | world map | 4.50° | ≈ 501 km | yes (185, 111) |
| L300 | quadrant | 2.25° | ≈ 250 km | yes (370, 222) |
| L400 | quadrant² | 1.13° | ≈ 125 km | yes (740, 444) |
| L500 | quadrant³ | 0.56° | ≈ 63 km | **no — 1,480 > 1,295** |

That last column is not a theoretical limit; it is measured:

    childWorldAddresses('L200-5533')  → L300-AA66   (370, 222)
    childWorldAddresses('L300-AA66')  → L400-KKCC   (740, 444)
    childWorldAddresses('L400-KKCC')  → Error: Invalid world address

The cause is arithmetic, not a bug. An axis has 36² = 1,296 code values, and a child column
is `2 × parent + {0,1}`, so headroom is `log2(1296 / column)`. The world tile sits at column
185, which surrenders eight of the ten available halvings before the ladder starts.

**Consequences for location decoding.** 501 km at L200 needs about fourteen halvings to
reach 30 m. The current scheme offers two from this anchor. So building-scale decoding is
not a matter of authoring more layers — it needs a change of address scheme, and that is the
first decision this plan asks for:

| Option | Headroom | Cost |
| --- | --- | --- |
| Anchor top-level tiles at column/row 0 | 10 steps (≈ 490 m at the equator) | loses the current named tiles; still short of 30 m |
| Three base36 characters per axis (46,656 values) | 7 steps from column 185, 10+ from 0 | address syntax change, adoption for every stored document |
| Parent-relative addressing (each address stores its path, not absolute codes) | unbounded | new parse/format, all callers must adopt |
| Keep the ladder shallow and let a *site* carry local coordinates | unbounded within a site | two coordinate systems; decoding must say which one it answered in |

Recommendation: **parent-relative addressing**, with the existing `L{level}-{cc}{rr}` kept as
a display form for the top two levels. Decoding deeper than a locality is then a site
question, answered by the site's own document, not by shrinking cells forever.

## Universal layer vocabulary

The six baseline names stay exactly as they are — they are already in the world seed and in
`BASELINE_LAYER_NAMES`. This plan gives them meaning and freezes their order.

| # | id | Meaning | Blend | Drawn | Notes |
| --- | --- | --- | --- | --- | --- |
| 0 | `terrain` | Landform: land, water, relief | normal | yes | required on every map |
| 1 | `details` | Coast detail, routes, boundaries | normal | yes | optional |
| 2 | `foreground` | Built environment, markers | normal | yes | optional |
| 3 | `lighting` | Time-of-day tint and shadow | multiply | yes | never alters geometry |
| 4 | `collision` | Walkability mask | — | **no** | data only; must never render |
| 5 | `entities` | Actors, labels, points of interest | normal | yes | the layer a readout reads last |

Rules, so drift cannot creep in:

1. **Order is fixed.** `zIndex` follows the table; a validator rejects a document whose
   layers are out of order or duplicated.
2. **Additions go at the end** and are namespaced (`x.weather`, `x.terrainDate`) so a canon
   layer id never collides with a collection-specific one.
3. **`collision` is never drawn**, and a document that draws it fails validation rather than
   merely looking odd.
4. **A layer id means the same thing at every depth.** `terrain` at L200 is continents; at
   L400 it is coast and river banks. Same id, same question, finer answer.
5. **Canon is Layer 0** (`~/Public/global-knowledge`), user overlay is Layer 1/2
   (`~/Shared`, `~/Vault`) per the workspace contract. An overlay may replace cells, never
   reorder layers.

## Location decoding contract

Three pure functions, no network, no clock — the host already supplies time and position:

    decodeAddress(address)        → { level, column, row, bounds }
    decodePoint(lon, lat, depth)  → { address, col, row }     (equirectangular, existing maths)
    describeLocation(lon, lat)    → { address, layers: { id, cell }[] }

Invariants the tests must hold:

- **Round trip** — `decodePoint` of a cell centre re-returns that cell for every seed and
  every supported depth.
- **Tolerance** — a point decodes to the cell containing it; a result is wrong only if it is
  more than half a cell away horizontally or vertically.
- **Honesty about depth** — `describeLocation` reports the deepest address it could build,
  and says when that depth was bounded by the address space rather than by data.
- **Nothing invented** — a layer with no cell at that point is absent from the result, not
  reported as empty terrain.
- **Antimeridian and poles** — lon 180 / −180 and lat ±90 are decided once, in the decoder,
  and tested; the world seed already spans ±180.

## The Map Spec document

`ucore-map-spec-v1` binds what is currently scattered:

    { format, version, grid: LAYER_GRID, dots: LAYER_DOTS,
      depth: { step: 100, scheme: 'parent-relative' | 'absolute', maxDepth },
      layers: [ { id, semantics, blend, drawn } ],
      bounds, links, provenance }

`adoptWorldStackV3` maps an existing stack onto it: grids carry over, links carry over, and
depth scheme is recorded as `absolute` because that is what the document actually used.

## Phases

| Phase | Work | Acceptance |
| --- | --- | --- |
| **P1** | `layers/taxonomy.ts`: layer table, `assertLayerOrder`, `layerIsDrawn` | `npx vitest run` in gridcore; a document with `collision` drawn or layers out of order fails |
| **P2** | Depth arithmetic: `depthHeadroom(address)`, choose the scheme | property test: headroom equals `floor(log2(1296 / column))` for every seed address |
| **P3** | `layers/decode.ts`: the three functions above | round-trip and tolerance tests across `world-map`, `region`, `moon`; antimeridian case |
| **P4** | `ucore-map-spec-v1` + `adoptWorldStackV3` | a v3 stack adopts losslessly and re-validates |
| **P5** | Surface wiring: Map readout, Layer panel uses the vocabulary and refuses out-of-order edits | `vue-tsc` exit 0, `vite build` exit 0, the 24 e2e specs still list |

Each phase ships independently. P2 blocks P3 for anything deeper than L400, which is why the
scheme decision is P2 and not P5.

## Risks and open questions

- **Fixed resolution versus depth.** Cells halve rather than the grid growing. That is what
  keeps art, seams and glyph footprints identical at every depth — but precision is bought in
  levels, and levels are limited by the address scheme.
- **Anamorphic world cells.** The world seed's cells are 4.5° × 1.93° — 2.33:1 — because a
  whole sphere cannot be 80 × 75 square cells. Regional seeds are near-square (Australia is
  1.2:1). The spec should say so, so nobody "fixes" the world map's bounds.
- **Is `collision` a layer or a mask?** Kept as a layer for now so it versions and composes
  with its terrain; a separate mask document is stricter but is a later call.
- **Which depth does a teletext collection map to?** An After Hours page is a site, not a
  world; P4 should record the level each collection assumes rather than leaving it implicit.
- **Migration cost of a new address scheme** is unknown until P2 measures how many stored
  documents carry absolute addresses — today that is the world stack seed path only.

