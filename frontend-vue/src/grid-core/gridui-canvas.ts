/**
 * GridCore UI — <gridui-canvas> Web Component
 *
 * Framework-agnostic custom element that renders a character grid
 * to a <canvas> element. Cells are rendered pixel-perfect with
 * NO gaps between tiles — each cell is exactly cellSize × cellSize
 * pixels with no padding, margin, or spacing.
 *
 * Features:
 * - Zero-gap cell rendering (fixes the "big gaps aside and below each tile" issue)
 * - 8-colour palette (foreground + background)
 * - Bold, blink, mosaic modes
 * - Intrinsic sizing: host width/height = cols × cellSize
 * - Emits cell-click and cell-hover events
 * - Supports setBuffer() for external buffer updates
 */

import type { GridBuffer, GridCell } from "@udos/gridcore/buffer/cell";
import { LAYER_DOTS, MOSAIC } from "@udos/gridcore/layers/layer-grid";
import {
  PALETTE_DARK,
  PALETTE_PIXEL_32,
  getColour,
} from "@udos/gridcore/palette";
import { BitmapGlyphRenderer } from "./g0-renderer";
import { GlyphAtlas } from "./glyph-atlas";
import type { GridStampCell } from "./stamp";
import bedsteadAtlasJson from "@ucode-seeds/glyph-atlas.bedstead.json";
import terminalAtlasJson from "@ucode-seeds/glyph-atlas.terminal.json";
// Grid Cell Algebra — canonical source of truth is @udos/gridcore/coordinates/dot.
import {
  DOT_PX,
  SQUARE_CELL,
  TALL_CELL,
  cellToDotRect,
  dotToCell,
  type CellRegister,
} from "@udos/gridcore/coordinates/dot";

import { rasterizeMosaic } from "./mosaic-bitmap";

/* ─── Glyph Renderers (singletons) ──────────────────────────────── */
const terminalAtlas = new GlyphAtlas(terminalAtlasJson);
const bedsteadAtlas = new GlyphAtlas(bedsteadAtlasJson);
/** Bedstead (SAA5050) — 12×20 glyphs with 2×3 mosaic support. */
export const bedsteadGlyphRenderer = new BitmapGlyphRenderer({
  ...TALL_CELL,
  fontFamily: '"Bedstead", monospace',
  mosaic: true,
  atlas: bedsteadAtlas,
});
/** Terminal (Press Start 2P) — 8×8 square glyphs, with 2×3 mosaic support so
 *  sextant seeds render identically across views. */
export const terminalGlyphRenderer = new BitmapGlyphRenderer({
  ...SQUARE_CELL,
  fontFamily: '"Press Start 2P", monospace',
  mosaic: true,
  atlas: terminalAtlas,
});

/* ─── Template ─────────────────────────────────────────────────── */

const template = document.createElement("template");
template.innerHTML = `
  <style>
    :host {
      display: inline-block;  /* shrink-wrap to grid content */
      line-height: 0;
      font-size: 0;
      overflow: hidden;
    }
    canvas {
      display: block;
      image-rendering: pixelated;
      image-rendering: crisp-edges;
    }
  </style>
  <canvas part="canvas"></canvas>
`;

/* ─── Web Component ────────────────────────────────────────────── */

interface GlyphPreviewBitmap {
  width: number;
  height: number;
  pixels: readonly boolean[];
}

export type GlyphPreview = GlyphPreviewBitmap | "icon" | "emoji" | { pattern: number; separated: boolean };

