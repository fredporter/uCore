import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "*.av02.spec.ts",
  outputDir: ".av02-test-results",
  use: {
    baseURL: process.env.AV02_PREVIEW_URL || "http://localhost:5176",
    browserName: "chromium",
    viewport: { width: 1440, height: 900 },
    colorScheme: "light",
  },
});
