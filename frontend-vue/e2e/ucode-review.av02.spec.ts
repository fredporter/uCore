import { expect, test } from "@playwright/test";

test("accepts lowercase BASIC and uCode commands across a resumed session", async ({ page }) => {
  const output: string[] = [];
  const dispatches: string[] = [];
  page.on("websocket", socket => {
    if (!socket.url().includes("/api/terminal/runtime/ws")) return;
    socket.on("framereceived", ({ payload }) => {
      const message = JSON.parse(String(payload));
      if (message.type === "output") output.push(message.data);
    });
    socket.on("framesent", ({ payload }) => {
      const message = JSON.parse(String(payload));
      if (message.type === "dispatch") dispatches.push(message.target);
    });
  });

  await page.goto("/ucode");
  await expect(page.locator("[data-prompt-state=idle]")).toBeVisible();
  await page.keyboard.type("print 2+2");
  await page.keyboard.press("Enter");
  await expect.poll(() => output.join("")).toMatch(/\b4\r?\n>/);
  await page.reload();
  await expect(page.locator("[data-prompt-state=idle]")).toContainText("session resumed");
  await page.keyboard.type("list");
  await page.keyboard.press("Enter");
  await expect.poll(() => dispatches).toEqual(["interpreter", "interpreter"]);
  await expect(page.locator("[data-prompt-state=idle]")).toBeVisible();
  await page.keyboard.type('print "MiXeD"');
  await page.keyboard.press("Enter");
  await expect.poll(() => output.join("")).toMatch(/MiXeD\r?\n>/);
  const canvas = page.locator(".ucode-viewport--terminal gridui-canvas:visible");
  await expect.poll(() => canvas.evaluate(element => {
    const grid = element as HTMLElement & { buffer: { char: string }[][] };
    return grid.buffer.map(row => row.map(cell => cell.char).join("").trim()).join("\n");
  })).toMatch(/\nMIXED\n/);
  await expect(page.locator("[data-prompt-state=idle]")).toBeVisible();
  await page.keyboard.type("help");
  await page.keyboard.press("Enter");
  await expect.poll(() => dispatches).toEqual(["interpreter", "interpreter", "interpreter", "host"]);
  expect(output.join("")).not.toContain("Mistake");
});

test("centres the Terminal canvas inside the full pane below its status bar", async ({ page }) => {
  await page.goto("/ucode?tab=terminal");
  const viewport = page.locator(".ucode-viewport--terminal");
  const canvas = viewport.locator("gridui-canvas:visible");
  const pane = viewport.locator("..");
  const status = pane.locator("..").locator(".terminal-commands-bar");

  for (const size of [{ width: 522, height: 606 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(size);
    await expect.poll(async () => {
      const [frame, screen, output, commands] = await Promise.all(
        [viewport, canvas, pane, status].map(locator => locator.boundingBox()),
      );
      if (!frame || !screen || !output || !commands) return Infinity;
      return Math.max(
        Math.abs(frame.x - output.x),
        Math.abs(frame.width - output.width),
        Math.abs(frame.y - (commands.y + commands.height)),
        Math.abs(frame.y + frame.height - (output.y + output.height)),
        Math.abs(screen.x + screen.width / 2 - (frame.x + frame.width / 2)),
        Math.abs(screen.y + screen.height / 2 - (frame.y + frame.height / 2)),
      );
    }).toBeLessThan(2);
  }
});

test("types a BASIC expression using the Terminal keyboard bubble", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  const output: string[] = [];
  page.on("websocket", socket => {
    if (!socket.url().includes("/api/terminal/runtime/ws")) return;
    socket.on("framereceived", ({ payload }) => {
      const message = JSON.parse(String(payload));
      if (message.type === "output") output.push(message.data);
    });
  });
  await page.goto("/ucode?tab=terminal");
  await expect(page.locator("[data-prompt-state=idle]")).toBeVisible();
  await page.getByRole("button", { name: "Terminal keyboard" }).click();
  const keyboard = page.getByRole("group", { name: "On-screen Terminal keyboard" });
  for (const key of ["p", "r", "i", "n", "t"]) await keyboard.getByRole("button", { name: `Type ${key}`, exact: true }).click();
  await keyboard.getByRole("button", { name: "Space", exact: true }).click();
  await keyboard.getByRole("button", { name: "Type 2", exact: true }).click();
  await keyboard.getByRole("button", { name: "Shift", exact: true }).click();
  await keyboard.getByRole("button", { name: "Type +", exact: true }).click();
  await keyboard.getByRole("button", { name: "Shift", exact: true }).click();
  await keyboard.getByRole("button", { name: "Type 2", exact: true }).click();
  await keyboard.getByRole("button", { name: "Enter", exact: true }).click();
  await expect.poll(() => output.join("")).toMatch(/\b4\r?\n>/);
});

test("gives Teletext sections and the archive distinct mastheads", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  const canvas = page.locator(".ucode-viewport--teletext gridui-canvas:visible");
  const read = () => canvas.evaluate(element => {
    const { buffer } = element as HTMLElement & { buffer: { char: string; bg: number; dh?: string }[][] };
    return {
      header: buffer[0].map(cell => cell.char).join(""),
      colour: buffer[0][0].bg,
      titleStart: buffer[3].findIndex(cell => cell.dh === "top"),
    };
  });
  const mastheads = [];
  for (const number of [100, 200, 300, 700]) {
    await page.goto(`/ucode?tab=teletext&page=${number}`);
    await expect.poll(async () => (await read()).header).toContain(`P${number}`);
    mastheads.push(await read());
  }
  expect(mastheads.map(masthead => masthead.colour)).toEqual([4, 2, 3, 6]);
  expect(mastheads[1].titleStart).toBe(3);
  expect(mastheads[3].titleStart).toBeGreaterThan(3);
});

