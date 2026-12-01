import { expect, test } from "@playwright/test";

/**
 * Golden-image verification for the GridCore character catalogue renderer.
 *
 * Each test navigates to the uCode surface, opens the Glyphs tab, and
 * screenshots the visible `<gridui-canvas>`. Baselines live in
 * `test/golden/` (see `playwright.config.ts` `snapshotDir`).
 */

function visibleCanvas(page: import("@playwright/test").Page) {
  return page
    .locator("gridui-canvas")
    .filter({ visible: true })
    .first()
    .locator("canvas");
}

async function openGlyphsTab(page: import("@playwright/test").Page) {
  await page.goto("/ucode/");
  await page
    .locator(".surface-tab-nav__link")
    .filter({ hasText: "Glyphs" })
    .click();
  await page.waitForTimeout(600);
}

async function openTeletextPage(
  page: import("@playwright/test").Page,
  pageNumber: number,
) {
  await page.addInitScript(() => {
    const FixedDate = class extends Date {
      constructor(...args: ConstructorParameters<typeof Date>) {
        super(...(args.length ? args : ["2026-08-28T09:30:00+08:00"]));
      }
      static now() {
        return new Date("2026-08-28T09:30:00+08:00").valueOf();
      }
    };
    window.Date = FixedDate as DateConstructor;
  });
  await page.goto("/ucode/?tab=teletext");
  const viewport = page.getByRole("region", { name: "uCode — Teletext viewport" });
  for (const digit of String(pageNumber)) await viewport.press(digit);
  await page.waitForTimeout(300);
}

test("character catalogue renders the square terminal register", async ({ page }) => {
  await openGlyphsTab(page);
  // Default font is Terminal 8×8 (pressstart2p).
  await expect(visibleCanvas(page)).toHaveScreenshot("glyphs-terminal.png");
});

test("character catalogue renders the rectangular reading register", async ({ page }) => {
  await openGlyphsTab(page);
  await page
    .getByRole("button", { name: "Teletext", exact: true })
    .click();
  await page.waitForTimeout(600);
  await expect(visibleCanvas(page)).toHaveScreenshot("glyphs-bedstead.png");
});

for (const [pageNumber, image] of [
  [102, "teletext-data.png"],
  [103, "teletext-map.png"],
  [104, "teletext-graphics.png"],
] as const) {
  test(`Teletext page ${pageNumber} matches its editorial golden`, async ({ page }) => {
    await openTeletextPage(page, pageNumber);
    await expect(visibleCanvas(page)).toHaveScreenshot(image);
  });
}

