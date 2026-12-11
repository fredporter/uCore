# Recovery: when something is broken

Audience: a beginner whose uCore was working (or just installed) and now is not.
Work top to bottom: find your symptom, run the read-only check, then the fix.
Rows marked **Manual** are yours to do deliberately — nothing here runs them
for you. Deep maintainer detail stays in
[Backend environment ownership and recovery](BACKEND_ENVIRONMENT.md), which is
labelled maintainer material and intentionally not copied into this guide.

Status words (*Installed / Supported / Manual / Proposed / Unavailable*) are
defined in [First-time setup and quickstart](QUICKSTART.md).

## Symptom table

| Symptom | Read-only check first | Fix / next step |
| --- | --- | --- |
| Browser cannot open uCore at all | Is the backend answering? Open `http://127.0.0.1:8484/api/health`. Then check the frontend port `5175`. Note which one fails — they are separate processes | Restart the service that is down (see “Start/restart” below). If the backend refuses to start, do not delete anything yet: read its log (`$UDOS_HOME/logs/ucore-server-stderr.log`) and the backend-environment guide |
| Backend down / 503s everywhere | `http://127.0.0.1:8484/api/health`; recent lines of the server log | **Manual:** restart the server LaunchAgent, then re-check health. Repeated crashes usually mean the owned Python environment is broken — that is maintainer recovery, linked below, not a reinstall |
| Frontend blank or connection refused on 5175 | Backend health OK but port 5175 dead means the frontend process, not your data | **Manual:** restart the frontend LaunchAgent (`com.udos.ucore-frontend`), then reload the page. A running backend with a dead frontend has lost no data |
| Popcorn menu icon missing | `launchctl print "gui/$(id -u)/com.udos.ucore-menu"` | **Manual:** re-run the menu installer from the checkout: `bash scripts/install_ucore_menu_launchd.sh`. Full steps: [Install Snackbar on macOS](SNACKBAR_MACOS.md) |
| Local AI unavailable / no models listed | Is Ollama itself running and reporting models? uCore shows one live inventory, derived from Ollama — if Ollama is offline, uCore correctly shows nothing | Start Ollama on the host, then re-open the model picker. You can also continue without AI. See [Offline models, apps and skills](OFFLINE_MODELS_APPS_AND_SKILLS.md) |
| Secrets will not save / encrypted store blocked | The backend is **fail-closed**: missing encryption, a missing key for an existing encrypted store, or a decryption failure blocks access instead of silently starting an empty store | Restore the encryption **key together with the encrypted store** from your own backup — never copy either into the repository, and never delete the store to “fix” it. Detail: [Backend environment](BACKEND_ENVIRONMENT.md) |
| Setup seed data “Needs attention” | Open the Setup location step and expand **Local seed data**; it names what is missing (Global Knowledge Library, GridCore protocols/mapping, map seeds, or place catalogue) | **Manual:** install/repair the named baseline material, then press **Recheck**. Your already-saved answers (including intentionally cleared fields) are preserved and never overwritten. **Do this later** remains available and loses nothing |
| Sync looks wrong / records missing | In Settings → Connections, read the connection's health, last-sync counts, conflicts and pending counts first | Follow [Connect an account and sync](CONNECT_ACCOUNTS_AND_SYNC.md). Remember the ceiling: fixture-proven only, `qualified: False`, live pilot operator-pending — a missing live-sync feature is expected, not data loss. Disconnecting a connection keeps local records |
| An edition/app install looks wrong | Re-read the install receipt: what was staged, verified, and which pointer is active | Roll back instead of deleting by hand (app rollback restores the recorded previous version; edition rollback restores the retained previous edition). Removal of an installed app is **Unavailable** (501, A03) — do not hand-delete `UDOS_HOME/apps/<id>` to simulate it. See [Prepare and publish an edition](EDITIONS_AND_PUBLISHING.md) |

## Start / restart (Manual)

Services are macOS launchd agents installed by `scripts/setup.sh`:

```sh
launchctl kickstart -k "gui/$(id -u)/com.udos.ucore-server"
launchctl kickstart -k "gui/$(id -u)/com.udos.ucore-frontend"
launchctl kickstart -k "gui/$(id -u)/com.udos.ucore-menu"
```

`-k` restarts the job even if it is already running. After a restart, verify in
order: backend health (`8484/api/health`), then the frontend (`5175`), then
setup if it still looks wrong. Logs live under `$UDOS_HOME/logs/` (server,
frontend, menu, watchdog).

If a service will not start at all, or the error mentions the Python
environment, a symlink, or AES-GCM/encryption, stop here: that is the
maintainer lane — [Backend environment ownership and recovery](BACKEND_ENVIRONMENT.md)
names the owned `backend/.venv`, the repair command, and the symlink refusal.
Do not point the backend at another product's environment, and do not remove
the shared target of a symlink; remove only a verified symlink itself, exactly
as that guide describes.

## What recovery never does

- It never deletes your Vault, `UDOS_HOME` data, or encrypted store to make an
  error go away.
- It never copies secrets or keys into the repository for “safekeeping”.
- It never treats a fixture-proven capability (selected-scope sync, edition
  install contract) as live-qualified. Where qualification is still owed, this
  guide set says so instead of smoothing it over.
