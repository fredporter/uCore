import vue from "@vitejs/plugin-vue";
import fs from "node:fs";
import path from "path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { defineConfig } from "vitest/config";
import { VitePWA } from "vite-plugin-pwa";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PORT = parseInt(process.env.VITE_PORT || "5175", 10);
const API_ORIGIN = process.env.VITE_API_ORIGIN || "http://localhost:8484";

/**
 * Cross-repo aliases resolve against the workspace root that holds the sibling
 * repositories (uCode, uConnect, …). A card worktree lives at
 * ~/.cline/worktrees/<task>/<repo>, where "../.." is the worktrees directory
 * rather than that root, so honour UCORE_CODE_ROOT and fall back to ~/Code
 * whenever the sibling repository is not where the relative path expects it.
 */
function resolveCodeRoot(): string {
  const explicit = process.env.UCORE_CODE_ROOT;
  if (explicit) return path.resolve(explicit);
  const sibling = path.resolve(HERE, "../..");
  if (fs.existsSync(path.join(sibling, "uCode/packages/gridcore"))) return sibling;
  const home = process.env.HOME;
  return home ? path.resolve(home, "Code") : sibling;
}

const CODE_ROOT = resolveCodeRoot();


const require = createRequire(import.meta.url);
const fontAssetRoots = [
  "material-symbols/outlined.css",
  "@fontsource/inter/400.css",
  "@fontsource/jetbrains-mono/400.css",
  "@fontsource/merriweather/400.css",
  "@fontsource/press-start-2p/400.css",
  "@fontsource/vt323/400.css",
].map((entry) => path.dirname(require.resolve(entry)));

export default defineConfig({
  cacheDir: process.env.UCORE_VITE_CACHE_DIR,
  plugins: [
    vue({
      template: {
        compilerOptions: {
          // Treat iconify-icon as a custom element (not a Vue component)
          isCustomElement: (tag) => tag === "iconify-icon",
        },
      },
    }),
    VitePWA({
      registerType: "autoUpdate",
      // Off during normal development: a service worker in the dev loop serves
      // stale assets after edits. The standalone install path opts in with
      // UCORE_PWA_DEV=1, which scripts/enable-engineering-https.sh sets.
      devOptions: {
        enabled: process.env.UCORE_PWA_DEV === "1",
        type: "module",
        navigateFallback: "index.html",
      },
      manifest: {
        // Keep the app identity stable when its launch route or icon set changes.
        id: "/",
        name: "uCore",
        short_name: "uCore",
        description: "Local-first uDOS workspace and developer environment",
        theme_color: "#111318",
        background_color: "#111318",
        display: "standalone",
        start_url: "/",
        scope: "/",
        icons: [
          { src: "/icon-180.png", sizes: "180x180", type: "image/png" },
          { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "/icon-1024.png", sizes: "1024x1024", type: "image/png" },
        ],
      },
      workbox: {
        navigateFallback: "/index.html",
        maximumFileSizeToCacheInBytes: 4 * 1024 * 1024,
        runtimeCaching: [{
          urlPattern: ({ url }) =>
            url.pathname.startsWith("/api/workspace") ||
            url.pathname.startsWith("/api/editor/files") ||
            url.pathname.startsWith("/api/system/settings") ||
            url.pathname.startsWith("/api/user/preferences") ||
            url.pathname.startsWith("/api/identity"),
          handler: "NetworkFirst",
          options: { cacheName: "ucore-workspace", networkTimeoutSeconds: 3, expiration: { maxEntries: 100, maxAgeSeconds: 86400 } },
        }],
      },
    }),
  ],
  resolve: {
    alias: [
      // Local src alias
      { find: "@", replacement: path.resolve(HERE, "src") },
      // Cross-repo aliases (resolve to ~/Code/<repo>)
      { find: "@uCodePlus", replacement: path.resolve(CODE_ROOT, "uCodePlus") },
      // Seed assets have one home: uCode/seeds/gridcore. No frontend copies.
      { find: "@ucode-seeds", replacement: path.resolve(CODE_ROOT, "uCode/seeds/gridcore") },
      {
        find: "@HomeNest",
        replacement: path.resolve(CODE_ROOT, "uConnect/homenest-console"),
      },
      {
        find: "@usxd-browser",
        replacement: path.resolve(CODE_ROOT, "uConnect/usxd-browser"),
      },
      {
        find: "@usx-pkg",
        replacement: path.resolve(CODE_ROOT, "uConnect/packages/usx"),
      },
      {
        find: "@udos/usx-tokens",
        replacement: path.resolve(HERE, "../packages/usx-tokens"),
      },
      // Subpath alias (listed first) so @udos/gridcore/<module> resolves to the
      // canonical source as a leaf import — avoids pulling the full index/bridge
      // into the frontend type-check.
      {
        find: /^@udos\/gridcore\/(.+)$/,
        replacement: path.resolve(CODE_ROOT, "uCode/packages/gridcore/src/$1"),
      },
      {
        find: "@udos/gridcore",
        replacement: path.resolve(
          CODE_ROOT,
          "uCode/packages/gridcore/src/index.ts",
        ),
      },
      {
        find: "@udos/viewport-renderer",
        replacement: path.resolve(
          CODE_ROOT,
          "uCode/packages/viewport-renderer/src/index.ts",
        ),
      },
    ],
  },
  test: {
    // Node 26 defines a global `localStorage` that stays undefined without
    // --localstorage-file and shadows jsdom's. The setup file installs a working
    // store for every suite so storage-backed stores can initialise.
    setupFiles: [path.resolve(HERE, "src/tests/setup.ts")],
  },
  server: {
    port: PORT,
    strictPort: true,
    host: "localhost",
    fs: {
      allow: [
        path.resolve(HERE, ".."),
        path.resolve(CODE_ROOT, "uCode/packages"),
        // The approvals matrix draws the shared After Hours fixtures from the
        // uCodePlus checkout, which is outside this project root.
        path.resolve(CODE_ROOT, "uCodePlus/fixtures"),
        // Seed assets are read from their canonical home in the uCode checkout.
        path.resolve(CODE_ROOT, "uCode/seeds/gridcore"),
        ...fontAssetRoots,
      ],
    },
    hmr: { host: "localhost" },
    proxy: {
      // Route API calls to aiohttp backend in local dev.
      "/api": {
        target: API_ORIGIN,
        changeOrigin: true,
        ws: true,
      },
      "/snackmachine": {
        target: API_ORIGIN,
        changeOrigin: true,
      },
    },
  },
});