test("Teletext touch keypad resolves and dismisses a page number", async ({ page }) => {
  await page.setViewportSize({ width: 430, height: 760 });
  await openTeletextPage(page, 100);
  await page.getByRole("button", { name: "Controls" }).click();
  await page.getByRole("button", { name: "Keypad" }).click();
  await page.getByRole("button", { name: "Enter page digit 1" }).click();
  await page.getByRole("button", { name: "Enter page digit 0" }).click();
  await page.getByRole("button", { name: "Enter page digit 3" }).click();
  await expect(page.locator("#teletext-keypad")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reader" })).toHaveCount(0);
});

const softwareCatalogueFixture = {
  format: "ucode-library/1",
  titles: [
    {
      id: "apple-panic",
      title: "Apple Panic",
      summary: "A compact platform game adapted for experimentation.",
      year: 1981,
      platform: "uCode / BBC BASIC",
      status: "configured",
      treatment: "adapted",
      runtime: "bbc-console",
      entry: "programs/apple-panic/src/apple_panic.bbc",
      mediaPolicy: "catalogue-owned",
      lensCoverage: "state-observed",
      skins: ["retro-pixel", "teletext-classic"],
      controls: ["keyboard", "pointer", "touch-equivalent"],
      available: true,
      launchable: true,
    },
    {
      id: "elite",
      title: "Elite",
      summary: "A legacy-capsule research record.",
      year: 1984,
      platform: "BBC Micro",
      status: "research",
      treatment: "enhanced",
      runtime: "bbc-emulator",
      entry: "programs/elite/elite.ssd",
      mediaPolicy: "user-supplied",
      lensCoverage: "state-observed",
      skins: ["original", "corrected", "enhanced-wireframe"],
      controls: ["bbc-keyboard", "modern-gamepad"],
      available: false,
      launchable: false,
    },
  ],
};

async function mockSoftwareLibrary(page: import("@playwright/test").Page) {
  await page.addInitScript(() => localStorage.setItem("ucore-dev-mode", "off"));
  await page.route("**/api/ucode/library", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(softwareCatalogueFixture) }),
  );
  await page.route("**/api/ucode/library/apple-panic/launch", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        launchable: true,
        runtime: "terminal",
        protocol: "ucode-session/1",
        session: "capsule",
        titleId: "apple-panic",
      }),
    }),
  );
  for (const title of softwareCatalogueFixture.titles) {
    await page.route(`**/api/ucode/library/${title.id}`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          format: "ucode-library-title/1",
          title,
          source: title.id === "apple-panic" ? { path: title.entry, available: true, text: "10 PRINT \"APPLE PANIC\"" } : null,
          learning: [],
          evidence: null,
          media: title.id === "elite"
            ? {
                policy: "user-supplied",
                state: "edition-required",
                acceptedExtensions: [".ssd", ".dsd"],
                licenceNotice: "Original Elite media is not distributed by uCode.",
                nextStep: "Select one exact edition before import is enabled.",
              }
            : { policy: "catalogue-owned", state: "ready" },
        }),
      }),
    );
  }
}

test("Software Library distinguishes configured capsules from protected legacy media", async ({ page }) => {
  await mockSoftwareLibrary(page);
  await page.goto("/ucode/?tab=library");
  await expect(page.getByRole("option", { name: /Apple Panic/ })).toHaveAttribute("aria-selected", "true");

  await page.getByRole("option", { name: /Elite/ }).click();
  await expect(page.getByRole("button", { name: "Launch in Terminal" })).toBeDisabled();
  await expect(page.getByText("Original media is required and is not distributed by uCode.")).toBeVisible();
  await expect(page.getByText("Media guide · edition-required")).toBeVisible();
});

test("Software Library search and readiness filters remain keyboard accessible", async ({ page }) => {
  await mockSoftwareLibrary(page);
  await page.goto("/ucode/?tab=library");
  await page.getByRole("searchbox", { name: "Search software titles" }).fill("elite");
  await expect(page.getByRole("option", { name: /Elite/ })).toBeVisible();
  await expect(page.getByRole("option", { name: /Apple Panic/ })).toHaveCount(0);
  await page.getByRole("searchbox", { name: "Search software titles" }).fill("");
  await page.getByRole("combobox", { name: "Filter by readiness" }).selectOption("configured");
  await expect(page.getByRole("option", { name: /Apple Panic/ })).toBeVisible();
  await expect(page.getByRole("option", { name: /Elite/ })).toHaveCount(0);
});

test("Software Library supports narrow pointer/touch-equivalent selection and unified Terminal launch", async ({ page }) => {
  await page.setViewportSize({ width: 430, height: 760 });
  await mockSoftwareLibrary(page);
  await page.goto("/ucode/?tab=library");
  const devHudClose = page.locator(".devhud-close");
  if (await devHudClose.isVisible()) await devHudClose.click();

  await page.getByRole("option", { name: /Apple Panic/ }).click();
  await page.getByRole("button", { name: "Launch in Terminal" }).click();
  const terminalViewport = page.getByRole("region", { name: "uCode — Terminal viewport" });
  await expect(terminalViewport).toBeVisible();
  await terminalViewport.dispatchEvent("pointerdown", { pointerType: "touch", pointerId: 1 });
  await expect(page.getByRole("textbox", { name: "Terminal keyboard input" })).toBeFocused();
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 430);
});
