# 791b3 — Durable uFlow runs (Round 1, Gate A) — 2026-12-11

Verification-and-gap-closure over the shipped Gate A steps (server-owned
execution context, skill-entry authority, durable admission/checkpoints/
cancel/budget/resume, Gate B timing/transition admission, SnackMachine
capture). This round closed the residual gaps G1–G7 on the manual HTTP run
path; no new tables, services, workers, or scheduler changes.

Commits: `e63e4bfc` C1 store · `1aae5970` C2–C5/C6 admission · `c554033c`
Q6 seed · C7 this handover + plan/delivery-order amendments.

## Requirement → evidence

| Card requirement | Evidence |
|---|---|
| Server-derived profile/grants | `_active_owner()` aligned onto `execution_authority.active_profile` (no default-authenticated quirk); caller `owner` ignored (incl. pre-existing `test_create_api_ignores_caller_owner`) |
| Persist claims/checkpoints/receipts + idempotency key | `WorkflowManager.start_run` reports created-vs-existing; partial unique index `(owner, workflow_id, idempotency_key)`; `source`/`correlation_id`/`resumed_from`/`admission` snapshot columns; legacy-schema migration test — `test_workflow_gate_a.py` (S1) |
| Replay produces one effect | Counting-fake test: same key twice → one execution, same `run_id`, second `200 + deduplicated: true`; deterministic reused `run_id` never re-executes; cross-profile replay → 404, nothing executed/leaked (S2) |
| One active run (single-flight) | Per-(owner, workflow) guard: concurrent second run → 409 naming the running `run_id`; clears after completion (S2) |
| Survives tab closure + restart | Handler returns `202` admitted row while a fake blocks; run completes with no client; simulated restart → `interrupted` via `recover_interrupted_runs`, resume runs remaining steps only with `resumed_from` recorded (S4) |
| Cancellation enforced | Durable cancel flag visible to a fresh manager instance (restart-safe); in-memory `run_control` retained for connection syncs (S5) |
| Revoked access enforced | Profile switch mid-run stops before the next step: `cancelled` + `cancel_reason: access_revoked` + `workflow-run-revoked` log; trusted runs exempt from active-profile check (S5) |
| Cross-profile denial | Cancel/resume/logs/replay under another profile → 404 (S5) |
| One audited recipe | `ollama_health{deep:false,persist:false}` only on the manual path; `persist:true` and any other skill refused **before any step** with a persisted `recipe_not_allowlisted` receipt; trusted timing/transition suites stay green (S3) |
| Trusted-source receipts | Timing rows `source="timing"` + correlation; transition rows `source="transition"` + transition ID; existing suites green (S6) |
| Seed under active profile (Q6) | `_seed_workflows` uses `execution_authority.active_profile()` and the audited recipe |
| Frontend key handling (S7) | **Skipped with reason:** S0 found no frontend `POST …/run` caller (`frontend-vue/src/stores/workflow.ts` only fetches runs + cancel/resume) — nothing to thread a key through |

## Verified submission contract (for Shortcuts / automation adapters)

- `POST /api/workflows/{id}/run` — `Idempotency-Key` header (wins) or body
  `idempotency_key`; pattern `^[A-Za-z0-9._:-]{1,128}$`; scope
  `(owner, workflow, key)`, owner derived server-side. Bad key shape → 400.
- Fresh admission → `202` run row (`run_id`, `workflow_id`, `owner`,
  `source`, `idempotency_key`, `correlation_id`, `resumed_from`,
  `mission_id`, `status`, `started_at`/`finished_at`, `steps[]`,
  `admission` snapshot). Execution proceeds as a server-side task.
- Replay with the same key → `200`, same row, `deduplicated: true`,
  executes nothing (also while still running).
- Concurrent second run for the same (owner, workflow) → `409`
  `{status: "running", run_id}`.
- Non-allowlisted recipe → `200` persisted failed receipt,
  `steps[0].result.reason == "recipe_not_allowlisted"`, zero executions.
- Poll `GET /api/workflows/runs`; `POST …/runs/{run_id}/cancel|resume`.
  Statuses: `running/completed/failed/cancelled/timed_out/interrupted`;
  revocation appears as `cancelled` + `cancel_reason: access_revoked`.
- Unknown/other-profile workflow or run → `404` (no existence leak).

## Operator decisions applied (plan §9 defaults)

Q1 `ollama_health{deep:false,persist:false}` audited recipe · Q2 manual-only
allowlist with named refusal receipt · Q3 per-(owner, workflow) single-flight
· Q4 `202` + polling · Q5 `200 + deduplicated:true` (running replay returns
the row) · Q6 seed fixed now · Q7 profile-switch/logout revokes manual runs,
`cancelled` + reason (no new status) · Q8 header+body key, header wins ·
Q9 verification-and-gap-closure, Review on handover evidence · Q10 live
lowest-device pass recorded as residual (test-level evidence this round).

## Checks

Focused backend suites (gate_a, api, run_control, durability, persistence,
skill authority, timing, transition, capture, user_workflow, shared intake,
starters/status/task-org, workflow seeding): all green. Full backend suite
compared against the recorded host baseline (4 pre-existing failures,
`1506c7d` handover) — see round log. `scripts/check_home_path_policy.py`
clean. Frontend: no caller change (S7 skipped), `vue-tsc` gate re-run.

## Residual / deferred

Live lowest-supported-device/Ollama-stopped pass; recipe authoring UI and
Inbox skills (`ac963`); multi-worker `run_control`; interrupting an in-flight
skill (cooperative only); grant/capability store (`a46e5` K09);
`user_workflow.py` reset semantics; Mission/Binder story-form UI.
