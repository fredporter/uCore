# Install uCore on macOS

Audience: the person installing uCore on a Mac for the first time. Status words
(*Installed / Supported / Manual / Proposed / Unavailable*) are defined once in
[First-time setup and quickstart](QUICKSTART.md) and used the same way here.

uCore runs locally on your Mac: a backend on `http://127.0.0.1:8484` and a
frontend on `http://127.0.0.1:5175`, with your data under `UDOS_HOME`
(default `~/Code/.udos`). This guide covers macOS only. Linux and Sonic
hardware are separate (**Proposed** here): see
[Exchange files on Linux](FILES_ON_LINUX.md) for what Linux file exchange does
today, and do not treat this guide as a Linux install path.

## The one supported path

**Supported — clone, then run the repo's own setup script.** This is the only
path this guide presents as supported for a beginner. Everything else below is
labelled maintainer/unverified or manual, so you can tell the difference:

```sh
git clone https://github.com/fredporter/uCore.git
cd uCore
bash scripts/setup.sh
```

Then open `http://127.0.0.1:5175/setup` and follow the
[quickstart](QUICKSTART.md). If a step fails, stop and use
[Recovery](RECOVERY.md) rather than re-running installers at random.

**Manual prerequisites** — `setup.sh` checks for these and stops with a named
error if one is missing; it does not install them for you:

| Prerequisite | Why | Typical source |
| --- | --- | --- |
| Homebrew | Package manager the other tools come from | <https://brew.sh> |
| Python 3.12 | The backend environment is Python 3.12 exactly | `brew install python@3.12` |
| Node.js 22+, pnpm 9+ | The Vue frontend | `brew install node@22`, `brew install pnpm` |
| uv | Synchronises the locked backend environment | `brew install uv` |
| git | Cloning and updates | Xcode Command Line Tools or Homebrew; the full Xcode IDE is **not** required |

## What `scripts/setup.sh` does (and does not do)

Status: **Installed** — shipped on `main` and read as written; no behaviour
here is claimed beyond the script text.

- **Verifies prerequisites**: Python 3.12, Node 22+, pnpm 9+, and uv. A wrong
  version stops setup before anything is written.
- **Creates the product-owned backend environment** at `backend/.venv` from
  `backend/uv.lock` and verifies it. It **refuses a symlinked** `backend/.venv`
  — a shared environment from another product is unsupported; see
  [Backend environment ownership and recovery](BACKEND_ENVIRONMENT.md).
- **Creates `UDOS_HOME`** (`logs/`, `data/`, `config/`) and syncs locked
  vendor modules when `vendor/sources.yaml` is present.
- **Installs frontend dependencies** with pnpm and builds the frontend if no
  build exists yet.
- **Installs launchd agents** for the server, frontend, menu bar app and a
  watchdog, then starts them. Your user services auto-start at login because
  of these agents, not because an installer daemon keeps running.
- **Removal:** `bash scripts/setup.sh --uninstall` removes the launchd agents
  and the `UDOS_ROOT` shell lines. It deliberately **keeps** `backend/.venv`
  and `node_modules`; the script prints the manual `rm -rf` commands for those
  paths. Uninstalling uCore does not delete your `UDOS_HOME` data, your Vault,
  or your secrets — back them up yourself before any removal (see
  [Recovery](RECOVERY.md)).

## Scripts that are not the supported beginner path

Three scripts overlap. Only the first row is supported for a beginner install;
the others are recorded honestly so nobody has to guess what they do.

| Script | What it does, as read | Status for a beginner |
| --- | --- | --- |
| `scripts/setup.sh` | The supported path above: prerequisites check, owned venv, `UDOS_HOME`, launchd agents | **Supported** |
| `scripts/install.sh` | Also runs `setup.sh`, but first clones/updates the repo itself — on an existing checkout it runs `git reset --hard origin/<branch>`, discarding uncommitted work. It clones from the `uDosGo/uCore` organisation, which does not match the `fredporter/uCore` remote used everywhere else (recorded stale by K07). | **Manual / maintainer-unverified** — do not use on a checkout with work you care about |
| `scripts/bootstrap.sh` | Installs Homebrew, Python, Node, pnpm and git, then clones and calls `install.sh`. Its documented form is `curl -fsSL … \| bash`: remote code runs with your permissions and no chance to read it first. | **Manual / maintainer-unverified** — if you use it, download and read it first; it is not presented here as the supported path |

These hazards are flagged, not fixed, by this card: script repair (org name,
`reset --hard`, trust wording) is deferred maintainer work, recorded in the
K08 handover. No installer in this repository is run by uCore itself; installing
is always your manual step on the machine.

## After install

1. Confirm the frontend opens at `http://127.0.0.1:5175` and finish
   [first-time setup](QUICKSTART.md) in the browser.
2. Optional, same machine: the Popcorn menu bar, clipboard history and Safari
   Dock app — see [Install Snackbar on macOS](SNACKBAR_MACOS.md).
3. Optional: a local Ollama model for offline AI — see
   [Offline models, apps and skills](OFFLINE_MODELS_APPS_AND_SKILLS.md).
   You can also continue without AI.
4. Anything already broken? Go to [Recovery](RECOVERY.md) before reinstalling.
