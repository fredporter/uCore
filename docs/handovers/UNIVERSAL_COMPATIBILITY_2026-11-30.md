# Universal compatibility and Mac file monitoring — 30 November 2026

Owner: uCore Engineering. Card `b229c` (board `ucore`, live revision 207). The
round is fixture-only: no live iCloud or Google data, no host installs, no boot
media, no publishing and no deployment. Acceptance brief:
[UNIVERSAL_COMPATIBILITY_AND_MAC_FILE_MONITOR.md](../plans/UNIVERSAL_COMPATIBILITY_AND_MAC_FILE_MONITOR.md).

## Objective

Qualify the local macOS/Linux layer with isolated Documents-to-Binders intake,
Vault restore, the Mac file monitor and Depot/Sonic fixtures, and return a
pass/fail/blocked matrix by platform and workflow. Gaps route to AV-03 (`55528`)
and AV-04 (`a7e78`); Photos/iPhoto, uCodePlus derivatives and Zen Browser Web3
routing stay contract-only.

## Card state at Phase 0

| Field | Value |
| --- | --- |
| Column | `backlog` → `in_progress` (board revision 206 → 207) |
| Auto Review | enabled, **`pr` mode** (was `commit`) |
| Start in Plan mode | true |
| Agent / model | `cline` / `cline-pass/deepseek-v4.1-flash-1017` |
| Base ref | `main` |

The move used the board runtime's own `workspace.saveState` with
`expectedRevision`, the same path the Approvals surface uses. No branch,
worktree or session was touched.

## Baseline captured

The monitor existed only as working-tree changes in two shared checkouts, while
the card's base ref is `main`. Each repository now has one reviewed baseline
commit on `sprint/b229c-universal-compat`, fast-forwarded into local `main` and
left unpushed so the round cannot publish anything by accident.

| Repository | Base SHA | Baseline SHA | Content |
| --- | --- | --- | --- |
| uCore | `edb5ead` | `8bc55d0` | Launch brief, `MacFileMonitor.vue`, Snackbar dashboard wiring |
| uCoreMac | `c0925d7` | `2da4603` | `file_monitor.py`, `file_monitor_routes.py`, route registration, README |
| uCoreLinux | `852e2d7` | `852e2d7` | clean, unchanged |
| uCoreGoo | `c130902` | `c130902` | clean, unchanged |
| SonicScrewdriver | `3a2aed5` | `3a2aed5` | clean, unchanged |
| uCode | `61231de` | `61231de` | clean, unchanged |
| global-knowledge | `5ce15f6` | `5ce15f6` | clean, unchanged |

Host: macOS 27.2.1 arm64, Python 3.14.5 with the uCore `.venv` (pytest 9.1.1),
Node 22.23.1, pnpm 10.33.0.

AV lineage at the same moment: AV-02 (`69a7d`) reconciled to Done with worktree
`sprint/av-02-reference-pins` @ `1085d17`; AV-03 (`55528`) ready in `pr` mode;
AV-04 (`a7e78`) blocked on AV-03.

## Commit review of the baseline

Wiring is sound: the route is registered inside `register_mac_routes` behind the
loopback and same-Origin middleware, the panel appears only on the Snackbar
dashboard, Linux gets a 404 so the panel stays hidden, and the state file is
written atomically per profile hash. These findings are the fix list for the
round, in order.

| # | Priority | Finding |
| --- | --- | --- |
| 1 | P1 | No test covers `file_monitor.py`, the monitor route or the panel; the whole round is an evidence claim, so fixtures and unit tests come first. |
| 2 | P2 | An `unavailable` scan keeps the previous file baseline, so the next successful scan reports `disappeared` for files removed during the outage. That contradicts the docstring and the brief's "an incomplete scan cannot infer removals". |
| 3 | P2 | Hidden entries are skipped, so an iCloud eviction placeholder (`.<name>.icloud`) makes the real file look removed. Provider availability must stay distinct from local removal. |
| 4 | P2 | State is not bounded in bytes: up to eight roots × 10 000 entries are re-serialised and fsynced every minute, while the brief claims atomic bounded state. |
| 5 | P2 | Bundles (`*.app`, `*.photoslibrary`, `*.pkg`) are recursed as folders; the brief expects package directories to be previewed as such. |
| 6 | P3 | Shutdown awaits an in-flight scan with no timeout, and never cancels the worker thread. |
| 7 | P3 | Hardlinks and the `st_birthtime` fallback are untested; move detection degrades silently to appear/disappear. |
| 8 | P3 | The panel shows raw state strings and offers no guidance when the monitor is not configured. |