export class GridUICanvasElement extends HTMLElement {
  private _canvas: HTMLCanvasElement;
  private _ctx: CanvasRenderingContext2D | null;
  private _buffer: GridBuffer = [];
  private _placementOutline?: { x: number; y: number; w: number; h: number };
  private _glyphPreviews?: ReadonlyMap<number, GlyphPreview>;
  private _cols: number = 40;
  private _rows: number = 25;
  private _cellSize: number = 16;
  /** Cell width in CSS px (glyph-aligned; may differ from height). */
  private _cellWidth: number = 16;
  /** Cell height in CSS px (glyph-aligned; may differ from width). */
  private _cellHeight: number = 16;
  private _font: string = "monospace";
  private _palette = PALETTE_DARK;
  private _blinkState: boolean = true;
  private _blinkInterval: number | null = null;
  private _hoveredCell: { col: number; row: number } | null = null;
  private _resizeObserver: ResizeObserver | null = null;
  /** Configured cellSize from attribute (before any container fitting) */
  private _configuredCellSize: number = 16;
  /** Whether to auto-fit to container (default true, set fit-container="false" to disable) */
  private _fitToContainerEnabled: boolean = true;
  /** Default render width per cell (CSS pixels). Square=cellSize, teletext=cellSize*1.3.
   *  Per-cell GridCell.width overrides this. */
  private _charWidth: number = 0; // 0 = use cellSize
  /** Whether to draw gridlines between cells: off, one per cell, or mosaic rules. */
  private _gridlines: "off" | "cells" | "mosaic" = "off";
  /** Draw the dot lattice (120 × 125 for a layer) over the sub-cell grid. */
  private _dotOverlay: boolean = false;
  /** Whether cells are square (glyph fills the square cell). Used for
   *  16:9 teletext so the grid matches the Terminal view's width. */
  private _squareCells: boolean = false;
  /** Fit the grid to the container at a fractional scale (fills exactly). */
  private _fitExact: boolean = false;

  /* ─── Observed Attributes ─────────────────────────────────────── */

  static get observedAttributes(): string[] {
    return [
      "cols",
      "rows",
      "cell-size",
      "char-width",
      "font",
      "palette",
      "gridlines",
      "grid-step-x",
      "grid-step-y",
      "tile-columns",
      "dot-overlay",
      "square-cells",
      "fit-exact",
      "glyph-fit",
      "fit-width",
    ];
  }

  /* ─── Constructor ─────────────────────────────────────────────── */

  constructor() {
    super();
    const shadow = this.attachShadow({ mode: "open" });
    shadow.appendChild(template.content.cloneNode(true));

    this._canvas = shadow.querySelector("canvas")!;
    this._ctx = this._canvas.getContext("2d");

    // Bind event handlers
    this._canvas.addEventListener("click", this._onClick.bind(this));
    this._canvas.addEventListener("mousemove", this._onMouseMove.bind(this));
    this._canvas.addEventListener("mouseleave", this._onMouseLeave.bind(this));
  }

  /* ─── Lifecycle ───────────────────────────────────────────────── */

  connectedCallback(): void {
    this._parseAttributes();
    this._startBlink();
    // Observe container for responsive fitting
    this._resizeObserver = new ResizeObserver(() => this._fitToContainer());
    this._resizeObserver.observe(this.parentElement || this);
    // Size canvas and render
    this._fitToContainer();
    this._render();
  }

  disconnectedCallback(): void {
    this._stopBlink();
    this._resizeObserver?.disconnect();
    this._resizeObserver = null;
  }

  attributeChangedCallback(): void {
    this._parseAttributes();
    this._render();
  }

  /* ─── Attribute Parsing ───────────────────────────────────────── */

  private _parseAttributes(): void {
    this._cols = parseInt(this.getAttribute("cols") || "40", 10);
    this._rows = parseInt(this.getAttribute("rows") || "25", 10);
    this._cellSize = parseInt(this.getAttribute("cell-size") || "16", 10);
    this._configuredCellSize = this._cellSize;
    this._font = this.getAttribute("font") || "monospace";
    this._fitToContainerEnabled =
      this.getAttribute("fit-container") !== "false";
    this._charWidth = parseInt(this.getAttribute("char-width") || "0");
    const gridlinesAttr = this.getAttribute("gridlines");
    this._gridlines =
      gridlinesAttr === null || gridlinesAttr === "false"
        ? "off"
        : gridlinesAttr === "mosaic"
          ? "mosaic"
          : "cells";
    const overlayAttr = this.getAttribute("dot-overlay");
    this._dotOverlay = overlayAttr !== null && overlayAttr !== "false";
    this._squareCells = this.getAttribute("square-cells") !== null;
    this._fitExact = this.getAttribute("fit-exact") !== null;
    // Palette: "pixel" selects the 32-colour palette, otherwise MODE 7 8-colour.
    this._palette =
      this.getAttribute("palette") === "pixel"
        ? PALETTE_PIXEL_32
        : PALETTE_DARK;

    // Ensure buffer matches dimensions
    if (this._buffer.length === 0) {
      this._buffer = this._createEmptyBuffer();
    }
  }

