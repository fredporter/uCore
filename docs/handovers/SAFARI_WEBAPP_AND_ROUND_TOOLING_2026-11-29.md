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

## Next checkpoint

AV-01 (`bf1e6`) in Plan mode with commit-mode Auto Review, four active hours,
disposable `UDOS_HOME` and fixtures; stop for review before AV-02 (`69a7d`).
