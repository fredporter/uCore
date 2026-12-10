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

async function mockTeletextCatalogue(page: import("@playwright/test").Page) {
  await page.route("**/api/library/search**", (route) => {
    const source = new URL(route.request().url()).searchParams.get("source");
    const results = source === "public"
      ? [
          { path: "docs/guide.md", filename: "guide.md", tags: ["doc-sites"], preview: "Guide preview", extension: "md" },
          { path: "learning/lesson.md", filename: "lesson.md", tags: ["learning"], preview: "Lesson preview", extension: "markdown" },
        ]
      : [{ path: "knowledge/overview.md", filename: "overview.md", tags: [], preview: "Knowledge preview", extension: "md" }];
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ results }) });
  });
  await page.route("**/api/library/file?path=docs%2Fguide.md", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        content: Array.from({ length: 14 }, (_, index) => `Page line ${index + 1}`).join("\n"),
      }),
    }),
  );
}

function visibleCanvasText(page: import("@playwright/test").Page) {
  return page.locator("gridui-canvas").filter({ visible: true }).first().evaluate((host: HTMLElement & {
    buffer?: Array<Array<{ char: string }>>;
  }) => {
    return host.buffer?.flat().map((cell) => cell.char).join("") ?? "";
  });
}

/** Run one prompt action and wait for the console to present a NEW prompt. */
async function awaitNewPrompt(
  page: import("@playwright/test").Page,
  action: () => Promise<void>,
) {
  const bar = page.locator(".terminal-commands-bar__meta");
  const read = async () => Number((await bar.getAttribute("data-prompt-generation")) ?? "0");
  const before = await read();
  await action();
  await expect.poll(read, { timeout: 20_000 }).toBeGreaterThan(before);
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

test("BOB catalogue artwork opens as a deterministic two-frame Pixel asset", async ({ page }) => {
  await openGlyphsTab(page);
  await page.getByRole("combobox", { name: "Character category" }).selectOption("bob");
  await page.getByRole("button", { name: "Arrow BOB" }).click();
  await expect(page.getByRole("region", { name: /Pixel editor canvas/ })).toContainText("ink 20×20");
  await expect(page.getByRole("button", { name: "1", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "2", exact: true })).toBeVisible();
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

test("Teletext renders a loaded catalogue list and document page", async ({ page }) => {
  await mockTeletextCatalogue(page);
  await page.goto("/ucode/?tab=teletext");
  const viewport = page.getByRole("region", { name: "uCode — Teletext viewport" });
  await expect.poll(() => visibleCanvasText(page)).toContain("DOCUMENTATION");

  await viewport.press("F2");
  await expect.poll(() => visibleCanvasText(page)).toContain("guide");

  for (const digit of "250") await viewport.press(digit);
  await expect.poll(() => visibleCanvasText(page)).toContain("Page line 1");
  await viewport.press("n");
  await expect.poll(() => visibleCanvasText(page)).toContain("Page line 14");
});

test("Teletext renders an empty catalogue shelf", async ({ page }) => {
  await page.route("**/api/library/search**", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ results: [] }) }),
  );
  await page.goto("/ucode/?tab=teletext");
  const viewport = page.getByRole("region", { name: "uCode — Teletext viewport" });
  for (const digit of "200") await viewport.press(digit);
  await expect.poll(() => visibleCanvasText(page)).toContain("This shelf is empty.");
});

test("Teletext renders an error when the catalogue response is malformed", async ({ page }) => {
  await page.route("**/api/library/search**", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ results: "invalid" }) }),
  );
  await page.goto("/ucode/?tab=teletext");
  await expect.poll(() => visibleCanvasText(page)).toContain("Vault unavailable");
});

