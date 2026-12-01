# Cronova milestone 4a — shadow mode for the maintenance clock

1 December 2026 · uCore Engineering · macOS arm64

First half of milestone 4. Nothing is switched over: this round makes the comparison
possible and shows it cannot run anything.

## Why only one of the two clocks needs a shadow period

| Surface | Ledger | Duplicate risk | Treatment |
| --- | --- | --- | --- |
| Timing wakeup (`/api/host/schedules/tick`) | `occurrence` table, deterministic ids | **none** — `claim_due` is idempotent, `admit_due` reattaches to an existing run | single owner flag |
| Maintenance jobs (backup, vault_sync, dedupe, compact) | `maintenance_state.json`, no claims | **real** — side effects, no occurrence identity | seven-night shadow window |

Treating the timing wakeup as if it needed shadowing would have been ceremony; treating
maintenance as if it did not would have been a bug.

## What exists now

- `backend/app/services/maintenance_shadow.py` — pure projection. Verdicts per job:
  `agrees`, `due-now` (inside a five-minute grace), `owner-lagging` (due and not run
  today), `owner-ahead` (ran before its time), `blocked` (no standing grant),
  `paused` (scheduler stopped). `admitted` is hard-coded to 0.
- `POST /api/system/maintenance/shadow` — projections plus a JSONL receipt under
  `$UDOS_HOME/runtime/shadow/<date>.jsonl`; identity-gated.
- `GET /api/system/maintenance/shadow?days=7` — agreement per day and every
  disagreement, bounded to 30 days.
- `MaintenanceScheduler.state_snapshot()` — the read-only state view the projection needs.
- `ucore_maintenance_shadow` DAG — `* * * * *`, one fixed `curl` to the projection path.
- 19 tests. The ones that matter: the projection **cannot invoke a skill** (the runner is
  monkeypatched to raise and the projection still returns), and it **does not touch
  scheduler state** (the state file is byte-identical afterwards).

## Live window (started 1 December, 12:05 local)

Running from the pinned Depot artifact, unmodified: `$UDOS_HOME/toolchains/cronova-v0.5.0`,
state under `$UDOS_HOME/cronova` (db, logs, dag, projects, private socket), loopback on
`:8090`, **remote executor** so a scheduler restart no longer loses work. One DAG:
`ucore_maintenance_shadow`, `* * * * *`, posting to the live uCore on `:8484`.

First projection, against the real scheduler:

```
owner inproc  paused false  jobs 9  agrees 7  admitted 0
counts {agrees: 7, blocked: 2}
  backup 03:00 agrees
  vault_sync 04:00 agrees
  tasker_sync 04:05 agrees
  docs_mirror_sync 04:10 blocked | no standing grant
  brain_sync 04:15 agrees
  clipboard_maintenance 04:30 agrees
  spool_prune 04:35 blocked | no standing grant
  flow_dedupe 04:40 agrees
  spool_compact 04:45 agrees
```

Seven agreements and the two genuinely unauthorised jobs — the baseline the cutover
needs. Receipts accumulate in `$UDOS_HOME/runtime/shadow/<date>.jsonl`.

**Bug found by running it:** the DAG builders accepted a `schedule` argument and never
emitted it, so every DAG was manual-only. The window registered cleanly, ran once when
triggered by hand, and then sat silent — exactly the failure that would have produced
seven nights of nothing and looked like a quiet inbox. Fixed in `101feae`; a test now
asserts the schedule survives the YAML round trip for all three builders. The first
*autonomous* run fired at 04:08:00Z.

**Durability caveat — resolved 1 December 12:52.** The instance began under `nohup`, which
survived a shell exit but not a logout. It is now a pair of `com.udos.*` launch agents
installed from `config/launchd/` by `scripts/install_launchd_cronova.sh`, sitting alongside
`com.udos.ucore-server` and `com.udos.ucore-menu` so the whole runtime is one family:

| Agent | Role | KeepAlive |
| --- | --- | --- |
| `com.udos.cronova-executor` | runs DAG tasks over the private socket | onFailure |
| `com.udos.cronova` | scheduler, loopback `:8090`, waits for the socket then `exec`s | onFailure |

