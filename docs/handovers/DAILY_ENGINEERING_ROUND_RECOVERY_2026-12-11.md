# Daily Engineering round recovery — handover

Owner: uCore Engineering. Card `1506c7d69e5a48e9ab15f67f5e7c77c9`
("Daily Engineering round recovery"), board `ucore`. This records the bounded
first pass planned in the uEngineering Plan session for this round: safe
Engineering reconciliation integrated with uCore daily maintenance and the
shared workflow contract, with human review and commit-bound CI retained.

No second path was added (per
[`../RELIABILITY_SINGLE_PATH_POLICY.md`](../RELIABILITY_SINGLE_PATH_POLICY.md),
"one capability, one owner path"): no new Cronova DAG, launchd job, timing
schedule, or restored Approvals service. uEngineering (`:3486`) remains the
owner of board, approvals, rounds and Actions receipts; uCore keeps the daily
job, the skill shell, and surface links only.

## Environment

- Checkout: `/Users/fredbook/Code/uCore`, `main`, starting at `4e00245`.
- uEngineering present on this host at `~/Code/uEngineering/engineering.py`
  (via `settings.udos_root`); its `reconcile` subcommand prints
  `{recovered, skipped}` item objects and is requeue-only by design
  (`recovery.reconcile` releases only managed queue rounds whose worker and
  unchanged checkout are verified — never settles, approves or commits).
- `$UDOS_HOME/ui-hub/cards/udos-social.json` names an **https** target
  (`https://usocial.fredporter.workers.dev`), satisfying the validator (D5).
- The uCore backend was not listening on `:3485` during S0, so live-API
  reproduction was replaced with code-evident pins (below) plus fixture
  tests. Declared, not inferred.

## S0 diagnostic — symptom → owner → evidence

| # | Symptom (as reported) | Owner | Evidence in this snapshot |
| --- | --- | --- | --- |
| 1 | Daily recovery job's skip reads as empty success | uCore | `engineering_reconcile.py` returned `{"skipped": "uEngineering is not installed"}` — a bare string where consumers expect a list. Fixed in S1. |
| 2 | Workflow step `{skill: engineering_reconcile}` always fails | uCore | `workflow_api._execute_steps` called `run_skill_by_id` without `execution_authorized`; registry refused generically. Named refusal in S2. |
| 3 | “Tick box not working to approve” | uCore Routines surface (+ external possibilities below) | Routines approve relied on blocking `window.confirm` and rendered only for `needs_approval`/`failed`; `held-uncertain` had no button. In-panel tick in S3. If the tick was uEngineering's board or Developer review, that defect is external and deferred (D1 stays open for the operator). |
| 4 | “Preview shows dashboard. No Social card appears” | uCore frontend | API reports `invalid`/`conflicts`, but `DashboardSurface.vue` destructured only `{cards}` — silent absence. Named notice in S4. Bare `/social` still redirects to the local social-connect picker by design (D4); `/social/posts` reaches the card via the catch-all guard. |
| 5 | Commit-bound CI receipts | uCore (already shipped) | `.github/workflows/ci.yml`: per-SHA concurrency on push to `main`, three jobs (planning-governance, backend-tests, frontend-build). Branch protection remains an operator decision (D6; K07 recorded none). |

## What shipped (one commit per planned checkpoint)

| Subtask | Commit | Change |
| --- | --- | --- |
| S1 | `6c748b1` | `engineering_reconcile.py`: missing-install skip is shape-consistent (`recovered: []`, `skipped: [{reason, script}]`, `installed: false`, counts) while staying `success: True`; recovered/skipped items must be objects; success adds `installed: true` + counts. Tests: missing install, malformed JSON, wrong-shape, scalar-item (existing non-zero-exit test retained). |
| S2 | `2fca0a4` | `workflow_api._execute_steps`: a step naming `engineering_reconcile` fails fast with `reason: maintenance_scheduled_only` and never spawns the subprocess. Scheduler path unchanged; authorised-workflow execution remains rejected (D3). Test proves refusal text, no subprocess call, checkpointed failed run. |
| S3 | `c7fd916` | `SnackbarRoutinesPanel.vue`: explicit in-panel confirmation checkbox gates Approve/Retry (replaces `window.confirm`); `held-uncertain` renders the same actionable control with an explanation. Backend unchanged. New vitest suite (4 tests). |
| S4 | `6fdd60c` | `DashboardSurface.vue`: keeps the full `UiHubCardReport`; invalid cards render as `file: problems`, conflicts as `id (route) is held by …`, in a “Cards that need attention” section. Router and backend validator unchanged. New component tests (3 tests). |
| S5 | this commit | This handover + delivery-order amendment. No `ci.yml` change. |