One suspected defect did not survive checking: `v-for` over the optional
`Status.folders` field type-checks cleanly, so no template change is required.
Keep a regression test for it instead of a fix.

## Phase 0 verification

| Check | Result |
| --- | --- |
| `python3 scripts/check_home_path_policy.py` | OK |
| `pnpm run type-check` in `frontend-vue` | exit 0 at `8bc55d0` |
| `python3 scripts/dev_kanban.py --verify` | in sync, 12 boards, 184 cards |
| `git status --short` in uCore and uCoreMac | clean after the baseline commits |
| Board readiness | `in_progress: b229c`; ready `55528`; blocked `a7e78` |

## Phase 1 · inventory and owners

Round runtime tree: `/tmp/b229c` with `udos-home/`, `data/`, `logs/`, `Vault/`,
`Depot/` and `roots/`, empty at the start (0 B). Every later phase runs with
`UDOS_HOME`, `UCORE_DATA_DIR`, `UDOS_VAULT_ROOT` and `SONIC_DEPOT_ROOT` pointed
inside that tree, so no live state is read or written.

| Repository | HEAD | Branch | Working tree |
| --- | --- | --- | --- |
| uCore | `5333ab08c2` | `main` | clean |
| uCoreMac | `2da4603bcb` | `main` | clean |
| uCoreLinux | `852e2d7a8b` | `main` | clean |
| uCoreGoo | `c130902c54` | `main` | clean |
| SonicScrewdriver | `3a2aed5ae7` | `main` | clean |
| uCode | `61231de70d` | `main` | clean |
| global-knowledge | `5ce15f6c0c` | `main` | clean |

### Entry points, owners and owning tests

| Entry point | Owner at this revision | Owning test | Result |
| --- | --- | --- | --- |
| `GET /api/mac/files/monitor` | uCoreMac `udos_mac/src/file_monitor_routes.py:67`, called from `routes.py:330` | none | **unverified** — the live process returns 404 (see flag 1) |
| Extension discovery and route registration | uCore `backend/app/extensions/registry.py` (`discover`, `register_routes`) | none direct | passing at runtime: log records `Routes registered for extension ucore-mac (path-discovered)` |
| Snackbar monitor panel | uCore `frontend-vue/src/surfaces/snackbar/panels/MacFileMonitor.vue` | none | gap |
| Thunderbird `.eml` intake | uCore `backend/app/api/apps_api.py:73`, route at `:111` | **none** | gap |
| iCloud handoff root | uCoreMac `udos_mac/src/office.py:13` | none | gap |
| Google Drive handoff root | uCoreLinux `udos_linux/src/office.py:12` | none (`test_linux_bridge.py` covers 3 service tests only) | gap |
| Documents-to-Binders | uCore `backend/app/api/binder_api.py`, `backend/app/flow/binder_engine.py` | `test_binder_api.py`, `test_binder_engine.py` | covered — 57 passed with the Vault suites (see below) |
| Vault history, SPOOL and restore | uCore `backend/app/services/spool_*`, `history_api.py` | `test_vault_history.py`, `test_spool_reader.py` | covered — same 57-test run |
| Depot and Sonic catalogue | uCode `ucode_runtime/depot_status.py`; SonicScrewdriver `cli/` | `uCode/tests/test_depot_status.py` (7), `cli/tests/test_depot_serve.py` (12), `test_catalog.py` (5) | covered, not yet run this round |
| Teletext P600–P609 | only a label at `frontend-vue/src/surfaces/sonic/SonicScrewdriverSurface.vue:11` | none | **blocked** — see flag 4 |

Coverage actually executed in this phase, from uCore `main` `5333ab08c2`:

```
.venv/bin/python -m pytest -q backend/tests/test_binder_engine.py \
  backend/tests/test_binder_api.py backend/tests/test_vault_history.py \
  backend/tests/test_spool_reader.py
57 passed in 0.40s
```

### Flags