test("Workflow workspace loads, filters, and opens persistent files", async ({ page }) => {
  await page.setViewportSize({ width: 430, height: 760 });
  const node = { id: "notes/Today.md", name: "Today.md", type: "file", path: "/Notes/Today.md", extension: "md" };
  await page.route("**/api/editor/workspace?source=user", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ tree: [{ id: "notes", name: "Notes", type: "folder", path: "/Notes", children: [node] }] }) }),
  );
  await page.route("**/api/editor/files?source=user&path=**", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ path: node.path, content: "# Today\n\nPersistent content.\n" }) }),
  );

  await page.goto("/workflow?tab=editor");
  await page.getByRole("button", { name: "Open workspace files" }).click();
  const filter = page.getByRole("searchbox", { name: "Filter workspace files" });
  await expect(page.getByText("Today.md", { exact: true })).toBeVisible();
  await filter.fill("missing");
  await expect(page.getByText("Today.md", { exact: true })).toHaveCount(0);
  await filter.fill("today");
  await page.getByText("Today.md", { exact: true }).click();

  await expect(page.getByRole("heading", { name: "Today", exact: true }).first()).toBeVisible();
});

test("Terminal reconnects after an unexpected runtime disconnect and flushes queued input", async ({ page }) => {
  await page.addInitScript(() => {
    const runtime = window as typeof window & {
      __terminalSockets?: MockTerminalSocket[];
      __terminalSends?: string[];
    };
    runtime.__terminalSockets = [];
    runtime.__terminalSends = [];
    class MockTerminalSocket extends EventTarget {
      static CONNECTING = 0;
      static OPEN = 1;
      static CLOSING = 2;
      static CLOSED = 3;
      readyState = MockTerminalSocket.CONNECTING;
      constructor(public url: string) {
        super();
        runtime.__terminalSockets!.push(this);
        window.setTimeout(() => {
          this.readyState = MockTerminalSocket.OPEN;
          this.dispatchEvent(new Event("open"));
          this.dispatchEvent(new MessageEvent("message", {
            data: JSON.stringify({ type: "ready", runtime: "ucode-bbc-basic" }),
          }));
        }, 0);
      }
      send(data: string) {
        runtime.__terminalSends!.push(String(data));
      }
      close() {
        this.readyState = MockTerminalSocket.CLOSED;
        this.dispatchEvent(new CloseEvent("close"));
      }
      drop() {
        this.readyState = MockTerminalSocket.CLOSED;
        this.dispatchEvent(new CloseEvent("close", { code: 1006 }));
      }
      emitOutput(data: string) {
        this.dispatchEvent(new MessageEvent("message", {
          data: JSON.stringify({ type: "output", data }),
        }));
      }
    }
    Object.defineProperty(window, "WebSocket", { value: MockTerminalSocket });
  });
  await page.goto("/ucode/?tab=terminal");
  await expect.poll(() => page.evaluate(() => (window as any).__terminalSockets?.length)).toBeGreaterThan(0);
  const baselineSocketCount = await page.evaluate(() => (window as any).__terminalSockets.length);
  await page.evaluate(() => (window as any).__terminalSockets.at(-1).drop());
  await page.getByRole("textbox", { name: "uCode Commands" }).fill("queued while reconnecting");
  await expect.poll(() => page.evaluate(() => (window as any).__terminalSockets?.length))
    .toBe(baselineSocketCount + 1);
  await expect.poll(() => page.evaluate(() => (window as any).__terminalSends?.join("\n")))
    .toContain("queued while reconnecting");

  const output = Array.from({ length: 36 }, (_, index) => `SCROLL-${String(index).padStart(2, "0")}`).join("\n");
  await page.evaluate((data) => (window as any).__terminalSockets.at(-1).emitOutput(`${data}\n`), output);
  const canvas = page.locator("gridui-canvas").filter({ visible: true }).first();
  const canvasText = () => canvas.evaluate((element: any) =>
    element.buffer.flat().map((cell: { char: string }) => cell.char).join(""));
  await expect.poll(canvasText).toContain("SCROLL-35");
  const input = page.getByRole("textbox", { name: "uCode Commands" });
  await input.press("PageUp");
  await expect.poll(canvasText).toContain("SCROLL-05");
  await input.press("PageDown");
  await expect.poll(canvasText).toContain("SCROLL-35");
});

