<!-- path-policy: allow-literals -->
# Safari web app and round tooling repair — 29 November 2026

Owner: uCore Engineering tooling. Lifecycle: one repair round; no deployment,
no publication, nothing committed. Acceptance surface:
`docs/ENGINEERING_TOOLCHAIN.md`, `DEV_ENGINEERING.md` (workspace) and cards
`efbce`, `bf1e6`, `69a7d`, `55528`, `a7e78`.

## Objective

Repair the Safari web app icon and installer path, prove the Cline Kanban export
is complete, and prepare stable autonomous/background development rounds.

## Changed paths

| Path | Change |
| --- | --- |
| `frontend-vue/public/icon.svg`, `favicon.svg` | Intrinsic 1024×1024 instead of percentage size |
| `frontend-vue/public/mask-icon.svg` | New monochrome Safari pinned-tab tile |
| `frontend-vue/index.html` | `apple-touch-icon` sizes, `mask-icon`, application/apple app metadata |
| `frontend-vue/vite.config.ts` | Manifest `id: "/"`, `scope: "/"`, 180 px icon |
| `scripts/enable-engineering-https.sh` | Status exit, certificate validity, pid reconciliation, process ownership |
| `scripts/dev_kanban.py` | `--verify` compares `kanban.json` with the Cline boards |
| `scripts/kanban_supervisor.py` | `--readiness`, log-handle cleanup |
| `config/engineering-commands.json` | `check-kanban`, `kanban-ready` |
| `docs/ENGINEERING_TOOLCHAIN.md` | Icon/installer/launchd detail |
| `~/Code/DEV_ENGINEERING.md`, `~/Code/DEV_HANDOVER.md` | Round contract and current state |

Host state (not in a repository): four broken agents were booted out and their
plists moved to `$UDOS_HOME/runtime/retired-launchd` with receipts —
`com.udos.ucore-autonomy` (missing program, legacy log path) and the
`DevStudio` trio `com.udos.archive-maintenance`, `com.udos.driftguard` and
`com.udos.icloud-sync` (exit 78 `EX_CONFIG`). `com.udos.kanban-supervisor`
remains healthy.

## Verification

| Check | Result |
| --- | --- |
| `bash -n scripts/enable-engineering-https.sh` | pass |
| `enable-engineering-https.sh status` with no listener | exit 0 (was 1) |
| `enable-engineering-https.sh start` on an orphaned listener | attach, pid refreshed |
| `enable-engineering-https.sh stop` | exit 0, listener closed |
| `GET /manifest.webmanifest` over HTTPS | 200, `id: "/"`, 180/192/512/1024 |
| WebKit icon probe | `icon.svg` and `favicon.svg` naturalWidth 1024 (was 150) |
| WebKit install probe | one registration, controller true after reload |
| `pnpm build` | exit 0, precache 127 entries, `dist/sw.js` |
| `dist/manifest.webmanifest`, `dist/index.html` | `id: "/"`, `mask-icon`, Apple meta present |
| `python3 scripts/dev_kanban.py --verify` | 12 boards, 182 cards, in sync |
| `python3 scripts/kanban_supervisor.py --readiness` | exit 0; AV-01 ready, AV-02..04 blocked in order |
| `python3 scripts/check_content_contract.py` | 9 pre-existing teletext contrast errors, none in changed files |
| `python3 scripts/check_home_path_policy.py` | OK |
| `git diff --check` | clean |
| `pnpm exec vitest run` (frontend) | 198 passed / 54 files |
| launchd audit of `~/Library/LaunchAgents/com.udos.*.plist` | 9 agents remain, every program present; 4 retired into `$UDOS_HOME/runtime/retired-launchd` |

Not run: the backend suite (`pnpm test`); no backend file changed.

## Unverified

- The Safari **File → Add to Dock** menu item and the resulting app tile need a
  hand check in Safari. WebKit is Safari's engine, not Safari itself.
- Safari keeps a per-origin install registry; repeated install/remove cycles can
  disable Add to Dock even on a fresh port. Remove the app through Finder or
  Launchpad rather than deleting the bundle.
- Cline agent sessions remain operator-started. `kanban_supervisor.py` heals the
  board; it does not launch agents, and no unattended durability is claimed.

## Rollback

- Revert the listed paths to `82d9937`.
- Restore the retired agent with the receipt's `restore` command.
- `bash scripts/enable-engineering-https.sh stop` and delete
  `$UDOS_HOME/runtime/engineering-https` to remove the certificate and log.

## 30 November 2026 — Approvals surface, A1 to A4

The round tooling has a surface. `Engineering → Approvals` lists live cards with
their git facts (`git cherry` patch equivalence, not commit hashes), flags what
contradicts reality, previews a card in a disposable runtime, takes markup back
to Cline, and now settles the round.

| Commit | What it added |
| --- | --- |
| `b77aeab` | `services/round_state.py`, `GET /api/approvals`, the Approvals tab |
| `bc6e355` | `services/preview_registry.py`, `scripts/preview_server.py`, preview start/open/stop |
| `b286b7b` | A3: `scripts/capture_preview.mjs`, `services/annotations.py`, capture/annotate routes, markup dialog |
| `a4f0963` | A4: `services/round_accept.py`, `POST /api/approvals/{card}/round`, approve/reconcile/park |
| `698063a` | frontend test storage fix (28 failures were Node 26 shadowing jsdom) |

Two behaviours worth remembering:

- `runtime.sendTaskSessionInput` answers `ok` for a card that has no session — it
  reports another session's state. Annotation delivery therefore checks
  `workspace.getState` first and records `queued` when the card is quiet. The
  first A3 smoke was a false "delivered"; its receipt was corrected in place.
- `workspace.saveState` is the board's own write path and takes `expectedRevision`,
  so a settle either lands on the revision the surface read or conflicts. Nothing
  deletes a branch or worktree: the CLI's `task trash` does, this does not.

Live: `69a7d` (AV-02) was reconciled on 30 November — `review` → `trash` at board
revision 187, receipt
`$UDOS_HOME/runtime/approvals/69a7d/rounds/20261130T033409-31bdd6aa.json`, branch
`sprint/av-02-reference-pins` and its worktree kept, preview stopped. Auto Review
is back on for `55528` (AV-03) and `a7e78` (AV-04) in **`pr` mode only** — it can
open a review request but never lands a commit, so `round_accept` stays the only
thing that settles a round. Readiness now reports AV-03 ready and AV-04 waiting on
it.

Suites: backend 1128 passed; frontend 203 passed across 57 files; `vue-tsc` clean;
production build completes.

Still open: A5 (contradiction notifications with deep links), A6 (optional board
tab), the Safari Add to Dock hand check, and `3f238`, which sits in Review with no
commits — it needs a decision, not a reconcile.

## 30 November 2026 — previews repaired for non-uCore repositories

Two cards could not preview at all, for two different reasons, and one of those
reasons was a real path bug rather than a missing file.

| Symptom | Cause | Repair |
| --- | --- | --- |
| `3f238` "no built frontend found (worktree or shared dist)" | discovery only knew `frontend-vue/dist`; Groovebox builds `groovebox-vue` into `app/static` and serves it from FastAPI | `resolve_frontend` finds a Vite app in `frontend-vue`, `groovebox-vue`, `frontend`, `web`, `ui`, builds it into the preview runtime, and falls back to an existing build or a `demo/` page |
| `3f238` "No module named uvicorn" | the backend ran under uCore's venv, which has no `uvicorn`, and the launchd PATH has no Homebrew | `pick_python` prefers the repository's `.venv`, then the uCore venv, then `python3`, then `/opt/homebrew/bin/python3`, and checks the framework imports |
| `5dd99` "no backend directory" | uCode is a runtime/CLI repository: no `backend/`, no app shell | previews may be static: `--api` is optional and `/api/*` answers 404 with a reason; its `packages/viewport-renderer/demo` page is the surface |
| `5dd99` demo "Bundles not found" then `Unexpected token '<'` | `packages/*/dist` is a pnpm **symlink**; the host resolved it outside the root, failed its containment check and served `index.html` as JavaScript | traversal written as `..` is still refused, symlinked build output inside the tree is served |

Both previews are live and were checked in WebKit, not only by HTTP:
`3f238` on `http://127.0.0.1:5300/` (worktree build + uvicorn on 5400, `/api` proxied
to FastAPI, zero console errors) and `5dd99` on `http://127.0.0.1:5301/`
(`demo-static`, bundle 133 KB as `application/javascript`, terminal prompt
rendering, zero console errors). WebKit itself was healthy throughout — the
Playwright WebKit build launched and captured pages on the first try, so nothing
in the browser was repaired.

Suites: backend 1142 passed (preview tests 6 → 20).

AV-01 (`bf1e6`) in Plan mode with commit-mode Auto Review, four active hours,
disposable `UDOS_HOME` and fixtures; stop for review before AV-02 (`69a7d`).

## 30 November 2026 — uCode gets an app shell, and the console goes quiet

**uCode app shell.** uCode had only a bundle demo page, so card `5dd99` had
nothing to preview. The worktree now carries `shell/` on
`sprint/ucode-app-shell` (`2fb0175`, `b88adc7`): a static, framework-free shell
with section navigation, a host for the five `TabHost` surfaces, a browser over
`library/catalogue.json`, and an About page that states the boundary. No bundler,
no framework, no network — it is chrome over what uCode already owns, and the
README boundary table says so.

The preview serves it as `repo-shell`: the repository root is the document root
and `shell/index.html` is the entry, so `packages/` and `library/` resolve by
relative path. Dotfiles and `node_modules` are refused by the host, which matters
because that strategy exposes the checkout.

Verified in WebKit on `http://127.0.0.1:5301/`: nav `Display / Library / About`,
status `renderer ready`, tabs `terminal teletext pixel grid layer`, library
listing **9 real titles** (`ucode-library/1`) with detail panes, zero console
errors. The first attempt died with `SyntaxError: Unexpected EOF` because a
comment contained the glob `packages/*/dist` — the `*/` closed the comment.

**CORS nit closed.** `frontend-vue/src/api/base.ts` defaulted to
`http://localhost:8484` while the app runs on `127.0.0.1`, so every API call was
cross-origin and the backend's preflight refusal of `X-Udos-Profile` broke chat
history. The default is now the page origin (absolute, so `new URL()` and
`EventSource` still work); `VITE_SNACKBAR_URL` / `VITE_UCORE_URL` still override
it. WebKit check: every `/api` request on `127.0.0.1:5175`,
`/api/chat/history` → 200 `{"conversations": []}`, zero console errors.

**Groovebox.** Nothing to push: `main` is `6690795` on both the checkout and
`origin/main`, the card worktree is clean, and the only commits not on the remote
are empty `refs/kanban/checkpoints/*` markers for card `3f238` — bookkeeping, not
work.

Suites: backend 1144 passed; frontend 205 passed across 58 files; `vue-tsc` clean.