1. **The live route is stale, not missing.** The launchd server
   (`com.udos.ucore-server`, port 8484) started at 16:00:28; the addon sources
   were written at 16:19:00. The running process therefore has the addon but not
   the monitor route: `/api/mac/capabilities` and `/api/mac/sync/status` return
   200, while `/api/mac/files/monitor` returns 404. Phase 2 must start its own
   server with the disposable environment instead of relying on the live
   service, and the 404 must not be recorded as a code defect.
2. **Addon resolution depends on case-insensitive `~/Code`.** `udos_mac` is not
   installed in either venv, and the manifest copy under
   `$UDOS_HOME/extensions/ucore-mac` contains no package. Import succeeds only
   because the registry falls back to `~/Code/ucore-mac`, which APFS resolves to
   `~/Code/uCoreMac`. On a case-sensitive volume the registrar would fail.
3. **Two venvs, one of them not the addon.** `uCore/.venv` runs pytest and
   `uCore/backend/.venv` runs the server; neither can import `udos_mac` on its
   own. Evidence must state which interpreter produced it.
4. **Teletext P600–P609 is a reservation, not an implementation.** Only a `P600`
   label and doc claims exist; there is no P601–609 reader, catalogue adapter or
   test at these revisions. This must be recorded as blocked, never as pass.
5. **Test command corrected.** From `uCoreMac`, `python -m unittest discover -s
   tests -v` runs 5 tests and passes. Adding `-t .` fails because `tests/` is not
   a package, so the Phase 2 card command must stay as written without `-t`.

6. **`pnpm lint` is already red before this round.** It reports 50 ruff errors
   in files last touched in July 2026, for example `E741` in
   `backend/app/api/spool.py` and `W293` in `backend/app/menu/api_helpers.py`.
   The files added by this round pass `ruff check`, so Phase 2 must record the
   baseline and must not report these 50 as a regression.

## Auto-advancement on completion

A phase moves itself from review to done only when every one of these holds:

1. its card is in review on a chain configured in `config/kanban-advance.json`
   (chain `b229c` covers uCore). A chain that names `cards` narrows itself; with
   `"cards": "*"`, `null` or no list at all it accepts every review card that has
   a marker, so a new card needs no configuration edit;
2. `$UDOS_HOME/runtime/rounds/<chain>/<card>.json` exists with schema
   `ucore.phase.result/1`, the same card id and `status: complete`;
3. it records a commit that exists in the chain's repository and is an ancestor
   of `HEAD`;
4. it records a non-empty `evidence` list;
5. none of its repository evidence paths carries an uncommitted tracked change.
   Untracked files are ignored and a modification elsewhere in the checkout no
   longer blocks the card. Evidence that names another repository
   (`uCoreMac:b74af8c …`), an absolute path or a URL is not scoped; a marker with
   no repository path falls back to the whole tracked tree;
6. no live board session is attached to the card;
7. the card is still in review when the write lands, checked with the board's
   `expectedRevision`, so a concurrent move conflicts instead of being lost.

A result marker looks like this:

```json
{
  "schema": "ucore.phase.result/1",
  "chain": "b229c",
  "card": "25e5e",
  "status": "complete",
  "sha": "5fd6284",
  "evidence": ["docs/handovers/UNIVERSAL_COMPATIBILITY_2026-11-30.md"]
}
```

On success the service writes `ucore.round.receipt/1` under
`$UDOS_HOME/runtime/approvals/<card>/rounds/` with `intent: advance` and
`actor: kanban-advance`, and appends a line to
`$UDOS_HOME/logs/kanban-supervisor.log`. It moves at most five cards per run and
reports the rest as deferred. It never approves a commit, never pushes, never
deletes a branch or worktree, and never touches a card that belongs to no
configured chain. A blocked or incomplete phase, an uncommitted evidence path, a
missing commit or a live session simply leaves the card in review with the reason
recorded.

Surface and lifecycle:

