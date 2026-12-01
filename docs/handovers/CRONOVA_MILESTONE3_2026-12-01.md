# Cronova milestone 3 — recovery matrix

1 December 2026 · uCore Engineering · macOS arm64 · Cronova v0.5.0 (`cronova-v0.5.0-darwin-arm64`)

Milestone 3 of [the Cronova supervision plan](../plans/CRONOVA_RUNTIME_SUPERVISION.md):
what happens when the scheduler, the executor, or the whole machine stops at the wrong
moment. Fixture only: disposable SQLite, loopback console on an ephemeral port, DAGs whose
tasks sleep or exit so each failure mode is deliberate.

## Results

| Failure | What Cronova did | Verdict |
| --- | --- | --- |
| **Scheduler killed, executor alive** | task kept running; after restart the run finished `success` | **restart is transparent** |
| **Executor killed, scheduler alive** | `probe task … connection refused` logged ~**4×/s** while the task sat `running`; on executor return: `task lost (executor has no record)` → task `failed`, reason `executor lost` | bounded failure, no duplicate |
| **Scheduler restarted, in-process executor** | interrupted task marked `failed` immediately, reason `executor lost` | explicit, not silent |
| **Freeze 2.5 min (sleep/wake proxy)** | missed minutes ran on resume — 03:32 at **+1 s**, 03:33 at **+4 s**, then the cadence realigned to :02 | **catch-up within the window** |
| **Overlap** (`max_active_runs: 1`) | second run `queued`, executed after the first; cancelling the queued run worked | overlap guard holds |
| **Timeout** (`timeout: 5` on a 45 s task) | task `failed` at the limit, `try_number: 1` | enforced |
| **Cancellation** | `cancel` → `{"cancelled": true}`, run `cancelled` | works on queued and running |

## What this means for uCore

1. **`executor lost` is an uncertain outcome, not a failure of the work.** Cronova cannot
   know whether the side effect happened. uFlow's occurrence ledger must treat that state
   the way it treats any interrupted claim — reconcile, never assume — which is exactly
   what `test_timing.py::test_admission_is_deterministic_and_idempotent` already asserts
   for repeated delivery.
2. **A closed laptop produces a burst.** Two missed minutes drained in four seconds. Any
   admission path that assumed one wakeup per minute needs to tolerate several in quick
   succession. Idempotency by occurrence id makes that safe; timing-based assumptions do not.
3. **Restart transparency depends entirely on the executor.** With the in-process executor,
   restart means the work is gone. With the socket executor, the scheduler can die and the
   run completes. **The socket executor is therefore the baseline for anything longer than
   a second**, and the in-process mode is for fixtures only.
4. **Executor loss is loud.** ~4 error lines per second per lost task, indefinitely, until
   the executor returns. With `-retention 2160h` defaults that is a log-growth risk: rotate,
   and alert on the rate rather than the individual line.
5. **Missed-window policy belongs to uCore.** Cronova ran the missed minutes because it
   sees them as due. If a schedule should not catch up, uCore must suppress it at admission
   (stale revision, grace window), not rely on the scheduler to skip.

## Not covered

- **Real reboot** and real lid-close: approximated by SIGKILL and SIGSTOP. launchd-mediated
  startup ordering is untested until the service is installed under supervision.
- **DST transitions**: not exercised here; `timing.py::resolve_local` already handles the
  nonexistent/duplicate wall times, and Cronova would deliver the wakeup a host clock later.
- **Linux amd64**: the same script and fixture apply; no artefact evidence yet.
- **Pools under contention**: only `max_active_runs` overlap was tested, not pool sizing.

## Reproduce

Fixture: `cronova serve -dags <dir> -db <tmp>/m3.db -http 127.0.0.1:<port>` plus
`cronova-executor -sock <tmp>/sock/executor.sock` for the executor cases. DAGs used:
a 25 s task with `max_active_runs: 1`, a 45 s task with `timeout: 5`, and a
`* * * * *` heartbeat. Everything ran from the pinned Depot artifact, offline.
