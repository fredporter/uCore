/**
 * After Hours artwork source for the uCore approvals matrix.
 *
 * The art is not authored here. It comes from the shared fixtures in
 * `uCodePlus/fixtures/teletext/`, and every primitive is drawn with GridCore's own
 * mosaic tools — the same ones the uCodePlus engine uses — so the matrix and the
 * engine cannot drift apart. Duplicated drawing here is how the P302 subject ended
 * up showing the old placeholder while the engine had the dragon.
 *
 * The header layer comes from each fixture's `reference_header` placements, which is
 * also what the engine's parity test checks its masthead reflow against.
 */
import {
  drawMosaicLine,
  drawMosaicRectangle,
  fillMosaicRegion,
  paintMosaicDot,
  stampMosaic,
} from "@udos/gridcore/teletext";
import type { GridBuffer, GridCell } from "@udos/gridcore/buffer/cell";
import { createBuffer } from "@udos/gridcore/buffer/cell";

import fixture300 from "@uCodePlus/fixtures/teletext/p300.json";
import fixture301 from "@uCodePlus/fixtures/teletext/p301.json";
import fixture302 from "@uCodePlus/fixtures/teletext/p302.json";
import fixture303 from "@uCodePlus/fixtures/teletext/p303.json";
import fixture304 from "@uCodePlus/fixtures/teletext/p304.json";
import fixture305 from "@uCodePlus/fixtures/teletext/p305.json";

export const teletextGenerationTask = "after-hours-teletext";
export const teletextGenerationRunner = "teletext-grid";

type Point = [number, number];

export type Primitive =
  | { op: "dot"; at: Point; colour: number; erase?: boolean }
  | { op: "line"; from: Point; to: Point; colour: number; erase?: boolean }
  | { op: "rect"; from: Point; to: Point; colour: number; filled?: boolean; erase?: boolean }
  | { op: "fill"; at: Point; colour: number; erase?: boolean }
  | { op: "stamp"; at: Point; colour: number; rows: string[]; erase?: boolean }
  | { op: "text"; x: number; y: number; value: string; fg?: number };

export interface FixtureArtLayer {
  primitives: Primitive[];
}

export interface TeletextFixture {
  page: number;
  task: string;
  runner: string;
  columns: number;
  rows: number;
  mosaic: { columns: number; rows: number };
  masthead: {
    selector: string;
    service: string;
    page: string;
    title: string;
    status: string;
    clock: string;
  };
  reference_header: Array<{ x: number; y: number; value: string; fg: number }>;
  scene?: FixtureArtLayer;
  subject?: FixtureArtLayer;
}

export type LayerId = "header" | "scene" | "subject";
export type GridLayer = { id: LayerId; cells: Array<{ x: number; y: number; cell: GridCell }> };

const fixtures = [
  fixture300,
  fixture301,
  fixture302,
  fixture303,
  fixture304,
  fixture305,
] as unknown as TeletextFixture[];

export const teletextPages = Object.fromEntries(
  fixtures.map((fixture) => [fixture.page, { title: fixture.masthead.title }]),
) as Record<number, { title: string }>;

export type GenerationPage = number;

const columns = 80;
const rows = 24;
const DEFAULT_FG = 7;

function point([x, y]: Point) {
  return { x, y };
}

/** A stamp authored as rows: GridCore indexes its pixels as `y * width + x`. */
function stampOf(stampRows: string[]) {
  const width = Math.max(0, ...stampRows.map((row) => row.length));
  return {
    width,
    height: stampRows.length,
    pixels: stampRows.flatMap((row) =>
      Array.from({ length: width }, (_, index) => row[index] === "#"),
    ),
  };
}

function writeText(buffer: GridBuffer, x: number, y: number, value: string, fg = DEFAULT_FG) {
  Array.from(value).forEach((char, offset) => {
    if (char !== " ") buffer[y][x + offset] = { char, fg, bg: 0 };
  });
}

function toLayer(id: LayerId, buffer: GridBuffer): GridLayer {
  return {
    id,
    cells: buffer.flatMap((row, y) =>
      row.flatMap((cell, x) =>
        cell.char === " " && !cell.mosaic ? [] : [{ x, y, cell: { ...cell } }],
      ),
    ),
  };
}

function drawArt(id: LayerId, layer: FixtureArtLayer | undefined): GridLayer {
  const buffer = createBuffer(columns, rows);
  for (const step of layer?.primitives ?? []) {
    // Text addresses cells; everything else paints mosaic dots.
    if (step.op === "text") {
      writeText(buffer, step.x, step.y, step.value, step.fg);
      continue;
    }

    const paint = { colour: step.colour, erase: step.erase };
    switch (step.op) {
      case "dot":
        paintMosaicDot(buffer, step.at[0], step.at[1], paint);
        break;
      case "line":
        drawMosaicLine(buffer, point(step.from), point(step.to), paint);
        break;
      case "rect":
        drawMosaicRectangle(buffer, point(step.from), point(step.to), paint, Boolean(step.filled));
        break;
      case "fill":
        fillMosaicRegion(buffer, point(step.at), paint);
        break;
      case "stamp":
        stampMosaic(buffer, point(step.at), stampOf(step.rows), paint);
        break;
    }
  }
  return toLayer(id, buffer);
}

function drawHeader(fixture: TeletextFixture): GridLayer {
  const buffer = createBuffer(columns, rows);
  for (const field of fixture.reference_header) {
    writeText(buffer, field.x, field.y, field.value, field.fg);
  }
  return toLayer("header", buffer);
}

export function runTeletextGeneration(page: GenerationPage) {
  const fixture = fixtures.find((entry) => entry.page === page);
  if (!fixture) throw new Error(`After Hours has no page ${page}`);

  return {
    version: 1,
    task: teletextGenerationTask,
    runner: teletextGenerationRunner,
    page: fixture.page,
    columns,
    rows,
    mosaic: fixture.mosaic,
    layers: [
      drawHeader(fixture),
      drawArt("scene", fixture.scene),
      drawArt("subject", fixture.subject),
    ],
  };
}

export function composeTeletextGeneration(layers: readonly GridLayer[]): GridBuffer {
  const buffer = createBuffer(columns, rows);
  for (const layer of layers) {
    for (const { x, y, cell } of layer.cells) buffer[y][x] = { ...cell };
  }
  return buffer;
}
