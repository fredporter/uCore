# F10 / A07 — Mission IDs through jobs and the Queue: audit handover (2026-12-11)

Card: `202a4` F10/A07 (import key `b6b9cd0aec2a8a691ae3`). Scope: propagate
mission identity through research/model/sync/app job contracts and the unified
Queue — distinguish queued tasks from executing jobs; research discovery before
a result Binder is chosen; preserve source/job IDs; stop/retry/recovery and
clear Mission→result links; never infer attribution solely from a shared Binder.

This round was a **verification-and-gap-closure audit** over the unified Queue
(`dc595` A07/C07, `backend/app/services/unified_queue.py`) already shipped on
`main`, not a fresh implementation. Board placement, edges and operator
decisions are recorded in the 2026-12-11 (F10 round) amendment in
`docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md`: `202a4` is After
`dc595` + `1683f`, stays in "References, not work" as source evidence, and
nothing in Act 10–13 depends on it.

## Per-producer evidence

All Mission links are **explicit-only**: copied from the source record at
enqueue/install time, UUID-format-validated at the API boundary, never inferred
from a shared Binder, active mission, or any other ambient context. Queue
receipts with `mission_id=None` are excluded by `?mission_id=` filters
(`unified_queue.py`).

| Kind | Producer (store/API) | Mission link | Stop/retry/recovery | Mission→result link |
| --- | --- | --- | --- | --- |
| `workflow` | `workflow_runs.mission_id` (`workflow_manager.py`); `handle_run_workflow` accepts UUID-validated `mission_id` (body or query) | Explicit at run start; resume copies the previous run's mission | Cancel/resume via run controls; mission rides the row | Run receipt `mission_id` projected by Queue; result stays in run record |
| `research` | `research_queue.py` jobs table + `research_api.py` | Optional binder at enqueue (discovery before a result Binder is chosen); Binder resolved at save time from the explicit mission | Cancel/retry/restart-recovery preserve the row | `_save_document` writes `metadata["mission_id"]` + `result["mission_id"]` only when the job carried one. **This round:** the exact-duplicate path now mirrors that (below) |
| `model-download` | `model_download_jobs.py`; API-validated (`local_assistant_api.py`) | `mission_id` column + list filter | Preserved across transient retry, cancel and restart requeue | Queue receipt `mission_id`; result is Ollama's installed model |
| `roundtable` | `roundtable_jobs.py`; UUID-validated API, filter | Explicit `mission_id` + index | Retry/cancel/resume-at-missing-pass preservation | Job `mission_id`; sources snapshot `label/uid/source_revision/url/file/licence`. **This round:** + `research_job_id` lineage (below) |
| `app` | `installer.install(..., mission_id=)` (`app_catalogue/installer.py`, `catalogue_api.py`) | Recorded on the failed-attempt receipt (`last-attempt.json`) only; return dict echoes it on success | N/A (synchronous POST) | Queue projects failed attempts only. `active.json` is deliberately mission-free: successful installs are app state, not jobs |
| `sync` | Connections + maintenance receipts (`unified_queue.py`) | Hard-coded `mission_id=None` with rationale: no per-run job ID exists | Engine-owned lock/receipts | None — deliberate non-change (below) |

Queue UI (`WorkflowQueuePanel.vue`) separates "Mission task queue" (planned
tasks) from "Background jobs" (executing), shows `source_id` + mission badge,
`retry_safe`/`auto_retry`/attempts, and deliberately has no action buttons
(actions stay in per-source panels). `fetchQueue` passes `?mission_id=` when a
mission is active. Surfacing fixes this round: `QueueReceipt.kind` gained
`"roundtable"`, the jobs-note names roundtable, and the mission badge resolves
the mission **title** from `wf.missions`, falling back to the raw ID.

## Gaps closed in this round

1. **Research duplicate-completion lost the mission link** (`research_queue.py`):
   the exact-duplicate path wrote `{**prior, "title": …}` with no `mission_id`,
   unlike `_save_document`. The duplicate receipt now carries the job's
   `mission_id` when present (Queue `result_ref` carries it too); a shared-Binder
   duplicate with no job mission still records none. Test:
   `test_find_existing_capture_duplicate_carries_explicit_mission`
   (`backend/tests/test_research_binder.py`).
2. **Roundtable dropped research job lineage** (`roundtable_jobs.py` +
   `local_assistant.py`): `_resolve_research_sources` now snapshots
   `"research_job_id": job_id` per source, and `validate_roundtable_inputs`
   whitelists that key so it survives normalisation and `job_dict` (which strips
   only `text`). The research job's mission is **not** copied onto the
   roundtable — the roundtable's own explicit `mission_id` governs. Test:
   `test_research_source_lineage_survives_normalisation`
   (`backend/tests/test_roundtable_jobs.py`).