  /**
   * Fit the grid to the available container space.
   * Uses the configured cellSize when container is large enough,
   * shrinks cells proportionally when container is small.
   * Dynamically sizes the grid to the available output-panel space while
   * preserving the grid's aspect ratio (cols·glyphW : rows·glyphH). The scale
   * is a whole number of device pixels per glyph pixel so glyphs stay crisp at
   * every DPR — the grid grows or shrinks in discrete steps as the panel
   * resizes. The configured cell-size is used only as a fallback when the
   * container has no measurable size yet.
   * Disable with fit-container="false" attribute.
   */
  private _fitToContainer(): void {
    const renderer = this._getGlyphRenderer();
    const dpr = window.devicePixelRatio || 1;

    // Fallback scale from the configured cell size.
    let scale = Math.max(
      1,
      Math.floor((this._configuredCellSize * dpr) / renderer.glyphH),
    );

    if (this._fitToContainerEnabled && this.parentElement) {
      const parent = this.parentElement;
      const cs = getComputedStyle(parent);
      const padX =
        (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
      const padY =
        (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
      // Content box in device pixels (clientWidth includes padding).
      const availW = Math.max(0, (parent.clientWidth - padX) * dpr);
      const availH = Math.max(0, (parent.clientHeight - padY) * dpr);
      if (availW > 0 && availH > 0) {
        if (this._squareCells) {
          // Square cells: cols×rows of equal-size squares (16:9 teletext grid
          // that matches the Terminal view's width). Scale = device px/cell.
          scale = Math.max(
            1,
            Math.min(
              Math.floor(availW / this._cols),
              this.hasAttribute("fit-width") ? Infinity : Math.floor(availH / this._rows),
            ),
          );
        } else if (this._fitExact) {
          // Fit compact views in whole device pixels per lattice dot. This
          // keeps the cell ratio exact even below native bitmap size.
          const maxScaleW = availW / (this._cols * renderer.glyphW);
          const maxScaleH = availH / (this._rows * renderer.glyphH);
          scale = Math.max(0.25, Math.floor(Math.min(maxScaleW, maxScaleH) * DOT_PX) / DOT_PX);
        } else {
          const maxScaleW = Math.floor(availW / (this._cols * renderer.glyphW));
          const maxScaleH = Math.floor(availH / (this._rows * renderer.glyphH));
          // Fit the grid to the panel, keeping aspect ratio (uniform scale).
          scale = Math.max(1, Math.min(maxScaleW, maxScaleH));
        }
      }
    }

    // Cell dimensions in whole device px. Square cells share one integer side;
    // native cells follow the glyph aspect (fractional scales are rounded so
    // the canvas backing store and the per-cell draw agree exactly).
    const cellW = this._squareCells
      ? Math.round(scale)
      : Math.round(renderer.glyphW * scale);
    const cellH = this._squareCells
      ? Math.round(scale)
      : Math.round(renderer.glyphH * scale);
    const pixelWidth = this._cols * cellW;
    const pixelHeight = this._rows * cellH;

    this._cellWidth = cellW / dpr; // CSS px (for hit-testing)
    this._cellHeight = cellH / dpr;
    this._cellSize = this._cellWidth;

    if (
      this._canvas.width !== pixelWidth ||
      this._canvas.height !== pixelHeight
    ) {
      this._canvas.width = pixelWidth;
      this._canvas.height = pixelHeight;
    }
    this._canvas.style.width = `${pixelWidth / dpr}px`;
    this._canvas.style.height = `${pixelHeight / dpr}px`;
    this.style.width = `${pixelWidth / dpr}px`;
    this.style.height = `${pixelHeight / dpr}px`;
  }

  /* ─── Blink Support ───────────────────────────────────────────── */

  private _startBlink(): void {
    this._blinkState = true;
    this._blinkInterval = window.setInterval(() => {
      this._blinkState = !this._blinkState;
      this._render();
    }, 500);
  }

  private _stopBlink(): void {
    if (this._blinkInterval !== null) {
      clearInterval(this._blinkInterval);
      this._blinkInterval = null;
    }
  }

  /* ─── Buffer Management ───────────────────────────────────────── */

  private _createEmptyBuffer(): GridBuffer {
    const buf: GridBuffer = [];
    for (let r = 0; r < this._rows; r++) {
      const row: GridCell[] = [];
      for (let c = 0; c < this._cols; c++) {
        row.push({ char: " ", fg: 7, bg: 0 });
      }
      buf.push(row);
    }
    return buf;
  }

  /**
   * Get the current grid buffer.
   */
  get buffer(): GridBuffer {
    return this._buffer;
  }

  /**
   * Set the grid buffer and re-render.
   * This is the primary API for external code to update the display.
   */
  setBuffer(
    buf: GridBuffer,
    glyphPreviews?: ReadonlyMap<number, GlyphPreview>,
    placementOutline?: { x: number; y: number; w: number; h: number },
  ): void {
    this._buffer = buf;
    this._glyphPreviews = glyphPreviews;
    this._placementOutline = placementOutline;
    this._cols = buf.length > 0 ? buf[0].length : this._cols;
    this._rows = buf.length;
    this._render();
  }

  /**
   * Clear the buffer (fill with spaces).
   */
  clear(): void {
    this._buffer = this._createEmptyBuffer();
    this._render();
  }

  /**
   * Re-fit the grid to its container and re-render.
   * Call after the element becomes visible (e.g. when its tab is activated)
   * so the grid re-measures against the now-available panel size.
   */
  refit(): void {
    this._fitToContainer();
    this._render();
  }

  /**
   * Discard rasterised glyph caches and redraw.
   *
   * Codepoints outside the baked atlas are rasterised from the webfont, so a
   * cache built before the font finished loading keeps fallback glyphs for the
   * life of the page. Call this once `document.fonts.ready` resolves.
   */
  invalidateGlyphCaches(): void {
    bedsteadGlyphRenderer.clearCache();
    terminalGlyphRenderer.clearCache();
    this.refit();
  }

  /* ─── Dot-lattice (Grid Cell Algebra) ───────────────────────────── */

  /** Lattice cell register for the active cell geometry (square 8×8 / tall 12×20). */
  get cellRegister(): CellRegister {
    return this._squareCells || this._font !== "bedstead" ? SQUARE_CELL : TALL_CELL;
  }

  /** CSS pixels per lattice dot at the current cell scale. */
  get dotSize(): number {
    return this._cellWidth / (this.cellRegister.glyphW / DOT_PX);
  }

  /** Dot-space rectangle (x, y, w, h in dots) occupied by a cell. */
  dotRectForCell(
    col: number,
    row: number,
  ): { x: number; y: number; w: number; h: number } {
    return cellToDotRect(col, row, this.cellRegister);
  }

  /** The cell containing a dot-space coordinate (floored). */
  cellAtDot(colDots: number, rowDots: number): { col: number; row: number } {
    return dotToCell(colDots, rowDots, this.cellRegister);
  }

  /** CSS-pixel position of a dot coordinate within the canvas. */
  dotToCss(dots: number): number {
    return dots * this.dotSize;
  }

  /**
   * Resolve the bitmap glyph renderer for the current font.
   * Every font renders as bitmaps — square pixels, no anti-aliasing.
   */
  private _getGlyphRenderer(): BitmapGlyphRenderer {
    if (this._font === "bedstead") return bedsteadGlyphRenderer;
    return terminalGlyphRenderer;
  }

  /* ─── Rendering ───────────────────────────────────────────────── */

  /**
   * Render the grid buffer to the canvas.
   *
   * CRITICAL: Each cell is drawn as a filled rectangle of exactly
   * cellSize × cellSize pixels, with NO gaps between adjacent cells.
   * The background colour fills the entire cell, then the character
   * is drawn on top in the foreground colour.
   *
   * FIX: letterSpacing is NOT a standard CanvasRenderingContext2D property.
   * It was being used incorrectly, causing no actual effect (silently ignored).
   * The proper approach is to set font size correctly for monospace chars
   * and rely on fillRect for exact pixel positioning.
   */
  private _render(): void {
    if (!this._ctx) return;

    const ctx = this._ctx;
    const dpr = window.devicePixelRatio || 1;

    // Ensure canvas is sized to fit container
    this._fitToContainer();

    // Disable canvas smoothing for pixel-perfect rendering — prevents
    // anti-aliased seams between adjacent filled rectangles.
    ctx.imageSmoothingEnabled = false;

    // Cell dimensions in device pixels (integer, glyph-aligned).
    const cellW = Math.round(this._cellWidth * dpr);
    const cellH = Math.round(this._cellHeight * dpr);

    // Clear canvas
    ctx.fillStyle = "#000000";
    ctx.fillRect(0, 0, this._canvas.width, this._canvas.height);

    // Pick the bitmap glyph renderer for this font. Every glyph is drawn as
    // a binary bitmap at uniform integer scale — true square pixels, centred
    // in its cell, with zero anti-aliasing.
    const glyphRenderer = this._getGlyphRenderer();
    const containGlyph = this.getAttribute("glyph-fit") === "contain";
    const drawStamps: (() => void)[] = [];

    // Draw each cell — ZERO gaps between cells.
    // Background fills overlap by 1px to eliminate anti-aliased seam lines
    // that can appear between adjacent rectangles on some GPUs/browsers.
    for (let r = 0; r < this._rows && r < this._buffer.length; r++) {
      const row = this._buffer[r];
      if (!row) continue;

      for (let c = 0; c < this._cols && c < row.length; c++) {
        const cell = row[c];
        if (!cell) continue;

        const x = c * cellW;
        const y = r * cellH;

        // Skip blink cells when blink state is off
        if (cell.blink && !this._blinkState) {
          ctx.fillStyle = getColour(cell.bg, this._palette);
          ctx.fillRect(x, y, cellW + 1, cellH + 1);
          continue;
        }

        // Draw background — fills entire cell + 1px overlap to kill seams
        ctx.fillStyle = getColour(cell.bg, this._palette);
        ctx.fillRect(x, y, cellW + 1, cellH + 1);

        const span = (cell as GridStampCell).span;
        const preview = this._glyphPreviews?.get(r * this._cols + c);
        if (!span && cell.char === " " && !preview) continue;
        const drawGlyph = () => {
          const width = cellW * Math.min(span?.w ?? 1, this._cols - c);
          const height = cellH * Math.min(span?.h ?? 1, this._rows - r);
          if (span) {
            ctx.fillStyle = getColour(cell.bg, this._palette);
            ctx.fillRect(x, y, width, height);
          }
          const inset = containGlyph ? Math.max(1, Math.round(Math.min(width, height) * .12)) : 0;
          if (preview === "icon" || preview === "emoji") {
            const size = Math.max(1, Math.floor(Math.min(width, height) * .68));
            const family = preview === "emoji"
              ? '"Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif'
              : 'system-ui, sans-serif';
            ctx.save();
            ctx.font = `${size}px ${family}`;
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillStyle = getColour(cell.fg, this._palette);
            ctx.fillText(cell.char, x + width / 2, y + height / 2, width - inset * 2);
            ctx.restore();
            return;
          }

          if (preview && "pattern" in preview) {
            const bitmap = rasterizeMosaic(width, height, preview.pattern, preview.separated);
            ctx.fillStyle = getColour(cell.fg, this._palette);
            for (let i = 0; i < bitmap.length; i++) {
              if (bitmap[i]) ctx.fillRect(x + i % width, y + Math.floor(i / width), 1, 1);
            }
            return;
          }

          const bitmap = preview;
          if (bitmap && bitmap.width > 0 && bitmap.height > 0) {
            const scale = Math.min(
              Math.max(1, width - 2 * inset) / bitmap.width,
              Math.max(1, height - 2 * inset) / bitmap.height,
            );
            const originX = x + Math.floor((width - bitmap.width * scale) / 2);
            const originY = y + Math.floor((height - bitmap.height * scale) / 2);
            ctx.fillStyle = getColour(cell.fg, this._palette);
            bitmap.pixels.forEach((on, index) => {
              if (!on) return;
              const col = index % bitmap.width;
              const row = Math.floor(index / bitmap.width);
              const left = Math.round(col * scale);
              const top = Math.round(row * scale);
              ctx.fillRect(
                originX + left, originY + top,
                Math.round((col + 1) * scale) - left,
                Math.round((row + 1) * scale) - top,
              );
            });
            return;
          }

          const scale = Math.min(
            Math.max(1, width - 2 * inset) / glyphRenderer.glyphW,
            Math.max(1, height - 2 * inset) / glyphRenderer.glyphH,
          );
          const glyphW = containGlyph ? Math.max(1, Math.round(glyphRenderer.glyphW * scale)) : width;
          const glyphH = containGlyph ? Math.max(1, Math.round(glyphRenderer.glyphH * scale)) : height;
          const glyphOffsetX = Math.floor((width - glyphW) / 2);
          const glyphOffsetY = Math.floor((height - glyphH) / 2);
          // Draw character glyph (bitmap, square pixels, centred)
          if (cell.char && cell.char !== " " && glyphRenderer) {
            const fg = getColour(cell.fg, this._palette);
            // Use the full Unicode code point (supports astral glyphs such as
            // the U+1FB00 block sextants used for mosaic graphics).
            const charCode = cell.char.codePointAt(0) ?? cell.char.charCodeAt(0);
            if (cell.dh === "top" || cell.dh === "bottom") {
              // Double-height glyph: render only this cell's half, stretched
              // vertically so a top/bottom pair forms one 2×-tall character.
              glyphRenderer.renderHalfStretched(
                ctx,
                x,
                y,
                width,
                height,
                charCode,
                fg,
                cell.dh,
              );
            } else {
              glyphRenderer.renderStretched(
                ctx,
                x + glyphOffsetX,
                y + glyphOffsetY,
                glyphW,
                glyphH,
                charCode,
                fg,
              );
              if (cell.bold) {
                // Double-stroke: shift one device pixel right.
                glyphRenderer.renderStretched(
                  ctx,
                  x + glyphOffsetX + dpr,
                  y + glyphOffsetY,
                  glyphW,
                  glyphH,
                  charCode,
                  fg,
                );
              }
            }
          }
        };
        if (span) drawStamps.push(drawGlyph);
        else drawGlyph();
      }
    }

    drawStamps.forEach(draw => draw());

    const tileColumns = Number(this.getAttribute("tile-columns"));
    const tileWidth = Number.isInteger(tileColumns) && tileColumns > 0 ? tileColumns : this._cols;
    // Gridlines: draw 1px lines at cell boundaries (device-pixel crisp)
    if (this._gridlines !== "off") {
      ctx.strokeStyle = "rgba(255,255,255,0.30)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      const stepX = Math.max(1, Math.floor(Number(this.getAttribute("grid-step-x"))) || 1);
      const stepY = Math.max(1, Math.floor(Number(this.getAttribute("grid-step-y"))) || 1);
      for (let tile = 0; tile < this._cols; tile += tileWidth) {
        const end = Math.min(tile + tileWidth, this._cols);
        for (let col = tile + stepX; col < end; col += stepX) {
          const x = col * cellW + 0.5;
          ctx.moveTo(x, 0);
          ctx.lineTo(x, this._rows * cellH);
        }
      }
      for (let row = stepY; row < this._rows; row += stepY) {
        const y = row * cellH + 0.5;
        ctx.moveTo(0, y);
        ctx.lineTo(this._cols * cellW, y);
      }
      ctx.stroke();
    }

    // Mosaic rules: emphasise every 2nd column and 3rd row, i.e. the teletext cell
    // boundaries, so the 80 × 75 sub-cell layer reads as 40 × 25 characters.
    if (this._gridlines === "mosaic") {
      ctx.strokeStyle = "rgba(0,255,255,0.45)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let col = MOSAIC.cols; col < this._cols; col += MOSAIC.cols) {
        const x = col * cellW + 0.5;
        ctx.moveTo(x, 0);
        ctx.lineTo(x, this._rows * cellH);
      }
      for (let row = MOSAIC.rows; row < this._rows; row += MOSAIC.rows) {
        const y = row * cellH + 0.5;
        ctx.moveTo(0, y);
        ctx.lineTo(this._cols * cellW, y);
      }
      ctx.stroke();
    }

    // Dot overlay: the lattice glyphs are placed on. One sub-cell is 1.5 × 1.67 dots,
    // so these lines deliberately fall between sub-cell boundaries.
    if (this._dotOverlay) {
      ctx.strokeStyle = "rgba(0,255,255,0.22)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let dot = 1; dot < LAYER_DOTS.cols; dot++) {
        const x = (dot / LAYER_DOTS.cols) * this._cols * cellW + 0.5;
        ctx.moveTo(x, 0);
        ctx.lineTo(x, this._rows * cellH);
      }
      for (let dot = 1; dot < LAYER_DOTS.rows; dot++) {
        const y = (dot / LAYER_DOTS.rows) * this._rows * cellH + 0.5;
        ctx.moveTo(0, y);
        ctx.lineTo(this._cols * cellW, y);
      }
      ctx.stroke();
    }

    if (tileWidth < this._cols) {
      ctx.strokeStyle = getComputedStyle(this).getPropertyValue("--usx-color-primary").trim() || "#00aaff";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let col = tileWidth; col < this._cols; col += tileWidth) {
        const x = col * cellW + .5;
        ctx.moveTo(x, 0);
        ctx.lineTo(x, this._rows * cellH);
      }
      ctx.stroke();
    }

