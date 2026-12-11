# K01/C13 — opt-in interest digest preferences (bounded first pass)

Card: `fdf6b` K01 / C13 · "Persist opt-in interests and project preferences"
Date: 2026-12-11 · Branch: `main` (pinned base `40eaca79`, no branch/worktree)

## What shipped

User interests/projects are now explicit local profile preferences with
opt-in sources, cadence, relevance, time/storage/network budgets and
"pause all". A single personal interest digest — no background crawling,
no scheduler.

| Subtask | Commit | Content |
| --- | --- | --- |
| S1 | `589a562` | `backend/app/services/interest_profile.py`: `ucore-interest-digest/1` prefs in IdentityStoryStore variables (same store/capability pattern as `assistant_profile`), pure validator (unknown keys refused by name at every level, ceiling budgets: ≤25 sources, ≤10 items/run, ≤300 s, ≤10 MiB storage, ≤5 MiB network; `public` layer refused; a disabled digest cannot carry enabled sources), pure `plan_digest` (pause/opt-in gate, deterministic relevance, item/network/storage caps with named skips). |
| S2 | `8532b0e` | `backend/app/api/interest_api.py` + routes registration: `GET/PUT /api/profile/interests`, `POST /api/profile/interests/pause`, `POST …/run`, `GET /api/binder/{id}/interests`. Profile-gated via the shared connections `profile()` helper. Run re-plans server-side from stored prefs; paused/disabled/empty → 409; missing Binder → 400 *before* any enqueue; enqueues planned URLs into the existing `ResearchQueue` (K02 owns dedupe/citations/vault layers) and records `last_run_at`/`last_run_job_ids`. |
| S3 | `c19e016` | `InterestsSettingsPanel.vue` + new visible **Interests** tab in `SystemSurface`: digest on/off, pause-all, cadence, relevance threshold, #tag keywords, result Binder, vault layer, per-run budgets, opt-in source list with relevance labels, live plan summary, Save + "Run digest now". USX tokens / `.usx-btn` throughout. |

## Evidence

- Backend: `tests/test_interest_profile.py` 11 passed; `tests/test_interest_api.py`
  6 passed (round-trip, guarded run into a tmp ResearchQueue, pause/disabled/
  missing-Binder refusals with zero enqueues, boolean pause, Binder projection,
  unauthenticated 401). Neighbours (`test_curation_api`, `test_research_binder`)
  green in the same run.
- Frontend: `InterestsSettingsPanel.test.ts` 3 passed (load+plan, run POST,
  pause-all); `vue-tsc --noEmit` exit 0.
- Final gates recorded in the round log (full frontend suite included there).

## Honest ceilings / deferred

- **Cadence is stored intent only.** A daily/weekly digest does not run
  unattended; a run is a user press. Scheduling requires the durable-runs
  authority (`791b3`) and is a separate pass.
- **Relevance is a deterministic planning label**, not verification and
  not a model judgement; summaries still come from K02's ResearchQueue
  path and stay labelled unverified there.
- **Profile prefs, not Binder-file prefs.** `binder.json` is shared
  project data; personal opt-in/budgets live per profile, and the Binder
  field is an explicit routing choice validated server-side at run time.
- No conditional fetching (K02 deferred note), no feed/RSS sources, no
  cloud/OpenRouter in the digest path — offline/deterministic only.
- This pass does not close K01; edges to K03 (`ec4f6`) interest-edition
  selection remain board truth per the delivery order.
