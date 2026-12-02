/**
 * Layer link authoring — the parts of the Links panel that do not need Vue.
 *
 * The rules themselves live in GridCore (`@udos/gridcore/layers/edge-links`): which
 * edges may meet, how long an edge is, and what an offset means. This module only
 * decides what a draft link is drawn from when the panel opens, rejects an edge that is
 * already in use, and words a link for display.
 */
import {
  EDGES,
  OPPOSITE,
  edgeLength,
  linkFor,
  validateEdgeLink,
  type Edge,
  type EdgeLink,
} from "@udos/gridcore/layers/edge-links";
import { WORLD_GRID_COLS, WORLD_GRID_ROWS } from "@udos/gridcore/world";

export interface LinkableGrid {
  address: string;
  name: string;
}

const GRID = { cols: WORLD_GRID_COLS, rows: WORLD_GRID_ROWS };

/** The largest offset an edge can take and still share a cell. */
export function maxOffset(edge: Edge): number {
  return edgeLength(edge, GRID) - 1;
}

export function nameOf(grids: readonly LinkableGrid[], address: string): string {
  return grids.find((grid) => grid.address === address)?.name ?? address;
}

/** How a link reads in the panel. */
export function describeLink(grids: readonly LinkableGrid[], link: EdgeLink): string {
  return `${nameOf(grids, link.from.layer)} ${link.from.edge} ↔ ${nameOf(grids, link.to.layer)} ${link.to.edge} · offset ${link.offset}`;
}

/**
 * The defaults that make the common case one click: the reciprocal edge is preselected,
 * because east meeting west is what almost every seam is.
 */
export function draftDefaults(
  grids: readonly LinkableGrid[],
  links: readonly EdgeLink[],
  activeAddress?: string | null,
): { fromLayer: string; fromEdge: Edge; toLayer: string; toEdge: Edge; offset: number } {
  const from = grids.find((grid) => grid.address === activeAddress) ?? grids[0];
  const to = grids.find((grid) => grid.address !== from?.address) ?? from;
  if (!from || !to) {
    return { fromLayer: "", fromEdge: "east", toLayer: "", toEdge: "west", offset: 0 };
  }
  const fromEdge = EDGES.find((edge) => !linkFor(links, from.address, edge)) ?? "east";
  return {
    fromLayer: from.address,
    fromEdge,
    toLayer: to.address,
    toEdge: OPPOSITE[fromEdge],
    offset: 0,
  };
}

/**
 * A draft link, or the reason it cannot be added. `validateEdgeLink` catches the shape
 * of the seam; the edge-in-use check needs the whole set, so it lives here.
 */
export function draftLink(input: {
  grids: readonly LinkableGrid[];
  links: readonly EdgeLink[];
  fromLayer: string;
  fromEdge: Edge;
  toLayer: string;
  toEdge: Edge;
  offset: number;
}): { link: EdgeLink } | { problem: string } {
  if (input.grids.length < 2) return { problem: "A seam needs two grids." };

  const link: EdgeLink = {
    from: { layer: input.fromLayer, edge: input.fromEdge },
    to: { layer: input.toLayer, edge: input.toEdge },
    offset: input.offset,
  };
  if (!link.from.layer || !link.to.layer) return { problem: "Choose a grid on both sides." };

  const [problem] = validateEdgeLink(link, GRID, input.grids.map((grid) => grid.address));
  if (problem) return { problem: problem.charAt(0).toUpperCase() + problem.slice(1) };

  for (const end of [link.from, link.to]) {
    if (linkFor(input.links, end.layer, end.edge)) {
      return { problem: `${nameOf(input.grids, end.layer)} ${end.edge} is already linked.` };
    }
  }
  return { link };
}
