import { expect, test, type Page } from "@playwright/test";

/**
 * Narrow tab-strip reveal regression (a10c2, Safari review 2026-11-28).
 *
 * SurfaceTabNav is a single-row inner scroller: at 390px the selected tab
 * must be revealed inside the strip viewport with `aria-current="page"`
 * and no page-level horizontal overflow. This pins the behaviour first
 * fixed for the retired `/engineering?section=grid-recipes` deep link;
 * the live surfaces that carry the same risk today are `/ucode` (deep
 * Tools tab, compact icon mode) and `/system` (last tab uSocial in
 * labelled mode). The committed Playwright config defines only a
 * chromium project; run the WebKit (Safari engine) build with a
 * temporary config that swaps the browser name, e.g.:
 *
 *   sed 's/browserName: "chromium"/browserName: "webkit"/' \
 *     playwright.config.ts > /tmp/playwright.webkit.config.ts
 *   npx playwright test e2e/surface-tab-strip.spec.ts -c /tmp/playwright.webkit.config.ts
 *
 * Bounding-box assertions are engine-independent; both engines pass.
 */

const STRIP = ".surface-tab-nav";
const LINK = ".surface-tab-nav__link";

async function selectedBox(page: Page, label: string) {
  const link = page.locator(LINK, { hasText: label }).first();
  await expect(link).toHaveAttribute("aria-current", "page");
  const stripBox = await page.locator(STRIP).boundingBox();
  expect(stripBox, "tab strip rendered").not.toBeNull();
  const box = await link.boundingBox();
  expect(box, `${label} has a box`).not.toBeNull();
  return { stripBox: stripBox!, box: box! };
}

function inside(box: { x: number; width: number }, strip: { x: number; width: number }) {
  return box.x >= strip.x - 1 && box.x + box.width <= strip.x + strip.width + 1;
}

test.describe("narrow SurfaceTabNav reveal", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("ucode deep-linked Tools tab is revealed at 390px with no page overflow", async ({ page }) => {
    await page.goto("/ucode/?tab=tools");
    await expect(page.locator(LINK).filter({ hasText: "Tools" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await expect
      .poll(
        async () => {
          const { stripBox, box } = await selectedBox(page, "Tools");
          return inside(box, stripBox);
        },
        { timeout: 10_000, message: "Tools tab inside the strip viewport" },
      )
      .toBe(true);
    await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  });

  test("system last tab is revealed at 390px with no page overflow", async ({ page }) => {
    await page.goto("/system?tab=social-connect");
    await expect(page.locator(LINK).filter({ hasText: "uSocial" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await expect
      .poll(
        async () => {
          const { stripBox, box } = await selectedBox(page, "uSocial");
          return inside(box, stripBox);
        },
        { timeout: 10_000, message: "uSocial tab inside the strip viewport" },
      )
      .toBe(true);
    await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  });

  test("workflow selected tab and dashboard first tab are revealed at 390px", async ({ page }) => {
    await page.goto("/workflow?tab=skills");
    await expect(page.locator(LINK).filter({ hasText: "Skills" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await expect
      .poll(
        async () => {
          const { stripBox, box } = await selectedBox(page, "Skills");
          return inside(box, stripBox);
        },
        { timeout: 10_000, message: "Skills tab inside the strip viewport" },
      )
      .toBe(true);
    await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);

    await page.goto("/");
    const { stripBox, box } = await selectedBox(page, "Dashboard");
    expect(inside(box, stripBox)).toBe(true);
    await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  });

  test("desktop 1280px shows no overflow fades and the first tab visible", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/ucode/?tab=terminal");
    const strip = page.locator(STRIP);
    await expect(strip).toBeVisible();
    await expect(strip).not.toHaveAttribute("data-overflow-start", "true");
    await expect(strip).not.toHaveAttribute("data-overflow-end", "true");
    const firstBox = await page.locator(LINK).first().boundingBox();
    const stripBox = await strip.boundingBox();
    expect(firstBox).not.toBeNull();
    expect(stripBox).not.toBeNull();
    expect(inside(firstBox!, stripBox!)).toBe(true);
    await expect(page.locator(LINK).filter({ hasText: "Terminal" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });
});
