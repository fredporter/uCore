import { describe, expect, it } from "vitest";
import type { EdgeLink } from "@udos/gridcore/layers/edge-links";
import { describeLink, draftDefaults, draftLink, maxOffset, nameOf, type LinkableGrid } from "./layerLinks";

const grids: LinkableGrid[] = [
  { address: "L200-5533", name: "World overview" },
  { address: "L200-0033", name: "Moon" },
];

const seam: EdgeLink = {
  from: { layer: "L200-5533", edge: "east" },
  to: { layer: "L200-0033", edge: "west" },
  offset: 5,
};

describe("layer link authoring", () => {
  it("takes edge lengths from the lattice, not from constants", () => {
    expect(maxOffset("north")).toBe(79);
    expect(maxOffset("south")).toBe(79);
    expect(maxOffset("east")).toBe(95);
    expect(maxOffset("west")).toBe(95);
  });

  it("falls back to the address when a grid has no name", () => {
    expect(nameOf(grids, "L200-5533")).toBe("World overview");
    expect(nameOf(grids, "L200-FFFF")).toBe("L200-FFFF");
  });

  it("reads a link out with names and the offset", () => {
    expect(describeLink(grids, seam)).toBe("World overview east ↔ Moon west · offset 5");
  });

  it("opens on the active grid, the first free edge and its reciprocal", () => {
    expect(draftDefaults(grids, [], "L200-0033")).toEqual({
      fromLayer: "L200-0033",
      fromEdge: "north",
      toLayer: "L200-5533",
      toEdge: "south",
      offset: 0,
    });
  });

  it("skips an edge that is already taken", () => {
    const taken: EdgeLink[] = [
      { from: { layer: "L200-5533", edge: "north" }, to: { layer: "L200-0033", edge: "south" }, offset: 0 },
      seam,
    ];
    expect(draftDefaults(grids, taken, "L200-5533")).toMatchObject({ fromEdge: "south", toEdge: "north" });
  });

  it("has no defaults when a grid is alone", () => {
    expect(draftDefaults([], [])).toEqual({ fromLayer: "", fromEdge: "east", toLayer: "", toEdge: "west", offset: 0 });
    expect(draftDefaults([grids[0]], [])).toMatchObject({ fromLayer: "L200-5533", toLayer: "L200-5533" });
  });

  it("accepts a reciprocal seam", () => {
    expect(draftLink({ grids, links: [], fromLayer: "L200-5533", fromEdge: "east", toLayer: "L200-0033", toEdge: "west", offset: 5 }))
      .toEqual({ link: seam });
  });

  it("explains why a seam cannot be added", () => {
    const problemOf = (input: Parameters<typeof draftLink>[0]) => {
      const result = draftLink(input);
      return "problem" in result ? result.problem : "";
    };

    expect(problemOf({ grids: [grids[0]], links: [], fromLayer: "L200-5533", fromEdge: "east", toLayer: "L200-5533", toEdge: "west", offset: 0 }))
      .toBe("A seam needs two grids.");
    expect(problemOf({ grids, links: [], fromLayer: "L200-5533", fromEdge: "east", toLayer: "L200-5533", toEdge: "west", offset: 0 }))
      .toBe("A layer cannot link to itself");
    expect(problemOf({ grids, links: [], fromLayer: "L200-5533", fromEdge: "east", toLayer: "L200-0033", toEdge: "north", offset: 0 }))
      .toBe("East must meet west, not north");
    expect(problemOf({ grids, links: [], fromLayer: "L200-5533", fromEdge: "east", toLayer: "L200-0033", toEdge: "west", offset: 96 }))
      .toBe("Offset 96 leaves no shared edge (length 96)");
    expect(problemOf({ grids, links: [seam], fromLayer: "L200-5533", fromEdge: "east", toLayer: "L200-0033", toEdge: "west", offset: 0 }))
      .toBe("World overview east is already linked.");
  });
});
