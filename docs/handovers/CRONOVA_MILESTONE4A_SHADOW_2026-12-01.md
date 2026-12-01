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

**Durability caveat:** the instance runs under `nohup`, so it survives a shell exit but
not a logout or reboot. Seven nights needs a launchd unit (`deploy/com.cronova.plist` ships
with the release); that is a persistent service install and therefore a maintainer
decision, not something to slip in.

## Cutover gate

Seven nights of receipts with:
- **zero** `owner-lagging` — the in-process scheduler never missed a job, so Cronova
  taking the clock would not paper over an existing failure;
- **zero** `owner-ahead` — nothing runs early by surprise;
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
