import { defineConfig } from "@playwright/test";

/**
 * K5 disposable walkthrough config (S5.2).
 *
 * The main playwright.config.ts pins baseURL to the shared dev server on
 * :5175, whose Vite proxies /api to the LIVE backend. This walk must never
 * run there: it targets the disposable Vite on :5184 (VITE_API_ORIGIN ->
 * the disposable loopback backend on :18484). Run with:
 *
 *   K5_WALKTHROUGH=1 npx playwright test e2e/knowledge-k5-walkthrough.spec.ts \
 *     --config playwright.k5.config.ts
 */
export default defineConfig({
  testDir: "./e2e",
  testMatch: "knowledge-k5-walkthrough.spec.ts",
  timeout: 120_000,
  use: {
    baseURL: process.env.K5_PREVIEW_URL || "http://localhost:5184",
    browserName: "chromium",
    viewport: { width: 1280, height: 800 },
    colorScheme: "light",
  },
});
