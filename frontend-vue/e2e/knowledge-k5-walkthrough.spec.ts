import { expect, test } from "@playwright/test";

/**
 * K5 disposable-environment browser walkthrough (S5.2).
 *
 * This is the S3 walkthrough extended: Literature topic group -> article
 * (offline read), Workflow queue surfacing, then Binder Markdown intake
 * through the existing backend intake contract. It runs against a real
 * loopback backend booted with disposable env roots only (see the dated
 * S5 addendum in docs/plans/KNOWLEDGE_K5_RELEASE_RECORD_2026-12-11.md for
 * the exact boot) — no API fixtures are intercepted and no live
 * Vault/Public root is touched.
 *
 * Gated on K5_WALKTHROUGH=1 so the ordinary golden/e2e run (which boots
 * its own dev server without the disposable roots) never pretends to have
 * run this walk. The feed-codec lane stays an explicit skip: it needs
 * udos_publishing.src.feed_codec from card 98110 C01.
 */

const RUN = process.env.K5_WALKTHROUGH === "1";
const BINDER_ID = "k5-walkthrough";

test.skip(!RUN, "set K5_WALKTHROUGH=1 with a disposable-root loopback backend (see the S5 addendum in the K5 release record)");

// The disposable Vite (5184) proxies /api to the disposable backend (18484);
// the shared dev server on 5175 proxies to the live backend and must never
// serve this walk. Run with playwright.k5.config.ts (K5_PREVIEW_URL).
const ARTICLE_URL = "/documentation?tab=wiki&source=public&article=global-knowledge/survival/water-purification.md";

test("K5 walkthrough: Literature offline read, Workflow queue, Binder intake", async ({ page }) => {
  test.setTimeout(120_000);
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));

  // The walkthrough talks to the disposable backend through the same
  // origin the page uses (Vite proxy in dev, same-origin in production).
  // page.request needs an absolute URL once the test has not navigated yet;
  // same-origin fetch (via page.evaluate) inherits the page origin instead.
  const apiJson = async <T>(path: string, init?: RequestInit): Promise<{ status: number; body: T }> =>
    page.evaluate(async ([p, i]) => {
      const response = await fetch(p, i as RequestInit);
      return { status: response.status, body: await response.json().catch(() => ({})) };
    }, [path, init] as const);

  // Prepare a disposable Binder through the existing backend contract.
  await page.goto("/documentation?tab=wiki");
  const listed = await apiJson<{ binders: Array<{ id?: string; name?: string }> }>("/api/binder/list");
  expect(listed.status).toBe(200);
  const binders = listed.body.binders || [];
  if (!binders.some((binder) => (binder.id || binder.name) === BINDER_ID)) {
    const made = await apiJson("/api/binder/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: BINDER_ID, title: "K5 Walkthrough", outcome: "Disposable K5 walkthrough Binder" }),
    });
    expect(made.status, `binder create: ${JSON.stringify(made.body)}`).toBe(200);
  }

  // 1. Literature: topic group -> article, offline reading verified.
  await expect(page.getByRole("heading", { name: "Global Knowledge" })).toBeVisible();
  await expect(page.getByText("Layer 0 canon", { exact: true })).toBeVisible();
  const survivalTopic = page.getByRole("button", { name: /Survival/ }).first();
  await expect(survivalTopic).toBeVisible();
  await survivalTopic.click();
  // On the disposable roots the Survival topic has no overview document, so
  // the reader shows the topic document list; navigate to the fixture
  // article through the reader's own article route (the same link the
  // topic list renders), then assert the offline article view.
  await page.goto(ARTICLE_URL);
  await expect(page.getByRole("heading", { name: /Water purification/i })).toBeVisible({ timeout: 15000 });
  await expect(page.getByText("Boil water.")).toBeVisible();
  await expect(page.getByText(/100% Offline/)).toBeVisible();
  await expect(page.getByText(/Base Canon/)).toBeVisible();

  // 2. Workflow: queue surface opens on the disposable Vault.
  await page.goto(`/workflow?tab=queue&binder=${BINDER_ID}`);
  await expect(page.getByRole("heading", { name: "Queue", exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Feeds" })).toBeVisible();
  await page.goto(`/workflow?tab=feeds&binder=${BINDER_ID}`);
  await expect(page.getByRole("heading", { name: "Feeds", exact: true })).toBeVisible();

  // 3. Binder Markdown intake through the existing backend contract:
  // upload a small Markdown note via the Binder Sources stage UI.
  await page.goto(`/workflow?tab=binder&binder=${BINDER_ID}`);
  await expect(page.getByRole("heading", { name: "Binders" })).toBeVisible();
  await page.getByRole("button", { name: /Sources/ }).first().click();
  const fileInput = page.locator('.stage-sources input[type="file"]').first();
  await fileInput.setInputFiles({
    name: "k5-walkthrough-note.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("---\nuid: k5-walkthrough-note\ntitle: K5 walkthrough note\ntags: [k5]\n---\n\n# K5 walkthrough note\n\nDisposable Binder intake evidence.\n"),
  });
  await expect(page.getByText(/Attached Sources Ledger \(1\)/)).toBeVisible();
  await expect(page.getByText("k5-walkthrough-note.md").first()).toBeVisible();

  // 4. Overlay precedence is pinned against the activated root by the
  // backend rehearsal (test_editions_k5_rehearsal.py); here the browser
  // only records that the reader shows the canon chip for the fixture
  // article (asserted in step 1). The feed-codec lane remains open:
  const codec = await apiJson("/api/docs/content?source=public&path=global-knowledge/survival/water-purification.md");
  expect(codec.status).toBe(200);
  test.info().annotations.push({
    type: "feed-codec-gap",
    description: "feed re-import evidence owed by 98110 C01 (uCorePub codec absent) — skipped, not claimed",
  });

  expect(pageErrors, `page errors: ${pageErrors.join("; ")}`).toEqual([]);
});