    if (this._placementOutline) {
      const { x, y, w, h } = this._placementOutline;
      ctx.strokeStyle = getComputedStyle(this).getPropertyValue("--usx-color-accent").trim() || "#00aaff";
      ctx.lineWidth = 1;
      ctx.strokeRect(x * cellW + .5, y * cellH + .5, w * cellW - 1, h * cellH - 1);
    }
  }

  /* ─── Event Handling ──────────────────────────────────────────── */

  private _getCellFromEvent(
    event: MouseEvent,
  ): { col: number; row: number } | null {
    const rect = this._canvas.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;

    // Cell dimensions in CSS pixels (glyph-aligned: width may differ from height)
    const col = Math.floor(x / this._cellWidth);
    const row = Math.floor(y / this._cellHeight);

    if (col >= 0 && col < this._cols && row >= 0 && row < this._rows) {
      return { col, row };
    }
    return null;
  }

  private _onClick(event: MouseEvent): void {
    const cell = this._getCellFromEvent(event);
    if (cell) {
      this.dispatchEvent(
        new CustomEvent("cell-click", {
          detail: cell,
          bubbles: true,
          composed: true,
        }),
      );
    }
  }

  private _onMouseMove(event: MouseEvent): void {
    const cell = this._getCellFromEvent(event);
    if (cell) {
      const prev = this._hoveredCell;
      if (!prev || prev.col !== cell.col || prev.row !== cell.row) {
        this._hoveredCell = cell;
        this.dispatchEvent(
          new CustomEvent("cell-hover", {
            detail: cell,
            bubbles: true,
            composed: true,
          }),
        );
      }
    }
  }

  private _onMouseLeave(): void {
    this._hoveredCell = null;
    this.dispatchEvent(
      new CustomEvent("cell-hover", {
        detail: null,
        bubbles: true,
        composed: true,
      }),
    );
  }
}