test("navigates seeded Teletext through the keypad and preserves the page on reload", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  await page.goto("/ucode?tab=teletext");
  const controls = page.locator(".viewport-controls--teletext");
  await expect(controls).toHaveCSS("border-top-width", "0px");
  await expect(controls).toHaveCSS("position", "fixed");
  await expect(controls).toHaveCSS("pointer-events", "none");
  const toggle = page.getByRole("button", { name: "Controls", exact: true });
  const canvas = page.locator(".ucode-viewport--teletext gridui-canvas:visible");
  const before = await canvas.boundingBox();
  expect(before).not.toBeNull();
  const button = await toggle.boundingBox();
  expect(button).not.toBeNull();
  const chat = await page.locator(".usx-chat-bubble").boundingBox();
  expect(chat).not.toBeNull();
  expect(button!.width).toEqual(button!.height);
  expect(button!.height).toEqual(chat!.height);
  expect(button!.y).toEqual(chat!.y);
  expect(chat!.x - button!.x - button!.width).toBeCloseTo(8);
  await expect(toggle).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await toggle.click();
  await expect(toggle).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  expect(await canvas.boundingBox()).toEqual(before);
  await page.getByRole("button", { name: "Keypad", exact: true }).click();
  const expanded = await controls.boundingBox();
  expect(expanded!.width).toBeLessThan(230);
  expect(expanded!.height).toBeLessThan(320);
  expect(await toggle.boundingBox()).toEqual(button);
  for (const digit of "0123456789") {
    await expect(page.getByRole("button", { name: `Enter page digit ${digit}` })).toBeInViewport({ ratio: 1 });
  }
  await expect(page.getByRole("button", { name: "Back", exact: true })).toBeInViewport({ ratio: 1 });
  for (const digit of "350") await page.getByRole("button", { name: `Enter page digit ${digit}` }).click();
  await expect(page).toHaveURL(/page=350/);
  const viewport = page.locator(".ucode-viewport");
  // The page title comes from the vault, so it is asserted by shape and then by identity:
  // what has to survive a reload is *this* page, not whichever document lives at 350 today.
  const label = await viewport.getAttribute("aria-label");
  expect(label).toMatch(/^Teletext page 350: \S/i);
  await page.reload();
  await expect(viewport).toHaveAttribute("aria-label", label!);
});

test("makes capsule launch blockers visible after tapping cards on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 604, height: 606 });
  await page.goto("/ucode?tab=library");
  const capsule = page.getByRole("complementary", { name: "Selected software capsule" });
  await page.getByRole("option", { name: /Research NetHack 1987/i }).click();
  await expect(capsule).toBeFocused();
  await expect(capsule.getByText("Edition is not marked launchable")).toBeInViewport();
  await expect(capsule.getByRole("button", { name: "Launch in Terminal" })).toBeDisabled();
  await page.getByRole("option", { name: /Configured uConstruct/i }).click();
  await expect(capsule.getByText("Compatibility evidence is not recorded")).toBeInViewport();
  await expect(capsule.getByRole("button", { name: "Launch in Terminal" })).toBeDisabled();
});

