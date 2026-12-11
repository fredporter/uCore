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