/* ─── Registration ─────────────────────────────────────────────── */

// A registered custom element cannot be redefined by a hot module update.
if (import.meta.hot) import.meta.hot.accept(() => window.location.reload());

if (!customElements.get("gridui-canvas")) {
  customElements.define("gridui-canvas", GridUICanvasElement);
}

/* ─── Factory Function ─────────────────────────────────────────── */

/**
 * Create a <gridui-canvas> element with the given options.
 *
 * This is the primary API for Vue/React integration.
 */
export function createGridUICanvas(
  options: {
    cols?: number;
    rows?: number;
    cellSize?: number;
    font?: string;
    /** Draw 1px gridlines at cell boundaries (default false), or "mosaic" to
     *  emphasise the 2 × 3 teletext cell rules over the sub-cell grid. */
    gridlines?: boolean | "mosaic";
    /** Draw the dot lattice (120 × 125 for a layer) over the sub-cell grid. */
    dotOverlay?: boolean;
    /** Colour palette: "pixel" = 32-colour, otherwise 8-colour MODE 7. */
    palette?: string;
    /** Render square cells (glyph fills the square cell) instead of the
     *  glyph's native aspect — used for 16:9 teletext grids. */
    squareCells?: boolean;
    /** Fit to the container at a fractional scale so the grid fills it
     *  exactly (glyphs keep their native aspect). */
    fitExact?: boolean;
  } = {},
): GridUICanvasElement {
  const el = document.createElement("gridui-canvas") as GridUICanvasElement;
  if (options.cols !== undefined) el.setAttribute("cols", String(options.cols));
  if (options.rows !== undefined) el.setAttribute("rows", String(options.rows));
  if (options.cellSize !== undefined)
    el.setAttribute("cell-size", String(options.cellSize));
  if (options.font !== undefined) el.setAttribute("font", options.font);
  if (options.gridlines) {
    el.setAttribute("gridlines", options.gridlines === "mosaic" ? "mosaic" : "");
  }
  if (options.dotOverlay) el.setAttribute("dot-overlay", "");
  if (options.palette !== undefined)
    el.setAttribute("palette", options.palette);
  if (options.squareCells) el.setAttribute("square-cells", "");
  if (options.fitExact) el.setAttribute("fit-exact", "");
  return el;
}
