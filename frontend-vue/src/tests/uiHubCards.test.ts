// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

import { cardDestination, matchCard, type UiHubCard } from "../api/uiHubCards";

const social: UiHubCard = {
  schema: "udos.ui-hub-card/1",
  id: "udos-social",
  title: "Social",
  icon: "campaign",
  kind: "external",
  route: "/social",
  aliases: ["/social"],
  target: "https://usocialfeed.example.workers.dev",
};

const studio: UiHubCard = {
  ...social,
  id: "udos-social-studio",
  title: "Social Studio",
  route: "/social/studio",
  aliases: [],
};

describe("matchCard", () => {
  it("matches the card's own route", () => {
    expect(matchCard([social], "/social")?.card.id).toBe("udos-social");
  });

  it("matches a deeper path and reports what is left", () => {
    const match = matchCard([social], "/social/posts");
    expect(match?.card.id).toBe("udos-social");
    expect(match?.rest).toBe("/posts");
  });

  it("does not match a sibling path with the same prefix", () => {
    expect(matchCard([social], "/socialite")).toBeNull();
  });

  it("does not match the root or an unrelated path", () => {
    expect(matchCard([social], "/")).toBeNull();
    expect(matchCard([social], "/workflow")).toBeNull();
  });

  it("prefers the longest route", () => {
    const match = matchCard([social, studio], "/social/studio/drafts");
    expect(match?.card.id).toBe("udos-social-studio");
    expect(match?.rest).toBe("/drafts");
  });

  it("ignores a trailing slash on the request", () => {
    expect(matchCard([social], "/social/")?.card.id).toBe("udos-social");
  });

  it("matches through an alias", () => {
    const aliased: UiHubCard = { ...social, route: "/feed", aliases: ["/social"] };
    expect(matchCard([aliased], "/social/posts")?.card.id).toBe("udos-social");
  });

  it("finds nothing in an empty lane", () => {
    expect(matchCard([], "/social")).toBeNull();
  });
});

describe("cardDestination", () => {
  it("drops the card's own segment and keeps the deep link", () => {
    const match = matchCard([social], "/social/posts");
    expect(
      cardDestination(match!.card, match!.rest, "?tab=scheduled", "#top"),
    ).toBe("https://usocialfeed.example.workers.dev/posts?tab=scheduled#top");
  });

  it("sends the bare route to the instance root", () => {
    const match = matchCard([social], "/social");
    expect(cardDestination(match!.card, match!.rest)).toBe(
      "https://usocialfeed.example.workers.dev",
    );
  });

  it("does not double a trailing slash on the target", () => {
    const trailing = { ...social, target: "https://usocialfeed.example.workers.dev/" };
    expect(cardDestination(trailing, "/posts")).toBe(
      "https://usocialfeed.example.workers.dev/posts",
    );
  });

describe("fetchUiHubCards unavailable lane", () => {
  it("flags an HTTP failure as unavailable, not as an empty install", async () => {
    const { fetchUiHubCards, resetUiHubCardsCache } = await import("../api/uiHubCards");
    resetUiHubCardsCache();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("nope", { status: 503 })));
    const report = await fetchUiHubCards(true);
    expect(report.unavailable).toBe(true);
    expect(report.cards).toEqual([]);
    vi.unstubAllGlobals();
    resetUiHubCardsCache();
  });

  it("flags a network failure as unavailable", async () => {
    const { fetchUiHubCards, resetUiHubCardsCache } = await import("../api/uiHubCards");
    resetUiHubCardsCache();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    const report = await fetchUiHubCards(true);
    expect(report.unavailable).toBe(true);
    expect(report.cards).toEqual([]);
    vi.unstubAllGlobals();
    resetUiHubCardsCache();
  });

  it("marks an answered report as available with the Social card intact", async () => {
    const { fetchUiHubCards, resetUiHubCardsCache } = await import("../api/uiHubCards");
    resetUiHubCardsCache();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ cards: [social], invalid: [], conflicts: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
    const report = await fetchUiHubCards(true);
    expect(report.unavailable).toBe(false);
    expect(report.cards.map((card) => card.id)).toEqual(["udos-social"]);
    vi.unstubAllGlobals();
    resetUiHubCardsCache();
  });
});

});
