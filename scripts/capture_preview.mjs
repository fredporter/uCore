// Capture one preview surface for annotation.
//
//   node scripts/capture_preview.mjs <url> <out.png>
//
// Run from anywhere. ESM resolves from this file's directory, so resolve
// @playwright/test through frontend-vue's package manifest instead of cwd.
import { createRequire } from "node:module";

const require = createRequire(new URL("../frontend-vue/package.json", import.meta.url));
const { webkit } = require("@playwright/test");

const [, , url, out] = process.argv;
if (!url || !out) {
  console.error("usage: capture_preview.mjs <url> <out.png>");
  process.exit(2);
}

const browser = await webkit.launch();
try {
  const page = await browser.newPage({
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    ignoreHTTPSErrors: true,
  });
  await page.goto(url, { waitUntil: "load", timeout: 30000 });
  await page.waitForTimeout(1200);
  await page.screenshot({ path: out });
  console.log(out);
} finally {
  await browser.close();
}
