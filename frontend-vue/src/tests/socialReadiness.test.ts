import { describe, expect, it } from "vitest";
import { socialReadiness, type SocialWorkspace } from "../api/social";

function workspace(overrides: Partial<SocialWorkspace> = {}): SocialWorkspace {
  return {
    name: "fred-porter",
    account_id: "e3fed086f7fc46f2c5b4907aec90cf87",
    worker: "usocial",
    url: "https://usocial.fredporter.workers.dev",
    profile: "",
    has_key: false,
    has_api_key: false,
    vault: "/Users/fredbook/Documents/Shared/social-feed-vault",
    feed: {
      title: "Fred Porter",
      description: "",
      language: "en",
      tags: [],
      cta: { label: "", url: "" },
    },
    feed_url: "/api/system/social/workspaces/fred-porter/feed.json",
    ...overrides,
  };
}

describe("socialReadiness", () => {
  it("treats both workspaces identically for the same state", () => {
    const fred = socialReadiness(workspace());
    const fitzroy = socialReadiness(
      workspace({
        name: "fitzroy-st-theatre",
        url: "https://usocial.fitzroysttheatre.workers.dev",
        has_key: true,
        vault: "/Users/fredbook/Documents/Shared/fitzroy-st-theatre-social",
        feed: {
          title: "Fitzroy St Theatre",
          description: "",
          language: "en",
          tags: [],
          cta: { label: "", url: "" },
        },
      }),
    );
    expect(fred.remaining).toBe(2);
    expect(fitzroy.remaining).toBe(1);
    expect(fred.complete).toBe(false);
    expect(fitzroy.complete).toBe(false);
  });

  it("reports complete only when every required item is present", () => {
    const ready = socialReadiness(
      workspace({
        has_key: true,
        has_api_key: true,
        feed: {
          title: "Fred Porter",
          description: "Notes and performances.",
          language: "en",
          tags: ["notes"],
          cta: { label: "Visit", url: "https://example.com" },
        },
      }),
    );
    expect(ready.remaining).toBe(0);
    expect(ready.complete).toBe(true);
    expect(socialReadiness(workspace({ has_key: true, has_api_key: true }), "media").remaining).toBe(0);
  });

  it("media story requires the API key, vault and URL only", () => {
    const media = socialReadiness(workspace(), "media");
    expect(media.remaining).toBe(1);
    expect(media.apiKey).toBe(false);
    expect(media.vault).toBe(true);
    expect(media.url).toBe(true);
  });
});
