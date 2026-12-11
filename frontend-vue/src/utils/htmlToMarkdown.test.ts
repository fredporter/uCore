// @vitest-environment jsdom

import { describe, expect, it } from "vitest";
import { htmlToMarkdown } from "./htmlToMarkdown";

describe("htmlToMarkdown", () => {
  it("preserves headings, emphasis, links and lists from a news article", () => {
    const html = `<!doctype html><html><head><title>Story · Site</title></head><body>
      <nav>Home | Ads</nav>
      <article>
        <h2>Main point</h2>
        <p>Some <strong>bold</strong> and <em>italic</em> text with a
        <a href="https://example.com/more">link</a>.</p>
        <ul><li>First</li><li>Second</li></ul>
      </article>
    </body></html>`;
    const md = htmlToMarkdown(html);
    expect(md).toContain("## Main point");
    expect(md).toContain("**bold**");
    expect(md).toContain("_italic_");
    expect(md).toContain("[link](https://example.com/more)");
    expect(md).toContain("- First");
    expect(md).not.toContain("Home | Ads");
    expect(md).not.toContain("Story · Site");
  });

  it("converts tables and code blocks on a docs page", () => {
    const html = `<main>
      <h3>Install</h3>
      <pre><code class="language-bash">npm install demo\n</code></pre>
      <table>
        <thead><tr><th>Option</th><th>Default</th></tr></thead>
        <tbody><tr><td>port</td><td>8080</td></tr></tbody>
      </table>
    </main>`;
    const md = htmlToMarkdown(html);
    expect(md).toContain("### Install");
    expect(md).toContain("```bash");
    expect(md).toContain("npm install demo");
    expect(md).toContain("| Option | Default |");
    expect(md).toContain("| --- | --- |");
    expect(md).toContain("| port | 8080 |");
  });

  it("keeps images with alt text and handles a missing src", () => {
    const md = htmlToMarkdown(
      `<article><p>Chart:</p><img src="https://cdn.example.com/c.png" alt="Growth chart"><img alt="no src"></article>`,
    );
    expect(md).toContain("![Growth chart](https://cdn.example.com/c.png)");
    expect(md).toContain("![image]()");
  });

  it("returns an empty string for empty input (callers fall back to text)", () => {
    expect(htmlToMarkdown("")).toBe("");
    expect(htmlToMarkdown("<script>only chrome</script>")).toBe("");
  });
});
