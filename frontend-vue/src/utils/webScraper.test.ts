// @vitest-environment jsdom

import { describe, expect, it } from "vitest";
import { buildResearchDocument, scrapedMarkdown, type ScrapedContent } from "./webScraper";

const card = {
  title: "Card Title",
  description: "Card description.",
  url: "https://example.com/story",
  tags: ["research"],
};

describe("webScraper formatted import", () => {
  it("converts scraped HTML to formatted markdown in the research document", () => {
    const scraped: ScrapedContent = {
      title: "Scraped Title",
      description: "Scraped description.",
      url: card.url,
      text: "plain fallback text",
      html: "<article><h2>Key point</h2><p>With <strong>bold</strong> text.</p></article>",
    };
    const doc = buildResearchDocument(card, scraped);
    expect(doc.content).toContain('title: "Scraped Title"');
    expect(doc.content).toContain("## Key point");
    expect(doc.content).toContain("**bold**");
    expect(doc.content).not.toContain("plain fallback text");
    expect(doc.filename).toBe("scraped-title.md");
  });

  it("falls back to plain text when HTML conversion yields nothing", () => {
    const scraped: ScrapedContent = {
      title: "T", description: "D", url: card.url,
      text: "plain extracted text", html: "<script>chrome only</script>",
    };
    expect(scrapedMarkdown(scraped)).toBe("plain extracted text");
    expect(buildResearchDocument(card, scraped).content).toContain("plain extracted text");
  });

  it("falls back to link + description when the scrape failed entirely", () => {
    const doc = buildResearchDocument(card, null);
    expect(doc.content).toContain("Card description.");
    expect(doc.content).toContain("[example.com](https://example.com/story)");
    expect(doc.content).toContain("_Open original for full content._");
    expect(scrapedMarkdown(null)).toBe("");
  });
});
