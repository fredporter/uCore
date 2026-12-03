<!-- path-policy: allow-literals -->
# Engineering toolchain — installation and standalone app guide

**Board cutover.** uEngineering owns the editable development board.
The Kanban launch, export and paid-dispatch commands below describe the
legacy installation. Their entry points have been retired from uCore.
Use the uEngineering dashboard at `http://127.0.0.1:3486/`.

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
editor extension. `cline` and `kanban` are the Cline clients, `fzf` is the
selector behind `uc`/`ucdev`/`ucusr`, Playwright is the capture/test harness, and
`mkcert` only exists so the installed runtime can be reviewed over HTTPS. None of
them edits source on its own or holds state that belongs to uFlow.

## Documentation maintenance

Use [document organisation](maintainer/udos-document-organisation/SKILL.md)
for source ownership and moves, and [Documentation indexing](maintainer/udos-documentation-index/SKILL.md)
for discovery, search and reader checks. Workspace Cline entry points live
under `.cline/skills/`. Cards `c68be`, `1a80a` and `3e852` use these checks.

Engineering card `2081d` tracks pinning and verifying the original upstream
Kanban package through Depot and qualifying the install, updates and rollback.
The npm global install remains the current setup. The native board owns card
and session data. The workspace export is generated from the native boards.

## What the toolchain provides

| Tool | Purpose | Floor | Verify | Removal |
| --- | --- | --- | --- | --- |
| Node.js | Vite, Playwright, CLI clients | 22 | `node -v` | Remove via nvm or `brew uninstall node` |
| pnpm | Workspace install and scripts | 9 | `pnpm -v` | `corepack disable pnpm` or `npm uninstall -g pnpm` |
| Cline CLI | Reviewed multi-step development rounds | 3.0.76 | `python3 scripts/kanban_toolchain.py --check cline` | Deselect the managed prefix |
| Cline Kanban | Local board on `127.0.0.1:3484` | 0.1.70 managed pin | `python3 scripts/kanban_toolchain.py --check kanban` | Deselect the managed prefix |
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
kanban --version            # 0.1.x
fzf --version               # 0.4x
cd frontend-vue && pnpm exec playwright --version
mkcert -CAROOT              # prints the CA directory
security find-certificate -c mkcert /Library/Keychains/System.keychain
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

Two agents belong to this toolchain. Both are user LaunchAgents under
`~/Library/LaunchAgents`, and neither is installed by these scripts.

| Label | Program | Interval | Purpose |
| --- | --- | --- | --- |
| `com.udos.kanban-supervisor` | `scripts/kanban_supervisor.py --ensure` | 60 s | Heal the loopback board and refresh `kanban.json` |

`kanban_supervisor.py` writes `$UDOS_HOME/logs/kanban-supervisor.log`. Check it
with `launchctl print gui/$UID/com.udos.kanban-supervisor` or
`python3 scripts/kanban_supervisor.py --status`. Remove it with
`launchctl bootout gui/$UID/com.udos.kanban-supervisor` and delete the plist.
Engineering → Tools and Popcorn → Services Health use the same state-API health
probe and supervisor launcher; neither surface starts a second board process.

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


