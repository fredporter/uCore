import { describe, expect, it } from "vitest";
import type { EdgeLink } from "@udos/gridcore/layers/edge-links";
import { describeLink, draftDefaults, draftLink, maxOffset, nameOf, type LinkableGrid } from "./layerLinks";

const grids: LinkableGrid[] = [
  { address: "EARTH:L200", name: "World overview" },
  { address: "MOON:L200", name: "Moon" },
];

const seam: EdgeLink = {
  from: { layer: "EARTH:L200", edge: "east" },
  to: { layer: "MOON:L200", edge: "west" },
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
    expect(nameOf(grids, "EARTH:L200")).toBe("World overview");
    expect(nameOf(grids, "EARTH:L200-0")).toBe("EARTH:L200-0");
  });

  it("reads a link out with names and the offset", () => {
    expect(describeLink(grids, seam)).toBe("World overview east ↔ Moon west · offset 5");
  });

  it("opens on the active grid, the first free edge and its reciprocal", () => {
    expect(draftDefaults(grids, [], "MOON:L200")).toEqual({
      fromLayer: "MOON:L200",
      fromEdge: "north",
      toLayer: "EARTH:L200",
      toEdge: "south",
      offset: 0,
    });
  });

  it("skips an edge that is already taken", () => {
    const taken: EdgeLink[] = [
      { from: { layer: "EARTH:L200", edge: "north" }, to: { layer: "MOON:L200", edge: "south" }, offset: 0 },
      seam,
    ];
    expect(draftDefaults(grids, taken, "EARTH:L200")).toMatchObject({ fromEdge: "south", toEdge: "north" });
  });

  it("has no defaults when a grid is alone", () => {
    expect(draftDefaults([], [])).toEqual({ fromLayer: "", fromEdge: "east", toLayer: "", toEdge: "west", offset: 0 });
    expect(draftDefaults([grids[0]], [])).toMatchObject({ fromLayer: "EARTH:L200", toLayer: "EARTH:L200" });
  });

  it("accepts a reciprocal seam", () => {
    expect(draftLink({ grids, links: [], fromLayer: "EARTH:L200", fromEdge: "east", toLayer: "MOON:L200", toEdge: "west", offset: 5 }))
      .toEqual({ link: seam });
  });

  it("explains why a seam cannot be added", () => {
    const problemOf = (input: Parameters<typeof draftLink>[0]) => {
      const result = draftLink(input);
      return "problem" in result ? result.problem : "";
    };

    expect(problemOf({ grids: [grids[0]], links: [], fromLayer: "EARTH:L200", fromEdge: "east", toLayer: "EARTH:L200", toEdge: "west", offset: 0 }))
      .toBe("A seam needs two grids.");
    expect(problemOf({ grids, links: [], fromLayer: "EARTH:L200", fromEdge: "east", toLayer: "EARTH:L200", toEdge: "west", offset: 0 }))
      .toBe("A layer cannot link to itself");
    expect(problemOf({ grids, links: [], fromLayer: "EARTH:L200", fromEdge: "east", toLayer: "MOON:L200", toEdge: "north", offset: 0 }))
      .toBe("East must meet west, not north");
    expect(problemOf({ grids, links: [], fromLayer: "EARTH:L200", fromEdge: "east", toLayer: "MOON:L200", toEdge: "west", offset: 96 }))
      .toBe("Offset 96 leaves no shared edge (length 96)");
    expect(problemOf({ grids, links: [seam], fromLayer: "EARTH:L200", fromEdge: "east", toLayer: "MOON:L200", toEdge: "west", offset: 0 }))
      .toBe("World overview east is already linked.");
  });
});