Not touched, per plan: `src/surfaces/ucode/UCodeSurface.vue`, catalogue
entries, `cronova/daily.sh`, the removed Approvals surface, branch
protection, and anything outside this repository.

## Human-review and safety properties retained

- `engineering_reconcile` still declares `requires_confirmation=True`; the
  registry still refuses without `execution_authorized`. Only two paths pass
  it: the daily scheduler's reviewed standing grant (04:50, retry-safe,
  day-keyed) and an administrator's one-off Routines run (`x-ucore-confirm`
  + local-admin profile), now gated by a visible in-panel tick.
- Recovery remains requeue-only in uEngineering: verified abandoned managed
  rounds return to planning; nothing is settled, approved or committed.
  Skipped items are logged as warnings with their reason objects.
- A workflow can no longer attempt the subprocess: the refusal is named,
  checkpointed as a failed run, and logged as a failed step.

## Verification (this host, at the S5 commit)

| Check | Result |
| --- | --- |
| `pytest -q backend/tests/test_maintenance_scheduler.py` | 27 passed (incl. new S1 tests) |
| `pytest -q backend/tests/test_workflow_api.py backend/tests/test_workflow_persistence.py` | passed (part of the 51-test targeted run) |
| `pytest -q backend/tests/test_ui_hub_cards.py` | passed (part of the 40-test scheduler+ui-hub run) |
| `npm run type-check` (vue-tsc) | exit 0 |
| `npx vitest run` (full frontend suite) | 352 passed across 90 files |
| `npm run build` (vue-tsc + vite build) | exit 0; PWA precache 132 entries |
| `check_home_path_policy.py` / `check_app_catalogue.py` / `audit_duplicate_routes.py` / `git diff --check` | OK / consistent / 0 duplicates / clean |

Full backend suite at the S5 tree: **2001 passed, 1 skipped, 4 failed** — all
four failures are pre-existing on this host at `4e00245`, proven by re-running
them with this round's changes stashed (identical failures):

- `test_maintenance_shadow_api::test_ops_summary_reports_the_drone_role` —
  expects 1 ineligible maintenance job on a drone host; the live host reports
  10 (host-state expectation, not a code regression from this round).
- `test_snackbar_standalone_contract::test_launcher_discovery_hides_absent` —
  live host now has a `homenook` launcher the allow-list predates.
- `test_software_library::test_the_checked_in_library_matches_its_sources` —
  compares the host's live `~/Code/global-knowledge` dataset (the known
  host-data exemption; CI without that checkout skips/passes it).
- `test_ucode_runtime_adapter::test_terminal_websocket_protocol_contract` —
  recorded in the round log; untouched by this round's diff.

None of the four touches files changed by S1–S5. They are recorded here as
the honest baseline for this host; fixing the two host-expectation tests is
separate work (a drone-role count and a launcher allow-list), out of scope
for this card.

## Board edges recorded (delivery-order amendment)

- This card stays at Act position 4. **`After 791b3` (disposition only):**
  durable uFlow runs are hard-before any unattended scheduled claim; Gate A
  `recover_interrupted_runs`, Gate B timing reconcile and scheduler
  lost-day-key handling are evidenced-by-code+test on `main`, so this card may
  claim the workflow contract once `791b3` is dispositioned — it does not
  re-implement it.
- **`f919b` (Act 5) stays After this card** — it consumes this card's
  recovery/CI receipt evidence.
- **`a10c2` (Act 11, Safari/Engineering preview) is After this card** for the
  visual-preview hand-checks.
- `6579c` K07 must leave Review when `a05d6` K08 closes (already recorded);
  `main` having no branch protection/ruleset (K07) means commit-bound CI is
  per-SHA evidence, not a gate, until the operator enables it (D6).

## Operator decisions (carried from the plan, with this round's defaults)