3. **No frontend producer tagged three job kinds**: `LocalAssistantPanel.vue`
   (model pull + Roundtable POSTs) and `SnackbarAppsPanel.vue` (catalogue
   install POST, previously bodyless) now accept an optional explicit
   `missionId` prop (falling back to route `?mission=` in the assistant panel)
   and include `mission_id` **only when set**. Mount surfaces
   (`SystemSurface`, `SnackbarSurface`) pass nothing today, so the default
   remains "no mission" — a surface that deep-links `?mission=` (e.g. Workflow
   Queue → Assistant) tags jobs without any guessed default. Panel tests assert
   presence-when-provided and omission-otherwise.
4. **BrowserUI `"research"` Binder fallback pre-empted mission resolution**
   (`BrowserUISurface.vue`): with a mission but no `binderId`, research starts
   now pass an empty binder (and ignore any payload binder) so the backend
   resolves the mission's result Binder at save time; `binderId` still wins,
   and with neither mission nor binder the literal `"research"` fallback is
   unchanged for dossier/note saves. Test:
   `passes an empty binder for mission-tagged research…`
   (`BrowserUISurface.test.ts`).

## Deliberate non-changes (recorded, not gaps)

- **Sync receipts remain mission-free.** Connections and maintenance receipts
  hard-code `mission_id=None` because no per-run sync job (ID/store column)
  exists. Existing `test_unified_queue.py` assertions stand. Scoping per-run
  sync jobs is materially larger work and stays deferred.
- **Successful app installs carry no Queue receipt.** `installer.install`
  records `mission_id` on the failed-attempt receipt only; `active.json` stays
  mission-free by design so historical installs stay mission-free. A real
  app-executor job kind belongs to `22c21` A02 / `40b08` A03; this audit would
  be redone for that kind when it exists.
- **Workflow-run tagging remains API-only.** No frontend launch caller exists
  (only list/cancel/resume in `stores/workflow.ts`), so there is nothing to
  wire. Recorded for the card that owns run launching; the explicit-prop
  pattern above is the template when it lands.
- **Mission validation stays UUID-format-only** (current everywhere; tests use
  arbitrary UUIDs). Existence/profile validation before tagging is deferred.

## Preflight / CI disposition

CI run `48321201945` (head `9a0d6cf9` "F10/A07: pass active mission into the
unified research Queue", an ancestor of current `main`) failed with four
unrelated findings: a `TS2339` in `UCodeSurface.vue`, knowledge-route tests,
settings vault-root resolution, and a tasker `metadata` NameError. None touch
this card's files. On current `main` the backend trio passes locally
(`test_routes.py`, `test_settings_manager.py`, `test_tasker_ops.py`) and
`vue-tsc` exits 0, so the run is dispositioned unrelated/superseded and is not
re-opened here. Subtask 0 baseline on `02d3ec2`: focused backend 156 passed;
focused frontend 15 passed; `npm run type-check` exit 0.

## Checks (this round)

- Focused backend: `test_unified_queue`, `test_research_binder`,
  `test_research_intake_contract`, `test_model_download_jobs`,
  `test_roundtable_jobs`, `test_app_catalogue`, `test_local_assistant`,
  `test_workflow_api` — green (102 passed at Subtask 2 checkpoint).
- Focused frontend: `WorkflowQueuePanel`, `LocalAssistantPanel`,
  `SnackbarAppsPanel`, `BrowserUISurface` — green (20 passed at Subtask 3).
- `python3 scripts/check_home_path_policy.py` exit 0; planning-governance
  script passes; `git diff --check` clean.
- Full suites at round end: frontend `npm run test` 383 passed (97 files) and
  `npm run type-check` exit 0; backend `pytest -q backend/tests` 2022 passed,
  1 skipped, **4 failed — all pre-existing on baseline `02d3ec2`** (verified by
  re-running the same four at `02d3ec2` in a throwaway worktree: maintenance
  shadow counts read live `UDOS_HOME` receipts, launcher discovery sees the
  live `homenook` install, software-library vs sibling GK drift, uCode
  terminal protocol drift). None touch this card's files; recorded here rather
  than fixed out of scope.
- Commits: `50f2278` (docs S1) · `6f24660` (backend S2) · `9b12e7d`
  (frontend S3) · this handover (S4).

## Deferred

- Mission-tagging of sync runs (needs a per-run job creation site + store column).
- App-executor job receipts and any mission link on **successful** installs
  (`22c21` A02 / `40b08` A03).
- Mission existence/profile validation beyond UUID format.
- Historical migration/merging of pre-existing mission data (separate mapping +
  recovery preview required).
- F11 layout parity, research→roundtable auto-chaining, cloud backends.
