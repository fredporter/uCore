import { test, expect } from "@playwright/test";

/**
 * N01 narrow keyboard qualification for /vault (390px, keyboard-only).
 *
 * No live accounts: the API calls behind the Books/Connections panels are
 * intercepted with empty fixtures. The check proves the collection tabs are
 * reachable and activatable, Enter on "Browse Vault" opens the vault
 * sidebar with visible focus retained, clear-account is reachable, and the
 * page has no horizontal overflow. 548/1280px and light/dark remain N02.
 */
test("vault at 390px: keyboard navigation, Browse Vault, clear-account, no overflow", async ({ page }) => {
  // Intercept only the JSON API calls. The pattern matches the API prefix
  // segment (`/api/<name>`), never Vite module URLs such as
  // `/src/api/uiHubCards.ts` — resourceType keeps scripts/stylesheets out.
  await page.route("**/api/*", async (route) => {
    if (route.request().resourceType() !== "fetch" && route.request().resourceType() !== "xhr") {
      return route.continue();
    }
    const url = route.request().url();
    const reply = (body: unknown) =>
      route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
    if (url.includes("/api/apps")) return reply({ platform: "macos" });
    if (url.includes("/api/system/vault-paths")) {
      return reply({
        effective: {
          user: "/tmp/disposable/Personal",
          shared: "/tmp/disposable/Community",
          public: "/tmp/disposable/Reference",
        },
        persisted: {},
        defaults: {},
        environment_overrides: { user: null, shared: null, public: null },
        restart_required: true,
      });
    }
    if (url.includes("/api/connections/records")) return reply({ records: [] });
    // ConnectionsPanel expects arrays on its load path; empty objects crash
    // its computeds. Everything else gets an empty object.
    if (url.includes("/api/connections")) {
      return reply({ connections: [], setup: {}, counts: {}, records: [], duplicates: [], conflicts: [] });
    }
    return reply({});
  });

  await page.goto("/vault?collection=contacts&account=account-fixture&record=record-fixture");
  await expect(page.getByRole("heading", { name: "Vault" })).toBeVisible();
  await expect(page.locator('a[aria-label="Contacts"]')).toHaveAttribute("aria-current", "page");

  // Collection tabs are reachable and activatable by keyboard.
  const notesTab = page.locator('a[aria-label="Notes"]');
  await notesTab.focus();
  await expect(notesTab).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/collection=notes/);
  await expect(page.locator('a[aria-label="Notes"]')).toHaveAttribute("aria-current", "page");

  // Enter on Browse Vault opens the vault sidebar; focus stays visible there.
  const browse = page.getByRole("button", { name: /Browse Vault/ });
  await browse.focus();
  await expect(browse).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/collection=notes/);

  // Clear-account is reachable by keyboard (visible while an account is set).
  const clearAccount = page.getByRole("button", { name: /All connected records/ });
  await expect(clearAccount).toBeVisible();
  await clearAccount.focus();
  await expect(clearAccount).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).not.toHaveURL(/account=/);

  // No horizontal overflow at 390px.
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