| # | Decision | This round's position |
| --- | --- | --- |
| D1 | Which approve tick failed? | S3 fixes the uCore Routines tick unconditionally (code-evident fault). If the reported tick was uEngineering's board or Developer review, that defect is external — record it against the owning uEngineering card with the S0 table above. |
| D2 | Standing grant for requeue-only recovery? | **Kept.** Verified against uEngineering's `recovery.reconcile`: verified rounds return to planning; unverifiable ones skip with reasons. Nothing settles/approves/commits. |
| D3 | Workflow contract | **Maintenance-only refusal shipped (S2).** An authorised-workflow grant is a new design, explicitly rejected for this pass. |
| D4 | Bare `/social` precedence | **Local picker keeps precedence** (unchanged). Valid external cards own `/social/<deep-link>` via the catch-all guard. |
| D5 | Social target scheme | **https** (live card already https); validator unchanged. A future loopback-http instance will now be named on the dashboard instead of vanishing. |
| D6 | Branch protection on `main` | Not enabled (operator GitHub-settings decision; K07 open item). CI remains per-SHA evidence. |
| D7 | Board edges | Recorded in the delivery-order amendment; board rows are moved by the operator in uEngineering, not by code. |

## Deferred (explicitly out of this card)

uEngineering-repo fixes (board tick box, preview server/registry,
`engineering.py reconcile` internals incl. any dry-run flag) · restoring the
removed Approvals surface in uCore · Cronova DAG and `cronova/daily.sh` repair
(`94e2c` cutover) · GitHub branch-protection enablement · live Social card
installation/https target in `$UDOS_HOME` · Safari Add-to-Dock hand check
(`a10c2`) · Mission-ID audit for maintenance runs (`202a4`).

## Commit-bound CI

This round was **not pushed** during the session (per the round brief: commit
locally, stop before push). The pushed SHA and its three CI job conclusions
therefore cannot be linked from here; when the operator pushes `main`, the
per-SHA run on `.github/workflows/ci.yml` (planning-governance,
backend-tests, frontend-build) is the receipt for `6c748b1`, `2fca0a4`,
`c7fd916`, `6fdd60c` and this S5 commit. Local parity evidence is above.

## Rework addendum (2026-12-11, second pass — reviewer faults re-opened)

Human review of the first pass returned two faults: *"tick box not working
to approve; visual preview just shows ui-hub dashboard, no Social card
appears."* The first pass fixed Routines and named invalid/conflicting
cards, but left two residual in-repo paths. This addendum records the live
diagnosis (S0) and the bounded rework (S2/S3). D1 default applied: fix every
in-repo path regardless of which surface the reviewer used; any external
defect stays with its owning uEngineering card.

### S0 — live diagnostic (this host, 2026-12-11)

Backend (`:8484`) and Vite (`:5175`) were both listening — the first pass's
"backend not listening" note (it cited `:3485`; CONTEXT.md says `:8484`) no
longer holds. Live answers:

- `GET /api/ui-hub/cards` (direct and via the `:5175` proxy) returns the
  installed `udos-social` card, `invalid: []`, `conflicts: []`.
- `GET /api/system/maintenance`: `engineering_reconcile` 04:50,
  `authorized: true`, last result `completed` (2026-12-11T08:53).
- `GET /api/executables`: `engineering_reconcile` is `kind: skill`,
  `requires_confirmation: true` — so it reaches the Skills/Snacks run paths,
  which still gated on `window.confirm` (Skills `:234`, Snacks `:217`).
- Refusals live: executable run without the header → 409 *"Confirm this
  action before running"*; maintenance run without it → 409 *"Confirm this
  one-time run first."* Backend contract healthy; the fault was the
  frontend's blocking dialog in iframe/preview contexts.
- Preview plumbing: `capture-surfaces.mjs` captured `/engineering` (no such
  route; lands on RecoverySurface). When the backend is down the old code
  returned a silent empty report — indistinguishable from "no cards
  installed" (see S3).
