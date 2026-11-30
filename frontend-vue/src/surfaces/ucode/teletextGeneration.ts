import { drawMosaicLine } from "@udos/gridcore/teletext";
import type { GridBuffer, GridCell } from "@udos/gridcore/buffer/cell";
import { createBuffer } from "../../grid-core/buffer";

export const teletextGenerationTask = "after-hours-teletext";
export const teletextGenerationRunner = "teletext-grid";
export const teletextPages = {
  301: { title: "FREE FLIGHT", status: "FUEL 03" },
  302: { title: "WRONG DOOR", status: "DEPTH 07" },
};
export type GenerationPage = keyof typeof teletextPages;
export type LayerId = "header" | "scene" | "subject";
type GridLayer = { id: LayerId; cells: Array<{ x: number; y: number; cell: GridCell }> };

const columns = 80;
const rows = 24;

export function runTeletextGeneration(page: GenerationPage) {
  function layer(id: LayerId, draw: (buffer: GridBuffer) => void): GridLayer {
    const buffer = createBuffer(columns, rows);
    draw(buffer);
    return {
      id,
      cells: buffer.flatMap((row, y) => row.flatMap((cell, x) =>
        cell.char === " " && !cell.mosaic ? [] : [{ x, y, cell }],
      )),
    };
  }

  function text(buffer: GridBuffer, x: number, y: number, value: string, fg = 7) {
    Array.from(value).forEach((char, offset) => {
      if (char !== " ") buffer[y][x + offset] = { char, fg, bg: 0 };
    });
  }

  function line(buffer: GridBuffer, x: number, y: number, endX: number, endY: number, colour: number) {
    drawMosaicLine(buffer, { x, y }, { x: endX, y: endY }, { colour });
  }

  const layers = [
    layer("header", (buffer) => {
      text(buffer, 0, 0, `P${page}`, 3);
      text(buffer, 5, 0, "AFTER HOURS", 6);
      text(buffer, 21, 0, String(page));
      text(buffer, 26, 0, teletextPages[page].title);
      text(buffer, 50, 0, teletextPages[page].status, 3);
      text(buffer, 68, 0, "SAT 00:13/08");
    }),
    layer("scene", (buffer) => {
      if (page === 301) {
        line(buffer, 0, 67, 50, 59, 6);
        line(buffer, 50, 59, 109, 59, 6);
        line(buffer, 109, 59, 159, 67, 6);
      } else {
        [
          "          +-------------+",
          "          | D           |",
          "@d........+       ?     |",
          "          +-------------+",
        ].forEach((row, index) => text(buffer, 5, 9 + index, row, 6));
      }
    }),
    layer("subject", (buffer) => {
      if (page === 301) {
        text(buffer, 45, 8, "██");
        text(buffer, 44, 9, "▄██▄");
        text(buffer, 45, 10, "██");
        text(buffer, 45, 11, "▌▐");
      } else {
        line(buffer, 90, 49, 119, 27, 1);
        line(buffer, 119, 27, 144, 44, 1);
        line(buffer, 144, 44, 155, 44, 1);
        line(buffer, 155, 48, 133, 53, 1);
        line(buffer, 133, 53, 108, 53, 1);
        text(buffer, 70, 13, "█", 3);
      }
    }),
  ];

  return {
    version: 1,
    task: teletextGenerationTask,
    runner: teletextGenerationRunner,
    page,
    columns,
    rows,
    mosaic: { columns: 2, rows: 3 },
    layers,
  };
}

export function composeTeletextGeneration(layers: readonly GridLayer[]): GridBuffer {
  const buffer = createBuffer(columns, rows);
  for (const layer of layers) {
    for (const { x, y, cell } of layer.cells) buffer[y][x] = { ...cell };
  }
  return buffer;
}
