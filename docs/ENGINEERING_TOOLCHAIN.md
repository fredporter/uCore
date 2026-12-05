<!-- path-policy: allow-literals -->
# Engineering toolchain — installation and standalone app guide

**Board cutover.** uEngineering owns the editable development board, approval
decisions, round checkouts, review evidence and Actions receipts. uCore keeps
the surface links only. Every legacy Kanban command — launch, export, advance,
round settings and paid dispatch — has been removed from uCore. Use the
uEngineering dashboard at `http://127.0.0.1:3486/`.

**Tag: Advanced Users / Engineering.** Entries under this tag install
machine-level tools, open localhost listeners, or change the host trust store.
They are optional for ordinary uDOS use and must be reviewed before they run.

Owner: Engineering (Cline rounds, `ucdev` launcher). Lifecycle: development
hosts only. Budget: no paid services, no cloud resources. Removal: see
[Removal and rollback](#removal-and-rollback).

The workspace-level summary lives in
[DEV_ENGINEERING.md](../../DEV_ENGINEERING.md#advanced-users--engineering). This
document is the repo-owned detail: what gets installed, how it is verified, and
how the Safari standalone runtime is produced.

## Relationship to the external development rules

Development stays external. You write and review code in VS Code with Copilot or
Cline, or drive Cline CLI from macOS Terminal. uCore hosts surfaces, services and
contracts; it does not become an IDE, and nothing here reintroduces the retired
in-app Dev Mode.

Every tool below is an adjunct to that setup — the terminal-side equivalent of an
editor extension. `cline` is the Cline CLI, `fzf` is the selector behind
`uc`/`ucdev`/`ucusr`, Playwright is the capture/test harness, and `mkcert` only
exists so the installed runtime can be reviewed over HTTPS. None of them edits
source on its own or holds state that belongs to uFlow.

## Documentation maintenance

Use the `udos-document-organisation` and `udos-documentation-index` skills for
source ownership, moves and indexing. Both are owned by uEngineering now:
`~/Code/uEngineering/skills/`, listed with `python3 engineering.py skills`.
The `knowledge-curation`, `teletext-graphics`, and `teletext-page` Skills
also live in uEngineering. The [developer recipe catalogue](http://127.0.0.1:3486/recipes)
selects examples rendered by the uCore preview.
Content changes go to uFlow through the `uflow-handoff` skill instead of being
written in this repository.

Engineering card `2081d` pinned and verified the original upstream Kanban
package through Depot. The board itself has since been replaced: uEngineering
owns the cards, approvals and rounds, and the pinned package is retained only as
a rollback artefact. The npm global install remains the last-known setup for the
retired board.

## What the toolchain provides

| Tool | Purpose | Floor | Verify | Removal |
| --- | --- | --- | --- | --- |
| Node.js | Vite, Playwright, CLI clients | 22 | `node -v` | Remove via nvm or `brew uninstall node` |
| pnpm | Workspace install and scripts | 9 | `pnpm -v` | `corepack disable pnpm` or `npm uninstall -g pnpm` |
| Cline CLI | Reviewed multi-step development rounds | 3.0.76 | `python3 scripts/kanban_toolchain.py --check cline` | Deselect the managed prefix |
| uEngineering | Board, approvals, rounds and Actions receipts | Python 3.10 | `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:3486/` | Stop the dashboard process |
| fzf | Selector used by `ucmd.py` (`uc`, `ucdev`, `ucusr`) | 0.40 | `fzf --version` | `brew uninstall fzf` / `apt remove fzf` |
| Playwright browsers | WebKit captures and Chromium e2e | matches `@playwright/test` | `pnpm exec playwright --version` | `pnpm exec playwright uninstall --all` |
| mkcert + local CA | Trusted HTTPS for the standalone app | 1.4 | `mkcert -CAROOT` | `mkcert -uninstall`, then `brew uninstall mkcert` |

Playwright browsers are installed per project into
`~/Library/Caches/ms-playwright`; the golden baselines stay on Chromium because
that is where they were captured.

## Quick start

```sh
cd ~/Code/uCore

# Report what is present and what is missing. Changes nothing.
bash scripts/install-engineering-toolchain.sh --check

# Install only what is missing.
bash scripts/install-engineering-toolchain.sh
```

| Flag | Effect |
| --- | --- |
| `--check` | Report only. Exits non-zero when a required tool is missing. |
| `--dry-run` | Print the commands that would run, without running them. |
| `--no-https` | Skip `mkcert` and the local CA. Use when the standalone app is not needed. |
| `--help` | Usage. |

The script is idempotent: every step is guarded by a presence test, so running
it twice is safe. It never writes credentials and never edits a repository.

## Verification

Each line below is an observation, not a claim that the tool works:

```sh
node -v                     # v22.x or newer
pnpm -v                     # 9.x or newer
cline --version             # 3.x
fzf --version               # 0.4x
cd frontend-vue && pnpm exec playwright --version
mkcert -CAROOT              # prints the CA directory
security find-certificate -c mkcert /Library/Keychains/System.keychain
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3486/   # 200 when uEngineering serves
```

Then exercise the reviewed catalogue:

```sh
python3 ~/Code/uCore/scripts/ucmd.py --mode dev --list
python3 ~/Code/uCore/scripts/ucmd.py --mode dev --select check-toolchain
```


## Standalone web app (Safari Add to Dock)

On macOS Sonoma or later, run the installer from the uCore checkout:

```sh
bash scripts/enable-engineering-https.sh install
```

The installer checks certificate trust and confirms the install page, manifest,
and PNG icon files respond over HTTPS before opening Safari at the app root.
Choose **File → Add to Dock**, review the uCore diamond, then click **Add**.
If an existing web app shows a stale icon, open its **Settings → General**,
click its icon and choose `frontend-vue/public/icon-1024.png`.
[Apple’s Safari web app guide](https://support.apple.com/en-ca/104996)

The app uses `https://localhost:5176`. On macOS, the installer and the
`start` command register a per-user LaunchAgent that serves this listener
across logins. Vite proxies uCore and Snackbar API requests to the local
backend. Engineering opens Cline Kanban in Safari on port 3484. The existing
Kanban supervisor owns that separate development process.

```sh
bash scripts/enable-engineering-https.sh status
bash scripts/enable-engineering-https.sh stop
```

Certificates live under `${UDOS_HOME:-$HOME/Code/.udos}/runtime/engineering-https`.
If the certificate trust check fails, run `mkcert -install` and retry.
The `stop` command unloads and removes the HTTPS LaunchAgent. To remove the
app, also move it to the Trash from `~/Applications` in Finder.

## Manifest and service worker

`vite-plugin-pwa` serves `/manifest.webmanifest`, injects the manifest link and
registers a service worker **only when `UCORE_PWA_DEV=1`**. Normal development
runs without a worker, because a worker in the dev loop serves stale assets after
edits. `scripts/enable-engineering-https.sh` sets the flag, which is why the
standalone install path still works:

```sh
UCORE_PWA_DEV=1 bash scripts/enable-engineering-https.sh start
```

Without the flag, `GET /manifest.webmanifest` returns the SPA HTML and Safari has
nothing to install — that is expected, not a fault.

- The manifest declares `id: "/"`, `display: "standalone"`, `scope: "/"` and a
  180/192/512/1024 icon set. A stable `id` keeps the app identity stable when
  `start_url` or the icon set changes.
- The icon is a faceted brilliant-cut diamond: a flat table, angled crown, girdle
  and a four-facet pavilion converging on the culet, drawn in `#58a6ff`
  (dark-theme primary) on `#111318` (surface) with facet lines in the surface
  colour. `frontend-vue/public/icon.svg` is the vector source; the PNGs are
  rendered from it. Every SVG declares an intrinsic `1024×1024` size — Safari
  falls back to 150 px when an SVG only has percentage dimensions, which blurs
  the favicon.
- The 192 px PNG serves the tab, `icon-180.png` the pinned tile and Add to Dock,
  and `mask-icon.svg` (monochrome silhouette, `color="#58a6ff"`) the Safari
  pinned tab. `application-name`, `apple-mobile-web-app-title` and
  `apple-mobile-web-app-capable` name the installed app.
- No `maskable` variant is shipped: macOS applies its own squircle to web app
  icons, and a maskable icon (with its 80% safe zone) rendered noticeably small
  in the Dock.
- If a reload looks stale during a standalone check, unregister the worker in
  Safari → Develop → Service Workers.

### Installer behaviour

`enable-engineering-https.sh status` always exits zero and reports the
certificate, its expiry, CA trust and the live listener. `start` reissues a
certificate that is expired, lacks the `localhost` SAN, or expires within
`UCORE_CERT_MIN_SECONDS` (default one week) instead of serving a broken origin.
`stop` only signals a Vite process that belongs to this checkout, so a stale pid
file after a reboot cannot terminate an unrelated process.

## Host launchd agents

No agent is installed by these scripts. uEngineering can run as the user
LaunchAgent `com.udos.uengineering` or in a terminal; it is the only Engineering
service that listens on loopback. Inspect it with
`launchctl print gui/$UID/com.udos.uengineering`, restart it with
`launchctl kickstart -k gui/$UID/com.udos.uengineering`, and stop it by booting
that job out or pressing Ctrl-C in its terminal.

The retired board supervisor, `com.udos.kanban-supervisor`, no longer has a
program in this repository. If a plist remains on the host, boot it out with
`launchctl bootout gui/$UID/com.udos.kanban-supervisor` and delete the plist;
nothing here recreates it.

### Retired agents (29 November 2026)

Four agents were booted out because their programs no longer exist. Each plist
is preserved under `$UDOS_HOME/runtime/retired-launchd` with a receipt; nothing
in this repository recreates them.

| Label | Observed failure |
| --- | --- |
| `com.udos.ucore-autonomy` | `backend/health/autonomy_engine.py` deleted in the repository split; exit 2 every 6 h; logged to the legacy `~/.ucore/logs` |
| `com.udos.archive-maintenance` | `/Users/fredbook/Code/DevStudio/scripts/run-archive-maintenance.sh` missing; never completed a run |
| `com.udos.driftguard` | `DevStudio/scripts/drift-watch.sh` missing; exit 78 `EX_CONFIG` every 300 s |
| `com.udos.icloud-sync` | `DevStudio/snacks/icloud-sync/macos/icloud-sync.sh` missing; exit 78 `EX_CONFIG` every 900 s |

Receipts: `com.udos.ucore-autonomy.retirement.json` and
`retired-2026-11-29.json`. Restore a retired agent only with a program that
exists and a `UDOS_HOME` log destination. `~/.ucore` and `~/.udos` remain as
symlinks to `$UDOS_HOME`; no code should write through those names.

## Removal and rollback

| Item | Removal |
| --- | --- |
| `devOptions` / manifest icons | Revert the hunk in `frontend-vue/vite.config.ts` |
| HTTPS instance | `bash scripts/enable-engineering-https.sh stop` |
| Certificates | `rm -rf "${UDOS_HOME:-$HOME/Code/.udos}/runtime/engineering-https"` |
| Local CA | `mkcert -uninstall` (admin approval) |
| Installed web app | `rm -rf ~/Applications/uCore.app` |
| Toolchain tools | See the removal column in [What the toolchain provides](#what-the-toolchain-provides) |

Nothing here writes to `$HOME` outside standard tool locations, `~/Applications`
for the web app, and `UDOS_HOME` for certificates. Neither script adds a launchd
job.

## Related

- [Development Engineering guide](../../DEV_ENGINEERING.md) — workflow, launcher, visual review
- [Gate C Matter pilot](plans/GATE_C_MATTER_PILOT.md) — hardware gate that stays queued
- `frontend-vue/scripts/capture-surfaces.mjs` — the WebKit capture used as review evidence
- `config/engineering-commands.json` — reviewed `ucdev` entries


## Depot-managed Cline CLI

uCore Engineering owns launcher selection and rollback. SonicScrewdriver owns
Depot registration and retention. Wizard review owns publication of distribution
catalogue provenance. The npm lock lives in `config/kanban-toolchain`; the two
upstream tarballs are retained through Sonic under the versioned IDs
`kanban-0.1.70` and `cline-3.0.76`. Verify both with `sonic depot verify`.
The install checks their pinned SHA-256 before it opens a new prefix.

Using Node 22 and its matching npm, seed a cache in a disposable staging checkout
of the two lock inputs with `npm ci --ignore-scripts --no-audit --no-fund --cache
"$cache"`. The seed downloads the graph for the current platform. Retain this
cache as a separate, platform-labelled Depot artifact if shipping an offline
installation. Use the same Node and npm versions for seed and install.

```sh
python3 scripts/kanban_toolchain.py --depot "$depot" --cache "$cache" \
  --destination "$prefix"
export UCORE_KANBAN_TOOLCHAIN="$prefix"
python3 scripts/kanban_toolchain.py --check cline
```

Use an absolute, new prefix under the settings-resolved `UDOS_HOME/toolchains`
for the host install. `npm ci` runs offline with scripts disabled. A successful
installation writes `install.json` with the Node path, lock and tarball digests,
installed versions and entry-point digests. Changing the lock or a selected
entry point causes the launcher to reject the selection.

For `2081d`, the Depot retention receipt is
`Depot/receipts/2081d-kanban-toolchain-retention.json`. Sonic verification
passed for both upstream tarballs and the macOS arm64 npm cache
(`kanban-cline-npm-cache-macos-arm64`). The tarballs match the npm lock's
upstream URLs and integrity values. All three artifacts match the published
catalogue's SHA-256 digests and byte counts.

The pinned Kanban 0.1.70 native runtime does not ship a `cline-pass` provider.
That failed route remains historical evidence on `b8c39`; do not select it for
new rounds. The active route uses topped-up Cline Credits with provider `cline`
and model `deepseek/deepseek-v4.1-flash-1017`, the cheapest model verified
through the Cline CLI (`deepseek/deepseek-chat` returns 404 on the gateway;
`deepseek/deepseek-v4-flash` returned 403 on some surfaces). Card `2081d`
records that choice. Cline Pass remains historical qualification evidence only.

## Manual rounds and Cline

The operator drives every Cline session. uEngineering reserves the primary
checkout, records the starting commit, and gates approval on a pushed commit,
successful CI for that commit, and review evidence bound to it. The Cline
handoff text on the round page is pasted into the operator's own session.

Nothing in uCore starts, schedules or pays for a Cline session. The previous
automation was removed with the board:

| Retired entry point | Was |
| --- | --- |
| `scripts/dev_kanban.py` | launch, export and verify the loopback board |
| `scripts/kanban_supervisor.py` | heal the board, refresh `kanban.json`, readiness |
| `scripts/kanban_cli_round.py` | scheduled read-only Plan dispatch |
| `scripts/kanban_advance.py` | advance cards that passed their gates |
| `scripts/kanban_round_settings.py` | backfill round settings on cards |
| `scripts/preview_server.py` and the approvals API | worktree previews, captures and annotations |
| `backend/app/services/round_*.py` | board-to-git reconciliation |
| `com.udos.kanban-supervisor`, `com.udos.kanban-plan-dispatch` | launchd jobs for the above |

Card, board, approval and round state now lives in uEngineering under
`$UDOS_HOME/runtime/engineering`. The legacy Cline board export, round receipts
and archived worktrees stay available for audit; `$UDOS_HOME/runtime/kanban-paused`
is no longer read by any code and can be removed.
