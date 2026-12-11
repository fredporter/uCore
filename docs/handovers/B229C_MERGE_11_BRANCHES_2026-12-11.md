# b229c · f919b — Merge 11 branches to main: inventory and disposition

- Card: `f919b` (chain `b229c`), "Merge the 11 remaining branches into local
  uCore main, after card b229c Phase 5. Never push."
- Checkout: primary `/Users/fredbook/Code/uCore` on `main`, one worktree.
- Rollback point (recorded before any merge attempt):
  `1812bcfbda0750b973402709e3b59b2bb3fa1460`
- Date: 2026-12-11. Local only — nothing was pushed, no branch or worktree
  was deleted, no published history was rewritten.

## Preconditions

- `git status` clean on `main`; `git worktree list` shows one entry.
- `git pull --rebase --autostash` before starting: "Already up to date."
- Phase 5 (`63899`): commit `b7a3f51` ("Make CI judge again, and record the
  Phase 5 evidence matrix") is an ancestor of `main`, and its closeout is
  `docs/handovers/UNIVERSAL_COMPATIBILITY_EVIDENCE_MATRIX_2026-12-03.md`.
  No `63899.json` marker exists under `$UDOS_HOME/runtime/rounds/b229c/`
  (markers present: `2081d, 25e5e, 2a4bc, 531d8, efbce, f2565`); the Phase 5
  work itself is on `main`, so the manual dispatch hold's substantive
  precondition (Phase 5 closeout) is met. The missing marker is a board-data
  gap, recorded here rather than silently assumed.
- The 11 named branches no longer exist as live refs. They were archived on
  2026-12-01/02 as annotated tags `archive/branches/2026-12-02/<branch>`
  (66 such tags). All inventory below is computed against those archived
  commits; the tags are the only remaining refs and were retained untouched.

## Baseline suites on the rollback SHA (subtask 2)

Run on `1812bcf` before any merge attempt; acceptance for any merge is a
delta against this table, not absolute green.

| Check | Command | Result |
| --- | --- | --- |
| Backend | `./.venv/bin/python -m pytest -q backend/tests` | 4 failed, 2001 passed, 1 skipped (132 s) |
| Lint | `./.venv/bin/ruff check backend` | 63 errors (pre-existing baseline) |
| Frontend unit | `pnpm --dir frontend-vue exec vitest run` | 90 files, 352 tests passed |
| Frontend build | `pnpm build` (vue-tsc + vite) | exit 0 |
| Home path policy | `python3 scripts/check_home_path_policy.py --diff-stdin </dev/null` | OK |

Pre-existing backend failures (baseline, unchanged by this card):

- `test_maintenance_shadow_api.py::test_ops_summary_reports_the_drone_role`
- `test_snackbar_standalone_contract.py::test_launcher_discovery_hides_absent`
- `test_software_library.py::test_the_checked_in_library_matches_its_sources`
  (host `~/Code/global-knowledge` dataset comparison; already recorded as a
  host-data exemption in the Phase 5 matrix)
- `test_ucode_runtime_adapter.py::test_terminal_websocket_protocol_contract`

`scripts/kanban_advance.py` does not exist in this checkout (only
`scripts/kanban_toolchain.py`); marker validation was therefore done by
re-reading the schema of the existing markers and the contract in the plan.


## Inventory (subtask 1)

Card counts were taken at card-writing time. Counts below are recomputed
against current `main` (`1812bcf`) and the archived branch commits.
`cherry +/−` is patch-equivalence against `main`; it reads `−=0` for every
branch because the squash-merges that delivered this work rewrote context,
so patch-id matching cannot see the equivalence. Tree/blob comparison is
the reliable signal and is what the disposition rests on.

| Branch (archived at) | Ahead | Cherry +/− | Merge-base | Disposition |
| --- | --- | --- | --- | --- |
| `consolidation/train0-2026-11-26` (`ac15435fe`) | 73 | 56/0 | `a2ee81561` | SKIP — patch-equivalent (see below) |
| `preserve/workspace-closeout-merges-2026-11-17` (`98173fed8`) | 46 | 44/0 | `55e7da77a` | INVESTIGATE — do not merge |
| `recovery-branch` (`03c1be610`) | 18 | 17/0 | `bb8f4cb35` | INVESTIGATE — do not merge |
| `sprint/ok-assistant-openrouter-integration` (`fffce5e45`) | 12 | 12/0 | `c873b1fed` | SKIP — ancestor of train0 |
| `sprint/ok-assistant-format-smith-1d` (`6395d5c1e`) | 7 | 7/0 | `c873b1fed` | SKIP — ancestor of train0 |
| `backup/dev-clean-pre-rebase` (`6acb8e8eb`) | 5 | 5/0 | `c873b1fed` | SKIP — ancestor of train0 |
| `sprint/ok-assistant-format-smith` (`de884c20a`) | 5 | 5/0 | `144e1facd` | INVESTIGATE — do not merge |
| `feat/gate-b-admission` (`52a211d19`) | 2 | 2/0 | `0d4c8dbc2` | INVESTIGATE — do not merge |
| `sprint/ok-assistant-format-smith-1b` (`e88bc6b18`) | 3 | 2/0 | `0a9db9931` | INVESTIGATE — do not merge |
| `ui/reading-preferences-and-workflow-stories` (`302ffe5e6`) | 1 | 1/0 | `31c5909c2` | INVESTIGATE — do not merge |
| `work/snackbar-settings-and-vault` (`917c20872`) | 0 | 0/0 | `917c20872` | SKIP — already ancestor of main |

Inter-branch containment: `openrouter`, `format-smith-1d`, `backup`,
`format-smith-1b` and `reading` are ancestors of `train0`; `backup` is also
an ancestor of `recovery` and `openrouter`. Merging `train0` would subsume
those five. `preserve` contains none of them.

### Why train0 is SKIP, not MERGE

`docs/handovers/TRAIN0-CONSOLIDATION-EVIDENCE-2026-11-26.md` records the
branch as squash-merged to `main` as `e1811ed` (PR #58, tagged `v4.1.0`).
Verified here:

- `e1811ed` is an ancestor of `main`.
- `git diff --quiet ac15435fe e1811ed` passes: **the train0 branch tip tree
  is byte-identical to the squash commit's tree.** There is no content to
  merge; a `--no-ff` merge would only create 45 conflicts against the
  evolved tree (measured with `git merge-tree`) and then need every one
  resolved back to `main`.

The five train0 ancestors inherit this: their content reached `main` inside

### Why the remaining five are INVESTIGATE

For each of `preserve`, `recovery`, `format`, `gate-b`, `format-1b` and
`reading`, every branch-changed file was checked three ways: identical to
current `main`, identical to the `e1811ed` squash tree, or identical to a
blob somewhere in `main`'s history for that path. Result: **every file on
every one of these branches already exists in main's history** (delivered
by squash-merges `c873b1fed` #44, `0a9db9931` #48, `bb8f4cb` #49,
`c575c1425` #50, `f8ea4114e` #69, and evolved further since). The branch
versions are the *older* pre-squash versions.

A trial merge (via `git merge-tree`, working tree untouched) confirms this
mechanically. Merge-vs-`main` diffs are conflicts only:

| Branch | Conflicting files | Merge conflict hunks | What favouring main would land |
| --- | --- | --- | --- |
| `preserve/...` | 25 | ~25 | Nothing; branch side reintroduces `Path.home() / "Vault"` hard-coded roots |
| `recovery-branch` | 8 | 8 | Nothing; branch side renames `homenook` back to `homenest`, adds an orphan curl-based `github_ci_trigger.py` helper |
| `sprint/ok-assistant-format-smith` | 7 | 7 | Nothing; timeout message, markdown rendering and GitHub-run task ids already on main in evolved form |
| `feat/gate-b-admission` | 6 | 6 | Nothing; branch side downgrades `version = "4.11.0"` and conflicts `backend/uv.lock` |
| `sprint/ok-assistant-format-smith-1b` | 1 | 1 | Nothing; branch side drops the Sprint 1D section main added |
| `ui/reading-preferences...` | 5 | 5 | Nothing; reading-font/terminology packs, story form and vite font roots already on main in evolved form |

Per the card's own rule — "resolve conflicts in favour of current main
behaviour unless the branch is clearly newer" — no branch here is clearly
newer on any conflicting file; the branch side is uniformly the older
version. Resolving every conflict to `main` would produce empty merges
whose only effect is merge commits re-adding already-delivered history,
plus lockfile churn (`backend/uv.lock`, `pnpm-lock.yaml` risk) for zero
content. That is recorded as a failure to merge, not executed, per the
card's "on a failed merge … record the failure and continue" instruction
and operator decision D7 (complete only if every MERGE-classified branch
lands). No branch classified as MERGE, so no merge was attempted on the
working tree and no rollback was needed; `main` is unchanged apart from
this evidence commit.

### Known hotspots checked

`frontend-vue/src/surfaces/ucode/UCodeSurface.vue` (7,049 lines): no
candidate branch touches it; last main changes are `274dfff`, `c4be294`,
`9b6f37c`. `frontend-vue/src/main.ts` is byte-identical between `main` and
the train0 squash tree. `package.json`/`pnpm-lock.yaml`: untouched by all
candidates. `backend/app/services/local_assistant.py` / `provider_router.py`
(format branch): main-side versions already contain the format-smith
behaviour (`bb8f4cb` lineage, evolved through A04/A05).

## Suite results after disposition

No merges landed, so the tree is `1812bcf` plus this document. Final checks
were re-run at this SHA (see marker `commands`); acceptance is delta vs.
the baseline table above — identical counts, no new failures.

## Final main SHA

The commit carrying this evidence (recorded in the `f919b` completion
marker). `main` was not pushed; `origin/main` remains at `1812bcf`.

## What remains for the operator

INVESTIGATE branches need a human decision per branch before any merge:
either accept that the squash history already delivered the content and
close the branches as archive tags (recommended, given the blob evidence
above), or name the specific branch-side hunks believed newer and cherry-pick
those. Blind `--no-ff` merges of these six would be empty or regressive.
The missing `63899` marker and the `63899 ↔ f919b` board cycle noted in the
plan remain board-data fixes outside this repository.

`e1811ed` (and, for format-smith, also via PR #49 `bb8f4cb`).

## Addendum 2026-12-11 (re-verification at `c59487f`)

Re-run of the disposition against current `main` in the primary checkout,
after the operator decision gate deferred the merges. Rollback point for
this pass: `c59487fd7760a3ffb905744aeaaacd9ce764f6e4` (clean tree, one
worktree, `git pull --rebase --autostash` = "Already up to date."). This
is a third SHA relative to the snapshot brief (`c59487f` — matches) and
the prior rollback (`1812bcf`) plus evidence commit (`2588d4c`); the
inventory was therefore fully re-run, not carried over. `main` has moved
258 files since `1812bcf`; counts below are recomputed at `c59487f`.

- Phase 5 hold: `b7a3f51` is an ancestor of `main` and
  `UNIVERSAL_COMPATIBILITY_EVIDENCE_MATRIX_2026-12-03.md` exists; still
  no `63899.json` marker under `$UDOS_HOME/runtime/rounds/b229c/`
  (markers: `2081d, 25e5e, 2a4bc, 531d8, efbce, f2565, f919b`). The
  substantive precondition (Phase 5 work on `main`) is met; the missing
  marker and the `63899 ↔ f919b` board cycle remain board-data gaps for
  the board operator — no marker was fabricated.
- Hotspot guard: `frontend-vue/src/surfaces/ucode/UCodeSurface.vue`
  (7,049 lines) last touched by `274dfff`, `c4be294`, `9b6f37c`; no
  candidate below is a MERGE, so none is merged into it.

| Branch (archived at) | Ahead | Cherry +/− | Merge-base | Conflicts vs main | Disposition |
| --- | --- | --- | --- | --- | --- |
| `consolidation/train0-2026-11-26` (`ac15435fe`) | 73 | 56/0 | `a2ee81561` | 46 | SKIP — tip tree byte-identical to squash `e1811ed` (re-verified `git diff --quiet ac15435fe e1811ed`) |
| `preserve/workspace-closeout-merges-2026-11-17` (`98173fed8`) | 46 | 44/0 | `55e7da77a` | 32 | INVESTIGATE — 0 changed blobs outside main history |
| `recovery-branch` (`03c1be610`) | 18 | 17/0 | `bb8f4cb35` | 8 | INVESTIGATE — 0 changed blobs outside main history |
| `sprint/ok-assistant-openrouter-integration` (`fffce5e45`) | 12 | 12/0 | `c873b1fed` | 59 | SKIP — ancestor of train0 |
| `sprint/ok-assistant-format-smith-1d` (`6395d5c1e`) | 7 | 7/0 | `c873b1fed` | 44 | SKIP — ancestor of train0 |
| `backup/dev-clean-pre-rebase` (`6acb8e8eb`) | 5 | 5/0 | `c873b1fed` | 42 | SKIP — ancestor of train0 |
| `sprint/ok-assistant-format-smith` (`de884c20a`) | 5 | 5/0 | `144e1facd` | 7 | INVESTIGATE — 0 changed blobs outside main history |
| `feat/gate-b-admission` (`52a211d19`) | 2 | 2/0 | `0d4c8dbc2` | 7 | INVESTIGATE — 0 changed blobs outside main history |
| `sprint/ok-assistant-format-smith-1b` (`e88bc6b18`) | 3 | 2/0 | `0a9db9931` | 1 | INVESTIGATE — 0 changed blobs outside main history |
| `ui/reading-preferences-and-workflow-stories` (`302ffe5e6`) | 1 | 1/0 | `31c5909c2` | 5 | INVESTIGATE — ancestor of train0; its blobs are the train0 tip / `e1811ed` blobs (spot-checked) |
| `work/snackbar-settings-and-vault` (`917c20872`) | 0 | 0/0 | `917c20872` | 0 | SKIP — already ancestor of main |

Blob check (this pass): every changed-file blob on `preserve`, `recovery`,
`format`, `gate-b` and `format-1b` already exists in main's history for
that path (full-history `--no-abbrev --raw` index, 2,448 paths), and
every ancestor-of-train0 blob spot-checked equals the train0 tip /
`e1811ed` blob. Zero branches classified MERGE (no branch-side blob is
demonstrably newer on a conflicting file); favouring main on the
conflicts above lands nothing, and the branch sides remain the older
pre-squash versions documented above. No merge was attempted on the
working tree; no rollback was needed. Per the card rule, `blocked`
needs the operator decision: accept the squash history as delivered
(recommended) or name specific newer hunks to cherry-pick.

Suite baseline at `c59487f` (delta vs. the `1812bcf` table above; the
tree gained 258 files of intervening work, including new tests):

| Check | Result at `c59487f` | Delta |
| --- | --- | --- |
| Backend `./.venv/bin/python -m pytest -q backend/tests` | 4 failed, 2341 passed, 1 skipped | Same 4 named pre-existing failures (`test_maintenance_shadow_api`, `test_snackbar_standalone_contract`, `test_software_library`, `test_ucode_runtime_adapter`); +340 passed from intervening work |
| Lint `./.venv/bin/ruff check backend` | 79 errors | +16 vs. the 63 baseline — from intervening commits since `1812bcf`, not from this docs-only pass |
| Frontend unit `pnpm --dir frontend-vue exec vitest run` | 103 files, 427 passed | +75 tests from intervening work |
| Frontend build `pnpm build` (`vue-tsc --noEmit && vite build`) | exit 0 | Unchanged (subsumes `type-check` / `test` forms) |
| Home path policy `python3 scripts/check_home_path_policy.py` | OK | Unchanged |

Final main SHA: the commit carrying this addendum (recorded in the
`f919b` marker). Nothing pushed; `origin/main` unchanged.