test("centers the Teletext canvas in the full surface at narrow and wide sizes", async ({ page }) => {
  await page.goto("/ucode?tab=teletext&page=100");
  const surface = page.locator(".gridcore-surface > .surface__body");
  const viewport = page.locator(".ucode-viewport--teletext");
  const canvas = viewport.locator("gridui-canvas:visible");

  for (const size of [{ width: 604, height: 606 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(size);
    await expect.poll(async () => {
      const [body, reader, grid] = await Promise.all([
        surface.boundingBox(), viewport.boundingBox(), canvas.boundingBox(),
      ]);
      if (!body || !reader || !grid) return Infinity;
      const [cols, rows] = await Promise.all([canvas.getAttribute("cols"), canvas.getAttribute("rows")]);
      expect((grid.width / Number(cols)) / (grid.height / Number(rows))).toBeCloseTo(3 / 5);
      return Math.max(
        Math.abs(reader.x - body.x), Math.abs(reader.y - body.y),
        Math.abs(reader.width - body.width), Math.abs(reader.height - body.height),
        Math.abs(grid.x + grid.width / 2 - body.x - body.width / 2),
        Math.abs(grid.y + grid.height / 2 - body.y - body.height / 2),
      );
    }).toBeLessThan(2);
  }
});

test("follows the imported NMS catalogue in an 80-column spread and a narrow reader", async ({ page }) => {
  await page.setViewportSize({ width: 1100, height: 800 });
  await page.goto("/ucode?tab=teletext&page=100");
  const reader = page.locator(".ucode-viewport--teletext");
  const canvas = reader.locator("gridui-canvas:visible");
  const grid = () => canvas.evaluate(element => {
    const { buffer } = element as HTMLElement & { buffer: { char: string }[][] };
    return buffer.map(row => row.map(cell => cell.char).join(""));
  });
  const openRow = async (label: string, column: number, startRow = 0) => {
    await expect.poll(async () => (await grid()).join("\n")).toContain(label);
    const lines = await grid();
    const row = lines.findIndex((line, index) => index >= startRow && line.includes(label));
    const bounds = (await canvas.boundingBox())!;
    await page.mouse.click(
      bounds.x + bounds.width * (column + 0.5) / lines[0].length,
      bounds.y + bounds.height * (row + 0.5) / lines.length,
    );
  };

  await expect(canvas).toHaveAttribute("cols", "80");
  await expect(canvas).toHaveAttribute("rows", "25");
  await expect(reader).toHaveAttribute("aria-label", /spread 100: uCode; 200: Documentation/i);
  await openRow("NMS REFERENCE", 5);
  await expect(page).toHaveURL(/page=700/);
  await expect(canvas).toHaveAttribute("cols", "80");
  await expect(reader).toHaveAttribute("aria-label", /spread 700: NMS ARCHIVE; 701: NMS P100/);

  await openRow("703  NMS P300", 5);
  await expect(page).toHaveURL(/page=703/);
  await expect(reader).toHaveAttribute("aria-label", /spread 700: NMS ARCHIVE; 703: NMS P300/);
  await expect.poll(async () => (await grid()).join("\n")).toContain("Row records: 17");

  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(canvas).toHaveAttribute("cols", "80");
  await expect(canvas).toHaveAttribute("rows", "50");
  await expect(reader).toHaveAttribute("aria-label", /four-page grid 700: NMS ARCHIVE; 703: NMS P300; 701: NMS P100; 702: NMS P200/);
  await openRow("100  uCode Teletext index", 45, 25);
  await expect(page).toHaveURL(/page=100/);
  await expect(reader).toHaveAttribute("aria-label", /four-page grid 100: uCode; 200:/);
  await expect(canvas).toHaveAttribute("rows", "50");

  await page.goto("/ucode?tab=teletext&page=703");
  await page.setViewportSize({ width: 604, height: 606 });
  await expect(canvas).toHaveAttribute("cols", "40");
  await expect(canvas).toHaveAttribute("rows", "25");
  await expect(reader).toHaveAttribute("aria-label", "Teletext page 703: NMS P300");
  await openRow("700  NMS archive index", 5);
  await expect(page).toHaveURL(/page=700/);
  await expect(reader).toHaveAttribute("aria-label", "Teletext page 700: NMS ARCHIVE");
});

test("keeps native reader and graphics pages at 40 by 25 on narrow screens", async ({ page }) => {
  await page.setViewportSize({ width: 604, height: 606 });
  for (const number of [100, 102, 103, 104, 200, 350, 888]) {
    await page.goto(`/ucode?tab=teletext&page=${number}`);
    const canvas = page.locator(".ucode-viewport--teletext gridui-canvas:visible");
    await expect(canvas).toHaveAttribute("cols", "40");
    await expect(canvas).toHaveAttribute("rows", "25");
  }
});

test("pairs a native document with its section index on a two-page spread", async ({ page }) => {
  await page.setViewportSize({ width: 1100, height: 800 });
  await page.goto("/ucode?tab=teletext&page=350");
  const reader = page.locator(".ucode-viewport--teletext");
  await expect(reader).toHaveAttribute("aria-label", /spread 350: .*; 300: Global Knowledge/i);
  await expect(reader.locator("gridui-canvas:visible")).toHaveAttribute("cols", "80");
});

test("uses square Grid Editor cells and square world map tiles", async ({ page }) => {
  await page.setViewportSize({ width: 527, height: 606 });
  await page.goto("/ucode?tab=grid");
  const editor = page.getByRole("region", { name: "Grid editor canvas" });
  await expect(page.getByLabel("Grid columns")).toHaveValue("80");
  await expect(page.getByLabel("Grid rows")).toHaveValue("96");
  const editorGrid = editor.locator("gridui-canvas");
  await expect(editorGrid).toHaveAttribute("cols", "80");
  await expect(editorGrid).toHaveAttribute("font", "pressstart2p");
  await expect(page.getByText("80×96 square cells", { exact: true })).toBeVisible();
  const editorBounds = (await editorGrid.boundingBox())!;
  expect(editorBounds.width / 80).toBeCloseTo(editorBounds.height / 96);
  const panel = (await page.locator(".grid-editor-layout > .editor-sidebar").boundingBox())!;
  expect(panel.x).toBeGreaterThanOrEqual(editorBounds.x + editorBounds.width);
  expect(panel.y).toBeLessThan(editorBounds.y + editorBounds.height);
  await expect(page.getByRole("heading", { name: "Grid Editor", exact: true })).toBeVisible();
  await expect(page.getByText("160×192 dots", { exact: true })).toBeVisible();
  await page.getByLabel("Footprint").selectOption("1×1");
  await editor.press("ArrowRight");
  await editor.press("X");
  await expect(page.getByText("Cell (1, 0) · Dot (2, 0) · Modified", { exact: true })).toBeVisible();
  expect(await editorGrid.evaluate(element =>
    (element as HTMLElement & { buffer: { char: string }[][] }).buffer[0][1].char,
  )).toBe("X");

  await page.goto("/ucode?tab=layer");
  const world = page.locator(".ucode-viewport gridui-canvas:visible");
  await expect(world).toHaveAttribute("cols", "160");
  await expect(world).toHaveAttribute("rows", "96");
  await expect(world).toHaveAttribute("square-cells", "");
  const worldGuides = page.getByLabel("Gridlines", { exact: true });
  await expect(worldGuides).toHaveValue("8×8");
  await expect(world).toHaveAttribute("gridlines", "");
  await worldGuides.selectOption("2×3");
  await expect(world).toHaveAttribute("grid-step-x", "2");
  await expect(world).toHaveAttribute("grid-step-y", "3");
  await worldGuides.selectOption("3×2");
  expect(await world.evaluate(element => {
    const { buffer } = element as HTMLElement & { buffer: { bg: number }[][] };
    return buffer.some(row => row.some(cell => cell.bg === 2)) && buffer.every((row, y) =>
      row.every((cell, x) => {
        const tile = x - x % 80;
        const block = x - (x - tile) % 3;
        return cell.bg === buffer[y - y % 2][block].bg;
      }));
  })).toBe(true);
  await worldGuides.selectOption("off");
  await expect(world).not.toHaveAttribute("gridlines", "");
  await expect(world).toHaveAttribute("tile-columns", "80");
  expect(await world.evaluate(element => {
    const canvas = element.shadowRoot!.querySelector("canvas")!;
    const ctx = canvas.getContext("2d")!;
    const [red, , blue] = ctx.getImageData(canvas.width / 2, 0, 1, 1).data;
    return blue > red;
  })).toBe(true);
  await expect(page.getByRole("group", { name: "Select map layer" }).getByRole("button").nth(1))
    .toHaveCSS("border-top-style", "solid");
  const overview = (await world.boundingBox())!;
  expect(overview.width / 160).toBeCloseTo(overview.height / 96);
  expect(await world.evaluate(element => {
    const grid = element as HTMLElement & {
      dotRectForCell: (col: number, row: number) => { x: number; y: number; w: number; h: number };
      cellAtDot: (x: number, y: number) => { col: number; row: number };
    };
    const tile = grid.dotRectForCell(39, 24);
    return { tile, cell: grid.cellAtDot(tile.x + 1, tile.y + 1) };
  })).toEqual({ tile: { x: 78, y: 48, w: 2, h: 2 }, cell: { col: 39, row: 24 } });
  expect(await world.evaluate(element => {
    const canvas = element.shadowRoot!.querySelector("canvas")!;
    const ctx = canvas.getContext("2d")!;
    const pitch = canvas.width / 160;
    const cell = ctx.getImageData(48 * pitch, 7 * pitch, pitch * 2, pitch);
    return cell.data.every((channel, index) => index % 4 !== 1 || channel > 100);
  })).toBe(true);
  const northeast = page.getByRole("button", { name: /L300.*Northeast region/ });
  await page.mouse.click(overview.x + overview.width * .75, overview.y + overview.height * .25);
  await expect(northeast).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText(/^EARTH:L300-.* · 80×96$/)).toBeVisible();
  await expect(world).toHaveAttribute("cols", "160");
  await expect(world).toHaveAttribute("rows", "96");
  await expect(page.getByText("160×96 cells · 320×192 dots", { exact: true })).toBeVisible();
  const pair = (await world.boundingBox())!;
  expect(pair.width / 160).toBeCloseTo(pair.height / 96);
  await page.getByRole("button", { name: "Edit selected Grid" }).click();
  await expect(page.getByLabel("Grid columns")).toHaveValue("80");
  await expect(editorGrid).toHaveAttribute("font", "pressstart2p");
  await expect(editorGrid).toHaveAttribute("rows", "96");
  await expect(editorGrid).toHaveAttribute("square-cells", "");
  await expect(page.getByLabel("Grid rows")).toHaveValue("96");
  await page.getByLabel("Grid rows").fill("60");
  await page.getByLabel("Grid rows").press("Tab");
  await expect(editorGrid).toHaveAttribute("rows", "60");
  await page.getByRole("link", { name: "Layer", exact: true }).click();
  await expect(world).toHaveAttribute("rows", "96");
});

test("shows shared lattice measurements across Glyphs and Pixel and opens a glyph for editing", async ({ page }) => {
  await page.setViewportSize({ width: 1200, height: 850 });
  await page.goto("/ucode?tab=glyphs");
  await expect(page.getByRole("heading", { name: "Glyphs", exact: true })).toBeVisible();
  await expect(page.getByText("2×2 dots per cell", { exact: true })).toBeVisible();
  const catalogue = page.getByRole("complementary", { name: "Glyph and asset library" });
  await expect(catalogue.getByRole("button", { name: /^(Terminal|Teletext)$/ })).toHaveCount(0);
  await expect(page.locator(".ucode-viewport gridui-canvas:visible")).toHaveAttribute("square-cells", "");
  const glyph = catalogue.getByRole("listbox", { name: "Character selection" }).getByRole("button").first();
  await glyph.click();
  await expect(page).toHaveURL(/tab=pixel/);
  await expect(page.getByRole("heading", { name: "Pixel Editor", exact: true })).toBeVisible();
  await expect(page.getByText("6×6 dots", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Pixel editor canvas" })).toBeVisible();
});

test("keeps compact Pixel and Glyphs controls beside their canvases at both sizes", async ({ page }) => {
  for (const tab of ["pixel", "glyphs"]) {
    await page.goto(`/ucode?tab=${tab}`);
    const layout = page.locator(".editor-prose-layout");
    const viewport = layout.locator(tab === "pixel" ? ".pixel-canvas-wrapper" : ".ucode-viewport");
    const panel = layout.locator("aside");
    const control = tab === "pixel" ? panel.getByRole("button", { name: "Fill", exact: true }) : panel.getByRole("searchbox");
    // "Compact" means about 32 px. Pinning the exact pixel value makes the test hostage to
    // device-pixel rounding (a 31.5 px computed height is the same 32 px control).
    const height = await control.evaluate((element) => Number.parseFloat(getComputedStyle(element).height));
    if (tab === "pixel") {
      // Token-driven: `--gridcore-tool-btn-size` is 28 by default, 26 compact, 32 large.
      expect([26, 28, 32]).toContain(Math.round(height));
    } else {
      // A search field sizes to its font, so its height moves with webfont loading (31.5, 36).
      // "Compact" is the claim being tested — a control, not a block.
      expect(height).toBeLessThan(40);
    }
    if (tab === "pixel") {
      await expect(panel.getByRole("button", { name: "Duplicate frame" })).toBeVisible();
      await expect(panel.getByRole("slider", { name: "Frame duration" })).toBeVisible();
    }

    for (const size of [{ width: 604, height: 606 }, { width: 1440, height: 900 }]) {
      await page.setViewportSize(size);
      const canvas = (await viewport.boundingBox())!;
      const sidebar = (await panel.boundingBox())!;
      expect(sidebar.x).toBeGreaterThanOrEqual(canvas.x + canvas.width);
      expect(sidebar.y).toBeLessThan(canvas.y + canvas.height);
      await expect(control).toBeInViewport();
    }
  }
});

test("switches Glyphs between font atlases and asset sets", async ({ page }) => {
  await page.goto("/ucode?tab=glyphs");
  const set = page.getByRole("combobox", { name: "Glyph set" });
  const viewport = page.locator(".ucode-viewport");
  const canvas = viewport.locator("gridui-canvas:visible");
  await expect(viewport).toHaveCSS("align-items", "flex-start");
  await expect(viewport).toHaveCSS("justify-content", "flex-start");
  await expect(canvas).toHaveAttribute("font", "pressstart2p");
  await set.selectOption("pressstart2p");
  await expect(canvas).toHaveAttribute("font", "pressstart2p");
  await expect(canvas).toHaveAttribute("square-cells", "");
  await set.selectOption("bedstead");
  await expect(canvas).toHaveAttribute("font", "bedstead");
  await set.selectOption("icon");
  const catalogue = page.getByRole("listbox", { name: "Character selection" });
  await expect(catalogue.locator('[title="Home"]')).toBeVisible();
  await set.selectOption("emoji");
  await expect(catalogue.locator('[title^="Emoji"]').first()).toBeVisible();
  await expect(catalogue.locator('[title="Home"]')).toHaveCount(0);
});

test("preserves glyph proportions and spacing inside square catalogue cells", async ({ page }) => {
  await page.setViewportSize({ width: 527, height: 606 });
  await page.goto("/ucode?tab=glyphs");
  await page.getByRole("combobox", { name: "Glyph set" }).selectOption("symbol");
  const grid = page.locator(".ucode-viewport gridui-canvas:visible");
  await expect(grid).toHaveAttribute("glyph-fit", "contain");
  const ink = await grid.evaluate(element => {
    const glyphGrid = element as HTMLElement & { setBuffer: (buffer: { char: string; fg: number; bg: number }[][]) => void };
    glyphGrid.setBuffer([[{ char: "█", fg: 7, bg: 0 }, { char: "█", fg: 7, bg: 0 }]]);
    const canvas = element.shadowRoot!.querySelector("canvas")!;
    const cellWidth = canvas.width / 2;
    const context = canvas.getContext("2d")!;
    const pixels = context.getImageData(0, 0, cellWidth, canvas.height);
    const xs: number[] = [];
    const ys: number[] = [];
    for (let y = 0; y < pixels.height; y++) {
      for (let x = 0; x < pixels.width; x++) {
        if (pixels.data[(y * pixels.width + x) * 4] > 100) {
          xs.push(x);
          ys.push(y);
        }
      }
    }
    return {
      left: Math.min(...xs),
      right: cellWidth - 1 - Math.max(...xs),
      aspect: (Math.max(...xs) - Math.min(...xs) + 1) / (Math.max(...ys) - Math.min(...ys) + 1),
    };
  });
  expect(ink.left).toBeGreaterThan(0);
  expect(ink.right).toBeGreaterThan(0);
  expect(ink.aspect).toBeCloseTo(1, 1);
});

test("scrolls the full-width Glyphs canvas and renders distinct sprite and BOB bitmaps", async ({ page }) => {
  await page.setViewportSize({ width: 527, height: 606 });
  await page.goto("/ucode?tab=glyphs");
  const set = page.getByRole("combobox", { name: "Glyph set" });
  const viewport = page.locator(".ucode-viewport");
  const grid = viewport.locator("gridui-canvas:visible");
  for (const assetSet of ["characters", "symbol", "teletext-mosaic", "all"]) {
    await set.selectOption(assetSet);
    await expect(grid).toHaveAttribute("cols", /^[6-9]$/);
    await expect.poll(async () => {
      const [view, canvas] = await Promise.all([viewport.boundingBox(), grid.boundingBox()]);
      return (canvas?.width ?? 0) / (view?.width ?? 1);
    }).toBeGreaterThan(.9);
  }
  await expect(grid).toHaveAttribute("rows", /^\d{2,}$/);
  await viewport.evaluate(element => { element.scrollTop = element.scrollHeight; });
  await expect.poll(() => viewport.evaluate(element => element.scrollTop)).toBeGreaterThan(0);

  for (const assetSet of ["sprite", "bob"]) {
    await set.selectOption(assetSet);
    await expect(grid).toHaveAttribute("rows", "1");
    const patterns = await grid.evaluate(element => {
      const canvas = element.shadowRoot!.querySelector("canvas")!;
      const width = canvas.width / Number(element.getAttribute("cols"));
      const height = canvas.height;
      const context = canvas.getContext("2d")!;
      return Array.from({ length: 4 }, (_, index) => {
        const { data } = context.getImageData(index * width, 0, width, height);
        return Array.from(data.filter((_, index) => index % 4 === 0), red => red > 100 ? "1" : "0").join("");
      });
    });
    expect(new Set(patterns).size).toBe(4);
    expect(patterns.every(pattern => pattern.includes("1"))).toBe(true);
  }
});

test("wraps icons, keeps emoji in colour, and shows square separated mosaics", async ({ page }) => {
  await page.setViewportSize({ width: 527, height: 606 });
  await page.goto("/ucode?tab=glyphs");
  const set = page.getByRole("combobox", { name: "Glyph set" });
  const grid = page.locator(".ucode-viewport gridui-canvas:visible");
  await set.selectOption("icon");
  await expect(grid).toHaveAttribute("cols", /^[6-9]$/);
  await expect(grid).toHaveAttribute("rows", /^[3-4]$/);

  await set.selectOption("emoji");
  const emojiColours = await grid.evaluate(element => {
    const canvas = element.shadowRoot!.querySelector("canvas")!;
    const size = canvas.width / Number(element.getAttribute("cols"));
    const { data } = canvas.getContext("2d")!.getImageData(0, 0, size, size);
    const colours = new Set<string>();
    for (let i = 0; i < data.length; i += 4) {
      if (data[i] > data[i + 2] + 40) colours.add(`${data[i]},${data[i + 1]},${data[i + 2]}`);
    }
    return colours.size;
  });
  expect(emojiColours).toBeGreaterThan(12);

  await set.selectOption("teletext-mosaic");
  const mosaics = await grid.evaluate(element => {
    const canvas = element.shadowRoot!.querySelector("canvas")!;
    const cols = Number(element.getAttribute("cols"));
    const size = canvas.width / cols;
    const context = canvas.getContext("2d")!;
    return [63, 127].map(index => {
      const pixels = context.getImageData((index % cols) * size, Math.floor(index / cols) * size, size, size);
      const points: { x: number; y: number }[] = [];
      for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
        if (pixels.data[(y * size + x) * 4 + 1] > 100) points.push({ x, y });
      }
      const xs = points.map(point => point.x);
      const ys = points.map(point => point.y);
      return {
        count: points.length,
        left: Math.min(...xs),
        aspect: (Math.max(...xs) - Math.min(...xs) + 1) / (Math.max(...ys) - Math.min(...ys) + 1),
      };
    });
  });
  expect(mosaics[0].left).toBeGreaterThan(0);
  expect(mosaics[0].aspect).toBeCloseTo(1, 1);
  expect(mosaics[1].count).toBeGreaterThan(0);
  expect(mosaics[1].count).toBeLessThan(mosaics[0].count);
});


test("centers bitmap assets and fills square cells with teletext mosaics", async ({ page }) => {
  await page.setViewportSize({ width: 1200, height: 850 });
  await page.goto("/ucode?tab=grid");
  const editor = page.getByRole("region", { name: "Grid editor canvas" });
  const grid = editor.locator("gridui-canvas");
  const search = page.getByLabel("Search glyphs");
  await expect(page.getByLabel("Grid asset category")).toHaveCount(0);
  await page.getByLabel("Footprint").selectOption("1×1");
  const paint = async (col: number) => {
    const bounds = (await grid.boundingBox())!;
    await page.mouse.click(bounds.x + bounds.width * (col + .5) / 80, bounds.y + bounds.height / 150);
    await editor.press("ArrowDown");
  };
  await search.fill("Arrow");
  await page.getByTitle(/^Arrow ·/).click();
  await paint(1);
  await search.fill("Mosaic 63 contiguous");
  await page.getByTitle(/^Mosaic 63 contiguous ·/).click();
  await paint(2);
  const data = await grid.evaluate(element => {
    const canvas = element.shadowRoot!.querySelector("canvas")!;
    const ctx = canvas.getContext("2d")!;
    const pitch = canvas.width / 80;
    const pixels = (col: number, y: number) =>
      [...ctx.getImageData(col * pitch + 1, y, pitch - 2, 1).data]
        .filter((_, index) => index % 4 === 0);
    return { spriteTop: pixels(1, 0), spriteMiddle: pixels(1, Math.floor(pitch / 2)), mosaicTop: pixels(2, 0) };
  });
  expect(data.spriteTop.every(value => value === 0)).toBe(true);
  expect(data.spriteMiddle.some(value => value > 100)).toBe(true);
  expect(data.mosaicTop.every(value => value > 100)).toBe(true);
});

test("draws one glyph over a multi-cell footprint and changes gridline spacing independently", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  await page.goto("/ucode?tab=grid");
  const grid = page.locator(".layer-editor__viewport gridui-canvas");
  const search = page.getByLabel("Search glyphs");
  await expect(search).toBeInViewport();
  await expect(page.getByRole("button", { name: "Undo", exact: true })).toBeInViewport();
  await expect(page.getByRole("button", { name: "Redo", exact: true })).toBeInViewport();
  await expect(page.getByRole("button", { name: "Clear grid" })).toBeInViewport();
  const guides = page.getByLabel("Gridlines", { exact: true });
  await guides.selectOption("2×3");
  await expect(grid).toHaveAttribute("grid-step-x", "2");
  await expect(grid).toHaveAttribute("grid-step-y", "3");
  await guides.selectOption("off");
  await expect(grid).not.toHaveAttribute("gridlines", "");

  await page.getByLabel("Footprint").selectOption("4×4");
  await page.getByLabel("Active brush grapheme").fill("█");
  const canvas = grid.locator("canvas");
  const bounds = (await canvas.boundingBox())!;
  await canvas.click({ position: { x: bounds.width * 8.5 / 80, y: bounds.height * 8.5 / 96 } });
  await page.getByRole("region", { name: "Grid editor canvas" }).press("ArrowRight");
  const glyph = await grid.evaluate(element => {
    const { buffer } = element as HTMLElement & { buffer: { char: string; span?: { w: number; h: number } }[][] };
    const canvas = element.shadowRoot!.querySelector("canvas")!;
    const context = canvas.getContext("2d")!;
    const pixel = (col: number, row: number) =>
      context.getImageData(Math.floor((col + .5) * canvas.width / 80), Math.floor((row + .5) * canvas.height / 96), 1, 1).data[0];
    return {
      anchor: buffer[8][8].char,
      span: buffer[8][8].span,
      coveredCell: buffer[10][10].char,
      coveredInk: pixel(10, 10),
      outsideInk: pixel(12, 10),
    };
  });
  expect(glyph).toMatchObject({ anchor: "█", span: { w: 4, h: 4 }, coveredCell: " ", outsideInk: 0 });
  expect(glyph.coveredInk).toBeGreaterThan(100);

  await guides.selectOption("1×1");
  await expect(grid).toHaveAttribute("gridlines", "");
  await expect(grid).toHaveAttribute("grid-step-y", "1");
});

test("snaps teletext mosaics to the 2×3 Auto footprint during clicks and drags", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  await page.goto("/ucode?tab=grid");
  const grid = page.locator(".layer-editor__viewport gridui-canvas");
  const guides = page.getByLabel("Gridlines", { exact: true });
  await guides.selectOption("2×3");
  // The teletext family is curated to 24 ornaments in catalogue order, and the full block is
  // not among the first 24 — the search is the way to reach the rest of the set.
  await page.getByLabel("Search glyphs").fill("63 contiguous");
  await page.getByRole("button", { name: /^Mosaic 63 contiguous \(/ }).click();
  await expect(page.getByLabel("Footprint").locator("option:checked")).toHaveText("Auto (2×3)");

  const bounds = (await grid.locator("canvas").boundingBox())!;
  const pointer = (col: number, row: number) => ({
    x: bounds.x + bounds.width * (col + .5) / 80,
    y: bounds.y + bounds.height * (row + .5) / 96,
  });
  const hit = pointer(9, 8);
  const end = pointer(15, 8);
  await page.mouse.move(hit.x, hit.y);
  await page.mouse.down();
  await page.mouse.move(end.x, end.y);
  await page.mouse.up();

  await guides.selectOption("off");
  const hidden = pointer(17, 11);
  await page.mouse.click(hidden.x, hidden.y);

  const stamps = await grid.evaluate(element => {
    const { buffer } = element as HTMLElement & { buffer: { assetId?: string; span?: { w: number; h: number } }[][] };
    return buffer.flatMap((row, y) => row.flatMap((cell, x) => cell.assetId === "teletext-mosaic:contiguous:63" ? [{ x, y, span: cell.span }] : []));
  });
  expect(stamps).toEqual([
    ...[8, 10, 12, 14].map(x => ({ x, y: 6, span: { w: 2, h: 3 } })),
    { x: 16, y: 9, span: { w: 2, h: 3 } },
  ]);
});

test("hides Latin-1 entries and uses square Auto footprints for drawing and Press Start 2P glyphs", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  await page.goto("/ucode?tab=grid");
  const search = page.getByLabel("Search glyphs");
  const library = page.locator(".grid-editor-sidebar .sidebar-section--glyphs");
  const chips = library.locator(".sidebar-chars-grid").getByRole("button");
  await search.fill("Ù");
  // The family filter (All / teletext / terminal / sprite / emoji) lives in the same section,
  // so the count has to be taken over the chip grid rather than every button in it.
  await expect(chips).toHaveCount(0);

  await page.getByLabel("Gridlines", { exact: true }).selectOption("2×3");
  const grid = page.locator(".layer-editor__viewport gridui-canvas");
  const canvas = grid.locator("canvas");
  const bounds = (await canvas.boundingBox())!;
  const footprint = page.getByLabel("Footprint").locator("option:checked");

  // A box-drawing glyph is a `symbol`, and the collection excludes that kind by decision, so the
  // grapheme input is the supported way to place one — the Auto footprint rule is the same.
  await page.getByLabel("Active brush grapheme").fill("┡");
  await expect(footprint).toHaveText("Auto (2×2)");
  await canvas.click({ position: { x: bounds.width * 9.5 / 80, y: bounds.height * 9.5 / 96 } });

  // A terminal glyph is reachable from the library, and its chip carries a bitmap rather than a
  // character — Press Start 2P draws it, and the footprint is square.
  await search.fill("ASCII A");
  const chip = library.getByRole("button", { name: /^ASCII A/ });
  const chipBounds = (await chip.boundingBox())!;
  expect(chipBounds.width).toBeCloseTo(chipBounds.height, 0);
  await expect(chip).toHaveAttribute("title", /Press Start 2P/);
  expect(await chip.locator(".catalogue-bitmap i.active").count()).toBeGreaterThan(0);
  await chip.click();
  await expect(footprint).toHaveText("Auto (2×2)");
  await canvas.click({ position: { x: bounds.width * 13.5 / 80, y: bounds.height * 9.5 / 96 } });
  const stamps = await grid.evaluate(element => {
    const { buffer } = element as HTMLElement & { buffer: { char: string; span?: { w: number; h: number } }[][] };
    return [8, 12].map(col => ({ char: buffer[8][col].char, span: buffer[8][col].span }));
  });
  expect(stamps).toEqual([{ char: "┡", span: { w: 2, h: 2 } }, { char: "A", span: { w: 2, h: 2 } }]);
});

