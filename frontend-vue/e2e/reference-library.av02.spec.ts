import { expect, test } from "@playwright/test";

const searchPath = "**/api/library/references/search?*";
const resolvePath = "**/api/library/references/resolve?*";

test("searches the review backend, combines filters and opens verified pinned bytes", async ({ page }) => {
  await page.goto("/library");
  await expect(page.getByRole("heading", { name: "Library & Binders" })).toBeVisible();
  const binder = page.getByRole("combobox", { name: "Binder", exact: true });
  const type = page.getByRole("combobox", { name: "Reference type", exact: true });
  const search = page.getByRole("searchbox");
  await expect(binder.locator("option[value=tour-planning]")).toHaveText("Tour Planning");
  await binder.selectOption("tour-planning");
  await type.selectOption("binder_source");
  await expect(page.getByRole("button", { name: /tour_dates/ }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /tickets.jsonl/ })).toHaveCount(0);

  await binder.selectOption("baby-shark");
  await type.selectOption("edition_output");
  await expect(page.getByRole("button", { name: /edition 1/i }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /tickets.jsonl/ })).toHaveCount(0);

  await type.selectOption("binder_source");
  const searched = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === "/api/library/references/search"
      && url.searchParams.get("q") === "tickets"
      && url.searchParams.get("binder") === "baby-shark"
      && url.searchParams.get("kind") === "binder_source";
  });
  await search.fill("tickets");
  expect((await searched).status()).toBe(200);
  const resolved = page.waitForResponse(response =>
    new URL(response.url()).searchParams.get("id") === "binder_source:baby-shark:src_tickets");
  await page.getByRole("button", { name: /^tickets\.jsonl Baby Shark · Binder source/ }).click();
  expect((await resolved).status()).toBe(200);
  await expect(page.getByRole("button", { name: /spend_windows/ })).toHaveCount(0);
  const reader = page.getByRole("region", { name: "Reference reader" });
  await expect(reader.getByText("Verified pinned revision")).toBeVisible();
  await expect(reader.locator("pre")).toContainText('"ticket_id":"T-101"');
  if (process.env.AV02_SCREENSHOT) await page.screenshot({ path: process.env.AV02_SCREENSHOT });

  await search.fill("no-reference-expected-for-this-query");
  await expect(page.getByText("No references found")).toBeVisible();
});

test("shows loading, unavailable catalogue, error and live retry", async ({ page }) => {
  let unblock!: () => void;
  const hold = new Promise<void>(resolve => { unblock = resolve; });
  await page.route(searchPath, async route => {
    await hold;
    await route.fulfill({ status: 503, json: {} });
  }, { times: 1 });
  await page.goto("/library");
  await expect(page.getByText("Loading references…")).toBeVisible();
  unblock();
  await expect(page.getByRole("alert")).toContainText("Reference catalogue unavailable");
  await page.route(searchPath, route => route.fulfill({ status: 500, json: {} }), { times: 1 });
  await page.getByRole("button", { name: "Retry search" }).click();
  await expect(page.getByRole("alert")).toContainText("Could not load references");
  await page.getByRole("button", { name: "Retry search" }).click();
  await expect(page.getByRole("button", { name: /^tickets\.jsonl Baby Shark · Binder source/ })).toBeVisible();
});

test("opens an earlier edition from the live catalogue and shows that its pin is unavailable", async ({ page }) => {
  await page.goto("/library?binder=tour-planning");
  const resolved = page.waitForResponse(response =>
    new URL(response.url()).searchParams.get("id") === "edition:tour-planning:0");
  await page.getByRole("button", { name: /— edition 0/i }).click();
  expect((await resolved).status()).toBe(200);
  await expect(page.getByRole("alert")).toContainText("Pinned revision unavailable");
});

test("refuses unverified content and retries against the review backend", async ({ page }) => {
  await page.route(resolvePath, route => route.fulfill({
    json: { state: "unavailable", verified: false, preview: "must not render" },
  }), { times: 1 });
  await page.goto("/library?binder=baby-shark");
  await expect(page.getByRole("combobox", { name: "Binder", exact: true })).toHaveValue("baby-shark");
  await page.getByRole("button", { name: /^tickets\.jsonl Baby Shark · Binder source/ }).click();
  await expect(page.getByRole("alert")).toContainText("Pinned revision unavailable");
  await expect(page.getByText("must not render")).toHaveCount(0);
  await page.getByRole("button", { name: "Retry opening" }).click();
  await expect(page.getByText("Verified pinned revision")).toBeVisible();
});
