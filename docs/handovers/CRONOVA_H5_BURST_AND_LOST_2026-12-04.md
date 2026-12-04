# H5 — catch-up burst and executor-lost reconciliation

4 December 2026 · uCore Engineering · macOS arm64

Card **H5 · Catch-up burst and executor-lost reconciliation in uFlow** has three items:
prove admission under a burst, treat executor loss as uncertain, and record the Cronova
run id beside the uFlow receipt. All three are implemented in the timing ledger and the
maintenance scheduler; nothing new is exposed over HTTP and no frontend code changed.

## What was broken, measured

`claim_due` read the due rows and then updated each one **unconditionally**, so two
wakers that selected the same row both "won" it. Measured with two threads on one
database file, 25 due occurrences, five at a time:

| Claim path | claims | unique | duplicate claims |
| --- | --- | --- | --- |
| pre-round: `SELECT` then unconditional `UPDATE` | 30 | 25 | **5** |
| this round: `BEGIN IMMEDIATE` + `UPDATE … AND status='pending'` | 25 | 25 | **0** |

The loser's update now reports `rowcount = 0` (measured: 0 for the row already claimed,
0 again for the same row), which is the value the claim loop branches on. The same pass
drains a backlog larger than its own limit, because the wakeup loop simply comes back:
25 due occurrences admitted **10 / 10 / 5** across four wakeups, one run each.

`admit_due` also treated *any* durable receipt as success. After a restart,
`recover_interrupted_runs()` marks the run `interrupted`, and the next tick marked the
occurrence **completed** — the effect was recorded as done although nobody knew whether
it had happened, and `_is_due` had no notion of `retry_safe`, so an interrupted `backup`
was replayed on the following tick.

## What changed

**Burst admission** (`backend/app/services/timing.py`)

- `claim_due` opens a `BEGIN IMMEDIATE` transaction, releases claims older than
  `STALE_CLAIM_SECONDS = 900` (three times the 300 s run budget, so a slow run is never
  stolen) back to `pending`, and appends a claim only when its conditional update
  changed exactly one row.
- `limit` is exposed through `admit_due`, so the drain is explicit rather than
  accidental; the bound stays 10 per wakeup.

**Uncertain outcomes**

- `admit_due` branches on the receipt status: `completed` / `failed` / `cancelled`
  reattach as before; `running` / `interrupted` call `store.mark_uncertain(occurrence,
  "executor-lost")`, return `{"status": "uncertain", "reconciled": true}` and never
  replay the effect. `prune_occurrences` only deletes the statuses it names, so an
  uncertain row survives as operator evidence.
- `maintenance_scheduler.classify_lost()` decides the day key's fate: a receipt for the
  same key → `reconciled`; a `retry_safe` job with the day's retry budget unspent →
  `retry-allowed`, exactly one retry under the **same** key; anything else →
  `held-uncertain`. `record_lost_outcome()` persists that verdict, `_is_due` refuses a
  held day key and admits one retry for an allowed one, and `_execute_job` spends the
  budget before the retry runs so a second loss is held instead of looped. `status()`
  and `state_snapshot()` expose the record, so the operator sees `executor-lost` and
  the day key instead of an unexplained skip.
- `maintenance_shadow.project()` now spells the day key with
  `installation.owner_key(...)` instead of its own f-string, which is what lets a shadow
  receipt and an uncertain record be joined.

**Cronova run id**

- The `occurrence` table gained `cronova_run TEXT` through the existing
  `PRAGMA table_info` + `ALTER TABLE` pattern, so an existing ledger upgrades in place.
- `POST /api/host/schedules/tick` reads `X-UCore-Run`, normalises it
  (`timing.normalise_correlation_id`: at most 128 characters of `[A-Za-z0-9._:-]`),
  passes it to `admit_timed_occurrences(cronova_run=…)` → `admit_due` → `complete`, and
  echoes it in the response. A malformed header is dropped with a warning and the wakeup
  still admits its work.
- `GET /api/host/schedules` already returns `SELECT *`, so both ids appear side by side
  without a new field.

The timing DAG is unchanged: its command is fixed and `validate_dag` forbids `${…}`
interpolation, so a DAG cannot carry its own run id. uCore records the header when a
wrapper or an operator trigger supplies one; that limitation stays a known limit rather
than a workaround inside the DAG.

## Changed expectation, stated

`backend/tests/test_background_recovery.py` asserted that a retry-safe job whose skill
*raised* was attempted three times and finally reported `failed`. That is the behaviour
this card replaces: a raise or a timeout after the skill started means the effect is
unknown, so the day key allows one retry and then holds the job. The two tests now assert
`held-uncertain`, `executor-lost` and that the failure still never blocked the later job.
A skill that *reports* `{"success": false}` is unaffected — it is a known failure and
still uses the reviewed three-attempt backoff.

## Evidence

| Check | Result |
| --- | --- |
| targeted `pytest` (timing, scheduler, intake, shadow, cutover, schedule admin, recovery, durability) | 120 passed |
| `pytest -q backend/tests` | **1596 passed** (1581 before the round + 15 new) |
| `ruff check` on the eight touched Python files | clean |
| `scripts/shadow_window_check.py` | unchanged: `4 of 7 night(s) observed`, `window accruing`, eligible `2026-12-07` |
| `scripts/check_home_path_policy.py` | OK |
| `bash scripts/validate_planning_governance.sh` | passed |
| `python3 scripts/validate_docs_nonregression.py` | passed |
| `cd frontend-vue && npm run type-check` | exit 0 (no frontend file was touched) |
| `cd frontend-vue && npm run test` | 289 passed, 75 files |

New tests: burst admits one run per occurrence (25, five wakeups at once); a 25-occurrence
backlog drains 10/10/5 then stops; two wakers on one file claim disjoint sets; a stale
claim is reconciled through the ledger (completed receipt → `deduplicated`, no receipt →
admitted once) and is receipted as `missed-window` when it is past the grace window; an
`interrupted` run makes the occurrence `uncertain`/`executor-lost` and is not pruned;
`cronova_run` is recorded beside `run_id` and junk correlation ids are rejected; an
old-schema database migrates in place; a lost `backup` is held while a lost `flow_dedupe`
retries once; the retry keeps one day key shared by the scheduler,
`installation.owner_key` and the shadow; a day with a receipt is reconciled; a hold
survives a restart; the tick passes and echoes the header, and ignores a malformed one.

## Risks accepted, and what an operator still owns

- An uncertain occurrence and a held job are **retained**, not pruned. That is deliberate
  — they are evidence awaiting a person — so the ledger needs a review step of its own
  before it is allowed to grow indefinitely.
- A held `backup` shows as `owner-lagging` in the shadow projection, which dirties the
  cutover gate. That is honest (a day without a confirmed backup is not a clean day) but
  it means this card can make the gate noisier, not cleaner. No verdict text was invented
  for it in this round.
- The retry bound for a retry-safe job is **one per day key**. The day key protects the
  effect; this bounds the attempts. A job that needs three attempts because of genuinely
  transient transport errors now needs its own reviewed change.
- A timeout is classified as uncertain. If only an explicit executor-lost report should
  count, the single classification in `_execute_job` is the whole change.