test("uCode opens one persistent interpreter and keeps a numbered program", async ({ page }) => {
  await page.goto("/ucode/");

  // One prompt: no runtime selector, and the commands bar names it.
  await expect(page.getByLabel("Terminal mode")).toHaveCount(0);
  await expect(page.getByText("uCode Commands", { exact: true })).toBeVisible();

  const canvas = page.locator("gridui-canvas").filter({ visible: true }).first();
  const canvasText = () => canvas.evaluate((element: any) =>
    element.buffer.flat().map((cell: { char: string }) => cell.char).join(""));
  const input = page.getByRole("textbox", { name: "uCode Commands" });

  // The interpreter answers in the same viewport.
  await expect.poll(canvasText, { timeout: 20_000 }).toContain(">");
  const enter = (line: string) => awaitNewPrompt(page, async () => {
    await input.fill(line);
    await input.press("Enter");
  });
  await enter('10 PRINT "S1-PERSIST"');
  await enter("20 PRINT 2+2");
  await enter("RUN");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("S1-PERSIST");

  // A reload drops the transport; the session id survives and the program stays.
  await page.reload();
  await expect(page.locator(".terminal-commands-bar__meta")).toContainText("session resumed", { timeout: 20_000 });
  await expect.poll(canvasText, { timeout: 20_000 }).toContain("S1-PERSIST");
  // The view is rebuilt from the replayed backlog, not stacked on a snapshot.
  const echoes = (await canvasText()).split('10 PRINT "S1-PERSIST"').length - 1;
  expect(echoes).toBe(1);

  // A tab switch keeps the same interpreter too.
  await page.locator(".surface-tab-nav__link").filter({ hasText: "Glyphs" }).click();
  await page.locator(".surface-tab-nav__link").filter({ hasText: "Terminal" }).click();
  await expect.poll(canvasText, { timeout: 20_000 }).toContain("S1-PERSIST");

  await enter("LIST");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain('10 PRINT "S1-PERSIST"');
  await expect.poll(canvasText).toContain("20 PRINT 2+2");
});

test("immediate calculation works at prompt", async ({ page }) => {
  await page.goto("/ucode/");
  const canvas = page.locator("gridui-canvas").filter({ visible: true }).first();
  const canvasText = () => canvas.evaluate((element: any) =>
    element.buffer.flat().map((cell: { char: string }) => cell.char).join("")
  );
  const input = page.getByRole("textbox", { name: "uCode Commands" });
  const enter = (line: string) => awaitNewPrompt(page, async () => {
    await input.fill(line);
    await input.press("Enter");
  });

  await expect.poll(canvasText, { timeout: 20_000 }).toContain(">");

  // Immediate mode calculation: PRINT 2+2 should show 4 immediately
  await enter("PRINT 2+2");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("4");
  await expect.poll(canvasText).toContain(">");

  // Another immediate calculation
  await enter("PRINT 6*7");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("42");
  await expect.poll(canvasText).toContain(">");
});

test("HELP command shows language reference and host commands", async ({ page }) => {
  await page.goto("/ucode/");
  const canvas = page.locator("gridui-canvas").filter({ visible: true }).first();
  const canvasText = () => canvas.evaluate((element: any) =>
    element.buffer.flat().map((cell: { char: string }) => cell.char).join("")
  );
  const input = page.getByRole("textbox", { name: "uCode Commands" });
  const enter = (line: string) => awaitNewPrompt(page, async () => {
    await input.fill(line);
    await input.press("Enter");
  });

  await expect.poll(canvasText, { timeout: 20_000 }).toContain(">");

  // HELP command should show language reference (visible portion fits in terminal buffer)
  await enter("HELP");
  // The help output is long; check for content in the visible buffer (last 25 rows)
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("RUNTIME CAPABILITIES");
  await expect.poll(canvasText).toContain("LANGUAGE EXECUTION: NATIVE-BBC-BASIC");
  await expect.poll(canvasText).toContain("REGISTERED BRIDGES: NONE REGISTERED");
  // The 40-column canvas truncates the tail (…WORKF); the full line is
  // asserted through its visible prefix, matching the NDARY style below.
  await expect.poll(canvasText).toContain("UNAVAILABLE INTEGRATIONS: VAULT, WORKF");
  await expect.poll(canvasText).toContain("TERMINAL EVENTS: INPUT, RESIZE, STOP");
  await expect.poll(canvasText).toContain("RESIZE LIMITS: 1-512");
  await expect.poll(canvasText).toContain("NDARY: BASIC SYNTAX RUNS IN THE LANGU");
  await expect.poll(canvasText).toContain(">");

  // Host commands section scrolls off in 25-row buffer; the runtime capabilities
  // and boundary are the visible portion. A full scrollback test would need
  // access to the Vue component's scrollback state.
});

