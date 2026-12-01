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
