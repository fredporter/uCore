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