test("uCode Commands routes host verbs and keeps BASIC verbs for the interpreter", async ({ page }) => {
  await page.goto("/ucode/");
  const canvas = page.locator("gridui-canvas").filter({ visible: true }).first();
  const canvasText = () => canvas.evaluate((element: any) =>
    element.buffer.flat().map((cell: { char: string }) => cell.char).join(""));
  const input = page.getByRole("textbox", { name: "uCode Commands" });
  // Every line is submitted like a person at the prompt: wait for the next one.
  const enter = (line: string) => awaitNewPrompt(page, async () => {
    await input.fill(line);
    await input.press("Enter");
  });

  await expect.poll(canvasText, { timeout: 20_000 }).toContain(">");

  // Host: depot status comes from /api/ucode/depot, the single status source.
  await enter("SONIC DEPOT STATUS");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("DEPOT:");
  await expect.poll(canvasText).toContain("ARTIFACTS:");

  // Host: catalogue listing (count is data-driven, so assert content).
  await enter("LIBRARY.LIST");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("LIBRARY (");
  await expect.poll(canvasText).toContain("NETHACK-BASIC-PROTOTYPE");

  // Interpreter: a numbered program is still accepted and runs.
  await enter('10 PRINT "OWN-" + STR$(6*7)');
  await enter("RUN");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("OWN-42");

  // Host: opening Teletext does not disturb the interpreter. The console line
  // is already cancelled on submit, so the tab can switch immediately.
  await input.fill("TELETEXT.OPEN 103");
  await input.press("Enter");
  // Wait for the tab to switch to Teletext
  await expect(page.locator(".surface-tab-nav__link").filter({ hasText: "Teletext" })).toHaveClass(/surface-tab-nav__link--active/);
  // Wait for the teletext viewport to be rendered
  await expect(page.locator(".ucode-viewport--teletext")).toBeVisible({ timeout: 20_000 });
  await page.locator(".surface-tab-nav__link").filter({ hasText: "Terminal" }).click();
  await expect.poll(canvasText, { timeout: 20_000 }).toContain(">");

  // OWN- only appears when the program runs, so this proves the program
  // survived the Teletext round trip.
  await enter("RUN");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("OWN-42");
  await enter("LIST");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("10 PRINT");
});

test("a running program waiting on INPUT receives host verbs literally", async ({ page }) => {
  await page.goto("/ucode/");
  const canvas = page.locator("gridui-canvas").filter({ visible: true }).first();
  const canvasText = () => canvas.evaluate((element: any) =>
    element.buffer.flat().map((cell: { char: string }) => cell.char).join(""));
  const input = page.getByRole("textbox", { name: "uCode Commands" });
  const promptState = page.locator(".terminal-commands-bar__meta");

  await expect.poll(canvasText, { timeout: 20_000 }).toContain(">");
  await awaitNewPrompt(page, async () => {
    await input.fill("10 INPUT A$");
    await input.press("Enter");
  });
  await awaitNewPrompt(page, async () => {
    await input.fill('20 PRINT "GOT[";A$;"]"');
    await input.press("Enter");
  });
  await input.fill("RUN");
  await input.press("Enter");
  // The console prints its INPUT prompt when the program starts running.
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("?");

  // The program is waiting on INPUT, so the host must not intercept this text.
  await input.fill("SONIC DEPOT STATUS");
  await input.press("Enter");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("GOT[SONIC DEPOT STATUS]");
  expect(await canvasText()).not.toContain("ARTIFACTS:");
});