test("browses numbered map levels and zooms through Earth, Moon, and Australia", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  await page.goto("/ucode?tab=layer");
  const map = page.getByLabel("Map", { exact: true });
  const rows = page.getByRole("group", { name: "Select map layer" });
  const out = page.getByRole("button", { name: "Zoom out one map level" });
  const canvas = page.locator(".world-map-layout .ucode-viewport gridui-canvas");
  const clickMap = async (x: number, y: number) => {
    const box = (await canvas.boundingBox())!;
    await page.mouse.click(box.x + box.width * x, box.y + box.height * y);
  };

  await expect(rows.locator(".layer-row__state[aria-hidden]")).toHaveText(["01", "02", "03", "04", "05"]);
  await clickMap(.25, .25);
  await expect(rows.getByRole("button", { name: /L300.*Northwest region/ })).toHaveAttribute("aria-pressed", "true");
  await clickMap(.125, .25);
  await expect(rows.getByRole("button", { name: /L400.*Northwest · Northwest/ })).toHaveAttribute("aria-pressed", "true");
  await out.click();
  await expect(rows.getByRole("button", { name: /L300.*Northwest region/ })).toHaveAttribute("aria-pressed", "true");

  // The Moon is its own anchor, so it is a root in the Map select.
  await map.selectOption({ label: "Moon" });
  await expect(canvas).toHaveAttribute("cols", "80");
  await expect(canvas).toHaveAttribute("rows", "96");
  await expect(out).toBeDisabled();
  await clickMap(.75, .75);
  await expect(rows.getByRole("button", { name: /L300.*Southeast region/ })).toHaveAttribute("aria-pressed", "true");
  await out.click();
  await expect(rows.getByRole("button", { name: /L200.*Moon/ })).toHaveAttribute("aria-pressed", "true");

  // Australia is not a root: it is the world map's south-east quadrant, authored rather than
  // resampled, so it is reached by walking into it rather than selected from the map list.
  await map.selectOption({ label: "World overview" });
  await expect(out).toBeDisabled();
  const overview = (await canvas.boundingBox())!;
  await clickMap(.75, .75);
  await expect(rows.getByRole("button", { name: /L300.*Australia/ })).toHaveAttribute("aria-pressed", "true");
  await clickMap(.75, .75);
  await expect(rows.getByRole("button", { name: /L400.*Australia · Southeast/ })).toHaveAttribute("aria-pressed", "true");

  const region = (await canvas.boundingBox())!;
  expect(region.width).toBeGreaterThanOrEqual(overview.width);
  // A drilled-in view may be a pair (160 columns) rather than a single map, so the aspect is
  // checked against the canvas's own dimensions instead of an assumed 80.
  const regionCols = Number(await canvas.getAttribute("cols"));
  const regionRows = Number(await canvas.getAttribute("rows"));
  expect(region.width / regionCols).toBeCloseTo(region.height / regionRows);

  // The overview inset exists while standing *inside* the region, not on it.
  const inset = page.getByRole("button", { name: "Return to Australia overview" });
  await expect(inset).toBeVisible();
  await expect(inset.locator("gridui-canvas")).toHaveAttribute("cols", "80");
  await out.click();
  await expect(rows.getByRole("button", { name: /L300.*Australia/ })).toHaveAttribute("aria-pressed", "true");
  await expect(inset).toHaveCount(0);
  await map.selectOption({ label: "World overview" });
  await expect(canvas).toHaveAttribute("cols", "160");
});