| Entry point | Effect |
| --- | --- |
| `python3 scripts/kanban_advance.py --check` | Report every decision; changes nothing |
| `python3 scripts/kanban_advance.py --apply` | Advance the cards that pass; write receipts |
| `python3 scripts/kanban_supervisor.py --advance` | Same as `--apply`, logged |
| `python3 scripts/kanban_supervisor.py --tick` | Heal, refresh `kanban.json`, then advance |
| Engineering → `kanban-advance` | Runs `--check` |
| `python3 scripts/kanban_round_settings.py --check` | Report active cards missing round settings; changes nothing |
| `python3 scripts/kanban_round_settings.py --apply` | Backfill those settings once, with a receipt per card |
| Engineering → `kanban-round-settings` | Runs `--check` |
| `python3 scripts/kanban_cli_round.py --next` | List backlog cards a Plan round may start on |
| `com.udos.kanban-supervisor` (launchd, 60 s) | Now calls `--tick` |

Removal: drop `--tick` from the launchd program arguments and reload, or delete
`config/kanban-advance.json`; the service refuses to run without a configured
chain. Delete `scripts/kanban_round_settings.py` and its service to end the
settings backfill; card settings already written stay as ordinary card data.

### Eligibility change · 30 November 2026

The gate no longer treats a dirty checkout as a blocker: untracked files are
ignored and the cleanliness check is scoped to the marker's repository evidence
paths, so unrelated work in progress no longer stalls a proven phase. Chain
`b229c` sets `"cards": "*"`, so any review card with a marker advances without a
configuration edit. The same change added `scripts/kanban_round_settings.py`,
which backfilled plan mode, auto review (`pr`), agent `cline` and the
`cline-pass` provider on 65 active cards at board revision 255, writing one
`ucore.round.receipt/1` receipt per card with `intent: configure`. Readiness
moved from 5 ready to 66 ready with 0 cards missing round settings.
Deleting a single marker holds that phase without affecting the others.

Each phase card carries the marker instruction in its own prompt: on completion it
writes `status: complete` with its commit and evidence, and on a block it writes
`status: blocked` and stays in review. That keeps the chain honest — a phase that
did not finish cannot advance, and a phase that did is not waiting on a human
copy-and-paste.

### First advance

Phase 1 (`25e5e`) was the first card through the gate. The marker recorded
`5fd6284` and the Phase 1 inventory as its evidence; the service moved the card
from review to done and wrote
`$UDOS_HOME/runtime/approvals/25e5e/rounds/20261130T090426-daa815dc.json` with
`intent: advance`, `actor: kanban-advance` and board revision 225. Readiness
then reported Phases 2 (`f2565`), 3 (`3778f`) and 4 (`b1ecd`) ready, with Phase 5
(`63899`) and the merge card (`f919b`) still blocked behind them.

The launchd plist was changed from `--ensure` to `--tick` after the mechanism
passed its tests. The previous plist is kept at
`$UDOS_HOME/runtime/backups/com.udos.kanban-supervisor.plist.20261130T170434.bak`,
so restoring the old behaviour is a file copy plus a `launchctl` reload.

## Phase 2 · Mac monitor fixtures and fixes

Branch `sprint/b229c-monitor-fixtures` in both repositories. The monitor now
re-baselines after an outage instead of inventing removals, distinguishes iCloud
eviction from deletion, treats bundles as single packages, and keeps its state
inside a byte budget.

| Review finding | Change | Proof |
| --- | --- | --- |
| A stale baseline could report removals after an outage | A failed scan keeps the old snapshot but marks `baseline: stale`; the next successful scan records no differences | `test_recovery_after_an_unavailable_scan_does_not_infer_removals` |
| iCloud eviction looked like deletion | `.<name>.icloud` placeholders are collected per folder; `evicted` and `restored` events replace `disappeared` | `test_an_evicted_file_is_not_reported_as_disappeared`, `test_evicted_count_is_reported` |
| State was unbounded in bytes | `bounded()` drops per-file detail from the largest folder until the payload fits the 8 MiB budget, marking it `oversized` | `test_oversized_state_stays_bounded`, `test_bounded_state_drops_detail_from_the_largest_folder` |
| Bundles were recursed as folders | `.app`, `.key`, `.pages`, `.numbers`, `.pkg`, `.photoslibrary`, `.rtfd`, `.scriv`, `.sparsebundle`, `.framework` and `.xcodeproj` are recorded as one `package` entry and not descended | `test_records_a_bundle_as_a_package_without_descending` |
| Shutdown could wait on an in-flight scan | Cleanup waits at most 5 s, then cancels the task and logs | reviewed only; the lifecycle has no automated test |
| Raw states and no guidance | Panel maps states to readable labels, shows the eviction count and explains how to switch monitoring on | five panel tests |