- Environment note: `SnackbarSkillsPanel` is currently mounted only by its
  tests (`/snackbar?tab=skills` redirects to Workflow, whose skills tab
  renders read-only `SkillsSettingsPanel`). The panel fix is therefore also
  the re-mount-ready state; re-routing it is a separate board decision
  (Approvals-surface restoration stays deferred). The live routed run
  surface is Snacks (`/snackbar?tab=snacks`), probed in S4; Routines (the
  engineering job's own surface) renders live with scheduler running.

| # | Symptom | Owner | Evidence now |
| --- | --- | --- | --- |
| 3′ | Tick not working (Skills/Snacks run paths) | uCore | `window.confirm` still gated every `requires_confirmation` executable run in both panels. Fixed in S2 (`4afcfc9`). |
| 4′ | Preview shows dashboard, Social card absent | uCore | Silent `EMPTY` report on fetch failure made backend-down indistinguishable from no-install. Fixed in S3 (`e24294c`); dead `/engineering` capture repointed to `/snackbar?tab=automation`. |

### S1 — backend verify-only (no code change)

`test_maintenance_scheduler`, `test_workflow_api`, `test_ui_hub_cards`,
`test_executable_actions` — 51 passed, incl. engineering-recovery and
workflow-refusal pins; shape-consistent skip, maintenance-only refusal and
registry gate confirmed in code and live (409 probes above). No checkpoint
commit for S1.

### S2 — tick completion (`4afcfc9`)

`SnackbarSkillsPanel.vue` / `SnackbarSnacksPanel.vue`: visible "Confirm run"
checkbox per `requires_confirmation` row gates Run / Trigger Now (Routines
pattern); `x-ucore-confirm` sent only when ticked; cleared after every run;
403/409 surfaced verbatim. `window.confirm` removed from both run paths
(delete/download/deploy confirms elsewhere explicitly untouched). Tests:
Skills 1→4, Snacks new suite (3): disabled-until-tick, one POST with header,
clear-after-run, refusal verbatim, no `window.confirm` call.

### S3 — preview closure (`e24294c`)

`UiHubCardReport.unavailable`: `true` on HTTP failure/timeout/unreachable,
`false` when the backend answers (successful reports are not cached on
failure, so recovery is immediate). Dashboard renders *"Installed cards
unavailable: the uCore backend did not answer the card report
(GET /api/ui-hub/cards)…"* in the existing attention section; invalid and
conflict notices unchanged. `capture-surfaces.mjs`: `engineering` capture
now `/snackbar?tab=automation`. Tests: Dashboard 3→5 (unavailable notice,
clean empty lane), `uiHubCards.test.ts` +3 fetch-lane tests.

### S4 — live preview verification (this tree)

- Served modules from the running Vite (`:5175`) contain `exe-confirm`
  checkboxes (no `window.confirm(` call) in both panels, `unavailable`
  handling in `uiHubCards.ts`, and the named notice in Dashboard.
- Chromium probes: Dashboard render includes the Social card, no notice;
  Snacks row with an injected confirmation-required executable shows
  tick-present, disabled-before-tick, enabled-after-tick (no run clicked,
  zero executable POSTs). Routines tab renders scheduler-running with all
  jobs completed, including `engineering_reconcile` 04:50.
- Captures: `capture-surfaces.mjs --only dashboard,engineering,workflow`
  (WebKit) and `--engine chromium --only dashboard,engineering` — 10 files,
  0 failures, under `frontend-vue/test-results/visual/2026-12-11/`
  (gitignored). The `engineering` capture now shows Routines, not
  RecoverySurface.
- No e2e spec added: real-browser probes covered gating/rendering, so jsdom
  was not the only evidence. No live reconciliation was triggered.

### Board edges / operator decisions (rework)

Unchanged from the first pass and the delivery-order amendment: Act-4
physical slot kept; After `791b3` disposition-only; `f919b` (Act 5) After
this card; `a10c2` After this card (hard-disposition), explicitly not After
`202a4`; no edge to `9a836`/Backlog rows. Act-number drift noted: this
handover and the 1506c7d amendment say `a10c2` is Act 11; the a10c2 round's
own amendment says Act-10 slot / Wave-5 lane — operator to confirm before
creating board edges. Defaults kept: D2 standing grant, D3 maintenance-only
refusal, D4 bare `/social` local picker, D5 https-only targets, D6 branch
protection deferred (per-SHA CI is evidence, not a gate); D8 satisfied by
S3+S4 at current SHA.

### Deferred (unchanged, plus rework notes)

`DeveloperReviewPanel` resurrection/re-route (own card; Dev Mode retired) ·
re-mounting `SnackbarSkillsPanel` as a routed surface (board decision) ·
uEngineering-repo fixes (board tick, preview server, `engineering.py
reconcile` internals) · Cronova repair (`94e2c`) · Approvals-surface
restoration · authorised-workflow grant (D3 rejected) · branch protection
(D6) · live Social installation (host state; already valid here) · bare
`/social` precedence (D4) · Mission-ID audit (`202a4`).

Rework commits: `4afcfc9` (S2), `e24294c` (S3), this docs commit (S5).
Same no-push posture as the first pass: per-SHA CI on push is the receipt.