Two agents rather than one because launchd supervises one program per job, and milestone 3
showed they must be separable: with the in-process executor a scheduler restart destroys
running work. `serve` blocks until the executor socket exists and then `exec`s, so launchd
supervises the real process rather than a wrapper.

Verified: `kill -9` on the scheduler → `/readyz` 000 at 6 s, **200 at 20 s**, new pid, and
the shadow window resumed without losing a tick (`clean`, no drift, receipts continuing).
`scripts/install_launchd_cronova.sh status` shows all four agents, both listeners and both
loopback bindings in one view.


## Installation identity and the loopback lock (1 December, second pass)

**Ownership is the installation, not the codebase.** A UUID is minted once under
`$UDOS_HOME/config/installation.json` (0600, atomic write, never derived from the host
name), so renaming a laptop does not create a new owner. Every projection row now carries
`owner_key: <uid>:<job>:<day>` — the duplicate-management primitive that a retry or a
wake-from-sleep burst has to collapse onto.

Live: `installation 5131d9a79c0f4083a8ba0a03b7e4609d`, `role laptop`,
`owner_key 5131d9a7…:backup:2026-12-01`.

**The console was reachable from the network.** `settings.host` defaulted to `0.0.0.0` and
the supervised service was listening on `*:8484` on a laptop that joins public Wi-Fi. Now:

- the default is `127.0.0.1`;
- startup **refuses** any non-loopback bind (`SystemExit 2`) unless `UCORE_ALLOW_REMOTE=1`
  is set deliberately, and logs a warning when it is;
- verified after restart: `lsof` shows `TCP 127.0.0.1:8484 (LISTEN)`, no `*:8484`.

**`GET /api/system/ops`** is the one call Snackbar needs — installation (uid, role, host,
created), the maintenance projection with ownership keys and `admitted: 0`, the supervisor
probe when `UCORE_CRONOVA_URL` is set, and the seven-day receipts. Read-only, and it
reports `loopback_only: true` so the UI can say so out loud.

23 tests for this pass: identity minted once and persisted 0600, existing identity never
replaced, owner keys distinct per installation and per day, loopback accepted and public
binds refused, consent required for `0.0.0.0`, drone role flipping session, ops view shape.

## Window restarted (baseline 1 December, 12:48 local)

The first day's receipts mixed four identity styles, which made ownership keys
incomparable. Rather than rewrite evidence, the day was **archived with a manifest**:

- `$UDOS_HOME/runtime/shadow-archive/2026-12-01-20261201T044822.jsonl` — 42 ticks,
  105,325 B, sha256 `1530cb462eee…`
- `…/manifest-20261201T044822.json` — reason, per-file digest, `baseline_starts`,
  `nights_required: 7`

The shadow directory is empty, and the first fresh tick wrote a single identity:

```
days 1 · stale False · clean True · identity_drift []
identities {'macbook.local-arm64-af6f24a3': 1}
cutover reasons ['1 of 7 nights observed']
```

From here the gate can only pass on a genuinely clean seven nights: fresh receipts,
zero disagreements, and no identity other than this installation. The archive keeps the
mixed day auditable if anyone later asks why the window starts on 1 December twice.

## Cutover gate

Seven nights of receipts with:
- **fresh** receipts (`stale: false`) — a dead supervisor writes nothing, and old clean
  receipts must never satisfy a window;
- **zero** `owner-lagging` — the in-process scheduler never missed a job, so Cronova
  taking the clock would not paper over an existing failure;
- **zero** `owner-ahead` — nothing runs early by surprise;
- **no identity drift** — every receipt carries this installation's `install_id`, or the
  ownership key would not line up with a later retry;
- `blocked` limited to the jobs that are genuinely unauthorised (`docs_mirror_sync`,
  `spool_prune` today), which stay blocked under either dispatcher.

## Retry and duplicate policy at cutover

Decided with the operator: interrupted jobs are retried and self-healed rather than
parked. That is only safe with duplicate management, so cutover implements a per-job,
per-day idempotency key; a retry of `backup` or `vault_sync` re-attaches to the day's
completed effect instead of repeating it. `retry_safe` on `MaintenanceJob` marks the
jobs whose bodies tolerate a retry; the key is what makes the rest safe.

## Not done yet

No flag to switch owners, no cutover, no retirement. Those are milestone 4b, gated on the
seven-night evidence above.