### Fixture measurement

`/tmp/b229c/roots/measure`: 220 files across two levels, 4 KiB payloads.

| Measure | Value |
| --- | --- |
| Scan time | 0.006 s |
| State bytes, first and second scan | 36,369 / 36,369 |
| Tracked allocated bytes | 983,040 |
| `du -sk` for the same tree | 983,040 (exact match) |
| Events on an unchanged rescan | 0 |

### Verification

| Check | Result |
| --- | --- |
| `python -m unittest discover -s tests` in uCoreMac | 33 passed (5 bridge, 28 monitor) |
| `pytest backend/tests` | 1181 passed |
| `vitest run` | 211 passed across 61 files |
| `pnpm build` (vue-tsc + vite) | passes; precache 133 entries |
| Route tests on a loopback `aiohttp` server | 200 for the owner, 404 for another profile, 403 for a foreign Origin, `configured: false` with no environment |
| `check_home_path_policy.py` | OK |
| `check_content_contract.py` | 13 errors, none in a changed file (baseline recorded) |
| `ruff check backend` | 50 errors, unchanged from the Phase 1 baseline |
| `ruff check` on changed Python | clean |

### Unverified or blocked

- The live launchd server on port 8484 still runs the pre-monitor code
  (process started 16:00:28, addon sources written 16:19:00 and not restarted),
  so the route is proven on a loopback test server, not on the live service.
  Restarting it is a host action outside this round.
- A real iCloud eviction was not exercised; that needs a live account and stays
  contract-only.
- Linux Drive, Firefox and Thunderbird live proof remains for a Linux host.

## Scheduled phases

The round is scheduled on the `ucore` board at revision 221 as six cards, each
with Plan mode on, Auto Review in `pr` mode, base ref `main` and agent `cline`.
Phases are gated so only one collection of work can start at a time.

| Step | Card | Waits on |
| --- | --- | --- |
| Phase 1 · inventory entry points and owners | `25e5e` | ready now |
| Phase 2 · Mac monitor fixtures and fixes | `f2565` | Phase 1 |
| Phase 3 · Documents-to-Binders fixture and Vault restore | `3778f` | Phase 1 |
| Phase 4 · Depot, Sonic and Teletext qualification | `b1ecd` | Phase 1 |
| Phase 5 · platform evidence matrix and closeout | `63899` | Phases 2, 3 and 4 |
| Merge 11 branches to main | `f919b` | Phase 5 |

Phase 1 is the only ready card. Phases 2, 3 and 4 unlock together when it
settles, so they can run in any order. Phase 5 is the single evidence gate, and
the branch merge is the last step and cannot start before the matrix is
accepted.

The merge card covers the eleven branches that still carry patches absent from
`main`: `consolidation/train0-2026-11-26` (53), `preserve/workspace-closeout-merges-2026-11-17`
(44), `recovery-branch` (15), `sprint/ok-assistant-openrouter-integration` (12),
`sprint/ok-assistant-format-smith-1d` (7), `backup/dev-clean-pre-rebase` (5),
`sprint/ok-assistant-format-smith` (5), `feat/gate-b-admission` (2),
`sprint/ok-assistant-format-smith-1b` (2),
`ui/reading-preferences-and-workflow-stories` (1) and
`work/snackbar-settings-and-vault` (1). The other seventeen local branches carry
no unique patches; their content is already on `main` through earlier squashes,
so merging them would add noise rather than code.

It merges one branch at a time into local `main`, never pushing, with the full
uCore suite between merges and `git merge --abort` or a reset to the recorded
rollback point on any regression. Stop for review with the matrix and the merge
table; do not deploy.

## Rollback

Both baseline commits are unpushed on `sprint/b229c-universal-compat` and
fast-forwarded into local `main`. Reverting is `git reset --hard <base SHA>` per
repository. Runtime state is disposable: `UDOS_HOME`, `UDOS_VAULT_ROOT` and
`SONIC_DEPOT_ROOT` point at the round's temporary tree, and clearing
`UCORE_MAC_MONITOR_PROFILE` and `UCORE_MAC_MONITOR_ROOTS` and restarting uCore
stops observation without deleting history.