## Depot-managed Kanban and standalone Cline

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
python3 scripts/kanban_toolchain.py --check kanban
python3 scripts/kanban_toolchain.py --check cline
```

Use an absolute, new prefix under the settings-resolved `UDOS_HOME/toolchains`
for the host install. `npm ci` runs offline with scripts disabled. A successful
installation writes `install.json` with the Node path, lock and tarball digests,
installed versions and entry-point digests. Changing the lock or a selected
entry point causes the launchers to reject the selection.

Set the same `UCORE_KANBAN_TOOLCHAIN` in the supervisor's environment at a reviewed
cutover. An already-running board keeps its existing binary until restarted.
Rollback by restoring the previous selection, or by unsetting the variable to
use the prior local installation, then restarting the board through the existing
supervisor. Keep the verified prior prefix and its receipt through qualification.
Remove superseded prefixes after review and use Sonic's retention workflow and
receipts for the corresponding Depot artifacts. Board and session data stay with
Cline.

For `2081d`, the Depot retention receipt is
`Depot/receipts/2081d-kanban-toolchain-retention.json`. Sonic verification
passed for both upstream tarballs and the macOS arm64 npm cache
(`kanban-cline-npm-cache-macos-arm64`). The tarballs match the npm lock's
upstream URLs and integrity values. All three artifacts match the published
catalogue's SHA-256 digests and byte counts.

At the operator checkpoint, confirm there are no active board sessions.
Restart the board through the supervisor with the verified prefix selected
and keep `--skip-shutdown-cleanup` on the board invocation. Confirm the listener
uses the selected entry point, the loopback board returns HTTP 200, and
`python3 scripts/dev_kanban.py --verify` passes. If a check fails, restore the
previous supervisor selection, restart the board, and repeat the checks.

The pinned Kanban 0.1.70 native runtime does not ship a `cline-pass` provider.
That failed route remains historical evidence on `b8c39`; do not select it for
new rounds. Card `2081d` was reopened on 2 December with Cline usage billing and
the verified DeepSeek route.

The active automated route uses topped-up Cline Credits with provider `cline`
and model `deepseek/deepseek-v4.1-flash-1017`, the cheapest model verified through the Cline CLI (`deepseek/deepseek-chat` returns 404 on the gateway; `deepseek/deepseek-v4-flash` returned 403 on some surfaces).
Card `2081d` records that choice. Cline Pass remains historical qualification
evidence only; it is not the default automated provider.

### Legacy Kanban pause

The maintainer owns `$UDOS_HOME/runtime/kanban-paused` during the Engineering cutover.
Its presence blocks uCore board startup and standalone Plan dispatch while preserving
the generated `kanban.json` view. The marker costs no model calls. The supervisor
only exports while paused, including when an older LaunchAgent passes `--tick`.
Phase advancement requires an explicit `--advance` or `kanban_advance.py --apply`.

For a complete host pause, disable and unload both Kanban LaunchAgents and stop
the legacy board with shutdown cleanup disabled. The marker is honored by the
uCore launchers. Direct invocation of the upstream Kanban binary bypasses it.
Keep the board data, receipts, and worktrees available for reconciliation.
Remove the marker only at the end of the cutover, after the replacement owns
dispatch and legacy launch paths are retired.

### Recurring standalone Plan dispatch

Run `scripts/kanban_cli_round.py --tick` from the owning uCore checkout on a
dedicated Engineering LaunchAgent. Set `UCORE_KANBAN_TOOLCHAIN` to the verified
managed prefix for both the scheduler and the operator. Keep the board supervisor
on heal and export. Five-minute ticks use no model budget while idle.

Use `--next` to inspect eligibility and `--arm CARD` to select one card
explicitly. A tick rechecks board eligibility, consumes the selection, and runs
one read-only Plan in the clean primary `main` checkout. It never creates a
branch or worktree. The scheduled and manual Plan entry points share the executor
lock under `UDOS_HOME/runtime/rounds/cli`. Historical cards and
the manual holds on `ac963`, `f919b` and `b8c39` are excluded. The runner stops
at Plan review and records the usual receipt and trace. Review failures before
arming a retry.

The generated Plan prompt names the primary checkout explicitly and tells the
agent not to create a branch or worktree. Newer operator-approved acceptance
notes override incompatible historical gates retained in a card's narrative;
for `2081d`, the Cline Credits/DeepSeek route supersedes the retired native
Cline Pass gate.

The local job is `com.udos.kanban-plan-dispatch`. Inspect it with
`launchctl print gui/$UID/com.udos.kanban-plan-dispatch`. Unload that job before
removing its plist from `~/Library/LaunchAgents`. Preserve run receipts and logs
under `UDOS_HOME`.