test("uses the compact editor controls and defaults the Glyphs set to All", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  await page.goto("/ucode?tab=glyphs");
  const sidebar = page.getByRole("complementary", { name: "Glyph and asset library" });
  const search = sidebar.getByRole("searchbox", { name: "Search glyphs" });
  const set = sidebar.getByRole("combobox", { name: "Glyph set" });
  await expect(set).toHaveValue("all");
  await expect(search).toHaveAttribute("placeholder", "Search glyphs");
  await expect(search).toHaveCSS("font-size", await set.evaluate(element => getComputedStyle(element).fontSize));
  await search.fill("Ù");
  await expect(sidebar.getByRole("listbox").getByRole("button")).toHaveCount(0);

  await page.goto("/ucode?tab=pixel");
  const pixel = page.getByRole("complementary", { name: "Pixel Editor tools" });
  const tools = pixel.getByRole("group", { name: "Drawing tools" }).getByRole("button");
  await expect(tools).toHaveCount(5);
  expect(await tools.evaluateAll(buttons => new Set(buttons.map(button => button.getBoundingClientRect().top)).size)).toBe(1);
  await expect(pixel.getByRole("slider", { name: "Frame duration" })).toBeInViewport();
});

test("keeps the World map settings and layer-link fields compact", async ({ page }) => {
  await page.setViewportSize({ width: 522, height: 606 });
  await page.goto("/ucode?tab=layer");
  const stack = page.getByRole("complementary", { name: "World stack" });
  const map = await stack.getByLabel("Map", { exact: true }).boundingBox();
  const guides = await stack.getByLabel("Gridlines", { exact: true }).boundingBox();
  expect(map!.y).toBeCloseTo(guides!.y, 0);
  const links = stack.getByRole("group", { name: "Layer links" });
  const offset = links.getByRole("spinbutton", { name: "Offset" });
  await offset.scrollIntoViewIfNeeded();
  await expect(offset).toBeInViewport();
  const add = await links.getByRole("button", { name: "Add link" }).boundingBox();
  const field = await offset.boundingBox();
  expect(field!.y).toBeCloseTo(add!.y, 0);
});