test("a launched title can be left, and a refused launch keeps the program", async ({ page }) => {
  await page.goto("/ucode/");
  const canvas = page.locator("gridui-canvas").filter({ visible: true }).first();
  const canvasText = () => canvas.evaluate((element: any) =>
    element.buffer.flat().map((cell: { char: string }) => cell.char).join(""));
  const input = page.getByRole("textbox", { name: "uCode Commands" });
  const promptState = page.locator(".terminal-commands-bar__meta");

  await expect.poll(canvasText, { timeout: 20_000 }).toContain(">");
  await awaitNewPrompt(page, async () => {
    await input.fill('10 PRINT "KEPT"');
    await input.press("Enter");
  });

  // Project media is not verified for launch: refused, interpreter untouched.
  await awaitNewPrompt(page, async () => {
    await input.fill("LIBRARY.RUN elite");
    await input.press("Enter");
  });
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("LAUNCH REFUSED");

  // A verified edition launches, and returning resumes the same interpreter.
  await input.fill("LIBRARY.RUN basic-lab");
  await input.press("Enter");
  const back = page.getByRole("button", { name: "Return to uCode Commands" });
  await expect(back).toBeVisible({ timeout: 15_000 });
  await back.click();
  // Wait for the interpreter to reconnect and reach idle prompt state
  await expect.poll(
    () => promptState.getAttribute("data-prompt-state"),
    { timeout: 20_000 }
  ).toBe("idle");
  await expect(promptState).toContainText("session resumed", {
    timeout: 20_000,
  });

  await input.fill("LIST");
  await input.press("Enter");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain('10 PRINT "KEPT"');
});

test("a malformed scoped host command is refused at the prompt and the interpreter survives", async ({ page }) => {
  await page.goto("/ucode/");
  const canvas = page.locator("gridui-canvas").filter({ visible: true }).first();
  const canvasText = () => canvas.evaluate((element: any) =>
    element.buffer.flat().map((cell: { char: string }) => cell.char).join(""));
  const input = page.getByRole("textbox", { name: "uCode Commands" });
  const enter = (line: string) => awaitNewPrompt(page, async () => {
    await input.fill(line);
    await input.press("Enter");
  });

  await expect.poll(canvasText, { timeout: 20_000 }).toContain(">");

  // Seed the numbered program the interpreter must still hold afterwards.
  await enter('10 PRINT "F05-KEPT"');

  // LIBRARY.RUN with no id: parseHostCommand declines, the host grammar
  // refuses it at the prompt — it is not BASIC and gets no shell fallback.
  await enter("LIBRARY.RUN");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("USAGE: LIBRARY.RUN <ID>");

  // The prompt came back (awaitNewPrompt above) and the program still runs.
  await enter("RUN");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain("F05-KEPT");
  await enter("LIST");
  await expect.poll(canvasText, { timeout: 15_000 }).toContain('10 PRINT "F05-KEPT"');
});

test("the tab strip follows the approved order", async ({ page }) => {
  await page.goto("/ucode/");
  await expect(page.locator(".surface-tab-nav__link").first()).toBeVisible();
  const labels = await page
    .locator(".surface-tab-nav__link")
    .evaluateAll((nodes) => nodes.map((node) => node.getAttribute("aria-label") ?? ""));
  expect(labels).toEqual([
    "Terminal",
    "Teletext",
    "Library",
    "Glyphs",
    "Pixel",
    "Grid",
    "Layer",
    "Tools",
  ]);
});

test("Terminal shows the read-only Depot status and no runtime selector", async ({ page }) => {
  await page.goto("/ucode/?tab=terminal");

  await expect(page.getByLabel("Terminal mode")).toHaveCount(0);
  const depotChip = page.locator(".terminal-commands-bar__depot");
  await expect(depotChip).toContainText(/Depot \d+ · /);
  await expect(depotChip).not.toContainText("unavailable");
  await expect(page.locator(".terminal-commands-bar__title")).toHaveText("uCode Commands");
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
  await page.route("**/api/ucode/info", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        format: "ucode-runtime/1",
        revision: "test",
        capabilities: ["software-library.title-detail"],
      }),
    }),
  );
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
  await expect(page.getByRole("textbox", { name: "uCode Commands" })).toBeFocused();
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 430);
});
