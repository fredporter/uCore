# Cronova diagnostics surface — supervisor state where the routines are

4 December 2026 · uCore Engineering · macOS arm64

The supervisor was reachable and invisible: `/api/system/ops` reported it correctly and
nothing in the product read the answer. This round adds two read-only surfaces and
registers Cronova in the default service registry. Nothing here can start, stop or
restart Cronova; the only permitted actions are *look* and *reload the page*.

## What was actually true before the change

- `:8090` `serve` with the unix-socket executor, pinned `v0.5.0`
  (`/api/info` → `version: v0.5.0`, `executor: unix://…/sock/executor.sock`,
  `auth_enabled: false`).
- One DAG, `ucore_maintenance_shadow`, `* * * * *`, unresumed since 1 December — 4,595
  task instances, latest run `success`.
- `$UDOS_HOME/config/service-registry.yaml` **did not exist**, so
  `load_service_registry()` fell back to `_DEFAULT_SERVICES` — snackbar and ollama.
  `/api/server/health` answered `2`, and the Popcorn Services Health item counted two
  services. Cronova was absent from the one place services are listed.

## What was added

| File | Change |
| --- | --- |
| `backend/app/services/cronova_probe.py` | `next_wakeup`, `last_state`, `last_run_id`, `failures`, `attempt`; `_fetch_text` for the `text/plain` attempt log |
| `backend/app/utils/config_loader.py` | `cronova` in `_DEFAULT_SERVICES` (no `restart` key) |
| `frontend-vue/src/surfaces/snackbar/panels/CronovaSupervisor.vue` | new; one fetch of `/api/system/ops`, `compact` and block modes |
| `SnackbarRoutinesPanel.vue` | block mount, own `load()`, after the routine list |
| `SnackbarSurface.vue` | one compact line on the dashboard |

No new Popcorn menu id: `popcorn_menu.FIELDS` stays the closed four-item vocabulary, and
Cronova appears through the existing `services` item. No change to
`UCodeSurface.vue`, no new interactive control, no `docs/plans/UI_ACTION_INVENTORY.tsv`
entry.

## The request budget

Three bounded GETs while healthy (`/readyz`, `/api/overview`, `/api/info`), two more only
while something is failing (`/api/runs/{run_id}` → `tasks[].id`, then
`/api/tasks/{id}/log`). A test pins the healthy case at exactly three. Nothing parses a
cron expression: `next_wakeup` is the console's own string — `due`, `in 1m`, `paused` —
taken verbatim, because a computed timestamp would be a second clock disagreeing with the
first.

An unreadable log appends **no** reason and leaves the status untouched. A missing tail is
not a broken console, and an attempt log that fails to load has no business moving a
supervisor from `up` to `degraded`.

## The one thing worth writing down

The registry probe is **liveness-only** — it GETs `/readyz` and nothing else — while the
Routines block is **pin-qualified**: a drifted version is `degraded`, never `up`. The two
can therefore disagree, and both are right: `/server?tab=services` says "the process is
answering", the block says "the answering process is not the pinned build". The block
names the drift (`0.4.9 vs expected 0.5.0`) rather than leaving the disagreement silent.
That asymmetry is deliberate and is the reason `service_entry()` carries no version
comparison of its own.

## Live readings after the change

```
GET /api/server/health            count: 3
  snackbar 8484 up · ollama 11434 up · cronova 8090 up
GET /api/surfaces/popcorn/menu    fields: open-ucore, services, snackmachine, clipboard (4)
POST /api/server/services/cronova/restart
  409 {"error": "This service has no managed restart adapter"}
GET /api/system/ops supervisor
  up · 0.5.0 · pin_ok true · next_wakeup "due" · last_state "success"
  dags 1 · failing 0 · activity 24 · attempt {}
```

The two notes the probe emits on this host are both real and both load-bearing:
`unix://…/sock/executor.sock executor: running tasks are lost if the scheduler restarts`
and `console authentication disabled; loopback binding is load-bearing`.

## Registry policy

The live `$UDOS_HOME/config/service-registry.yaml` is untracked, so it cannot be review-
able on its own; the registration that matters is the default in `config_loader.py`, which
survives a fresh install and shows up in a diff. The live file is written to say what this
host actually runs — snackbar, ollama, cronova. It is deliberately **not** a copy of
`config/service-registry.example.yaml`: the example's `hivemind` and `vault-mcp` are closed
here, and copying them would manufacture two down services so a label looks fuller.

## Checks run

```
backend:   pytest tests -q                       1575 passed
frontend:  npm run type-check                    vue-tsc clean (exit 0)
frontend:  npx vitest run                        75 files, 289 tests passed
scripts/check_home_path_policy.py                OK
git diff --stat docs/plans/UI_ACTION_INVENTORY.tsv   (empty — no new control)
```

The frontend acceptance test asserts `findAll('button')` is empty in all four render modes,
because a surface with no button in its markup has no handler anyone can wire up by
accident.
