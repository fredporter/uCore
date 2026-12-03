# Universal compatibility · Phase 5 evidence matrix and closeout

Owner: uCore Engineering. Card `63899` (`b229c · Phase 5 · platform evidence matrix and
closeout`), board `ucore`, round `63899`. Acceptance brief:
[UNIVERSAL_COMPATIBILITY_AND_MAC_FILE_MONITOR.md](../plans/UNIVERSAL_COMPATIBILITY_AND_MAC_FILE_MONITOR.md).
Round log: [UNIVERSAL_COMPATIBILITY_2026-11-30.md](UNIVERSAL_COMPATIBILITY_2026-11-30.md).

Fixture-only round: no live iCloud or Google data, no host installs, no boot media, no
publishing and no deployment. Every command below was run from the repository named in
its row, on the host recorded under **Environment**.

## Closeout finding: the gate could not judge anything

CI on `main` had been red for two consecutive commits, so no phase could hand off
honestly. Two independent causes, both fixed in the first commit of this round
(`b7a3f51`):

| Cause | Evidence | Fix |
| --- | --- | --- |
| CI pinned `fredporter/uCode` at `61231de`, older than the gridcore source contract the frontend imports (`@udos/gridcore/layers/layer-grid`, `EdgeLink`, `GLYPH_FAMILIES`, `isExpandedLayerMap`) | Frontend Build: 44 `TS2307`/`TS2339`/`TS2305` errors at run `47112838247` | Both checkouts name `5dbba7365e886040418dfc3cd820b5281d76e73a`, the commit the local build compiles against |
| `writing_assist` read `~/Code/uCore/config/{model-policy,agents}.json`, which exists only on the author's machine | 6 backend failures at `47060276777` and `47112838247`: four in `test_prose_skills`, one in `test_writing_assist`, and `agents()` returning `{}` | Shipped config resolves from the code (`SOURCE_CONFIG`), so a checkout anywhere reads the committed policy |
| Disk-floor expiry was labelled with the idleness reason | `test_ollama_models::test_plan_trims_below_disk_floor` | Pressure decides the recorded reason, because idleness alone would not have removed the model |

The config fix is proven outside this machine: in a bare environment
(`env -i HOME=/tmp/nohome PATH=/usr/bin:/bin .venv/bin/python -m pytest`) the three
suites report 45 passed.

### Second pass: what the first green-ish run exposed

Green required two more fixes, found because the first pin bump left 4 failing tests
and 6 type errors:

| Cause | Evidence | Fix |
| --- | --- | --- |
| The UCode surface imports teletext fixtures from `../../uCodePlus`, a sibling CI never checked out | Frontend Build: six `TS2307` for `@uCodePlus/fixtures/teletext/p30*.json` | CI checks `fredporter/uCodePlus` out at `f4cc9648e8` and links it beside the workspace |
| Four prose-skill tests asked the gateway whether it was available before writing, and only a machine running Apple Intelligence answered yes | `test_prose_skills`: four `assert False is True` on a runner, green on the author's Mac | The fixture stands in for the gateway, so the tests assert the skill rather than the host |

Both are the same class of defect as the config path: a test or a build that passes
only where the author happens to be. The round's evidence commit is `cbed59e`, the
commit CI judged green; this section and the two fixes above landed with it.

## Matrix

`pass` means the command in the same row was executed at the SHA in **Environment** and
returned zero. `blocked` names what is missing; nothing here is inferred.

| Platform | Workflow | Result | Command | Evidence |
| --- | --- | --- | --- | --- |
| macOS arm64 | Documents-to-Binders | pass | `.venv/bin/python -m pytest -q backend/tests/test_binder_engine.py backend/tests/test_binder_api.py` | 57 passed in 0.43 s, with the Vault rows below |
| macOS arm64 | Vault history, SPOOL, restore | pass | same run, `test_vault_history.py test_spool_reader.py` | same 57-test run |
| macOS arm64 | Mac file monitor: scan, eviction, bundles, byte budget | pass | `python3 -m unittest discover -s tests` in uCoreMac | 33 passed in 0.026 s |
| macOS arm64 | Monitor route: owner, other profile, foreign Origin, unconfigured | pass | Phase 2 loopback route tests, unchanged this phase | round log, Phase 2 verification |
| macOS arm64 | Depot and Sonic catalogue | pass | `.venv/bin/python -m pytest -q tests/test_depot_status.py` in uCode | 8 passed in 0.19 s |
| macOS arm64 | Sonic Screwdriver CLI | pass | `.venv/bin/python -m pytest -q cli/tests` in SonicScrewdriver | 139 passed in 5.64 s |
| macOS arm64 | Frontend build (vue-tsc + vite) | pass | `pnpm --dir frontend-vue run build` | exit 0, precache 135 entries |
| macOS arm64 | Frontend unit tests | pass | `pnpm --dir frontend-vue exec vitest run` | 257 passed across 68 files |
| macOS arm64 | Backend suite | pass, one host-data exemption | `.venv/bin/python -m pytest -q backend/tests` | 1547 passed. The one failure, `test_software_library`, compares the host's live `~/Code/global-knowledge` dataset and skips when that repository is absent — which is why CI never sees it |
| macOS arm64 | Home path policy | pass | `python3 scripts/check_home_path_policy.py` | `Home path policy: OK` |
| macOS arm64 | Content contract | fail, recorded baseline | `.venv/bin/python scripts/check_content_contract.py` | 25 errors, 27 warnings, 52 findings. Up from the 13 recorded on 30 November and untouched by this phase; the next phase measures against 25 |
| macOS arm64 | Provider writeback: iCloud, Google Drive | blocked | — | needs a live account; contract-only by the brief |
| macOS arm64 | A real iCloud eviction | blocked | — | needs a live account |
| Linux | Documents-to-Binders, Vault restore | blocked | — | no Linux host this round; the code path is shared and covered by the macOS run |
| Linux | Google Drive handoff, Firefox, Thunderbird live intake | blocked | — | needs a Linux host |
| Both | Teletext P600–P609 reader | blocked | — | a `P600` label and doc claims exist; no P601–609 reader, adapter or test at these revisions. A reservation, never a pass |
| Both | Photos/iPhoto to uCodePlus, Zen Browser Web3 routing | contract-only | — | out of scope for the round |

## Phase 4 was never run

`b1ecd` (Phase 4 · Depot, Sonic and Teletext qualification) is still in Backlog, so this
matrix carries the Depot and Sonic rows from the suites that exist and marks Teletext
blocked. The matrix is complete for what was executed, not for what the chain intended.

## Gaps routed to the AV cards

| Gap | Owner card |
| --- | --- |
| Monitor lifecycle has no automated test: shutdown timeout, worker cancellation | `55528` (AV-03) |
| Hardlink and `st_birthtime` move detection untested; degrades silently to appear/disappear | `55528` (AV-03) |
| Linux Drive, Firefox and Thunderbird live proof | `a7e78` (AV-04) |
| The live server on 8484 ran pre-monitor code; restarting it is a host action | `a7e78` (AV-04) |
| Teletext P600–609 is a reservation | `a7e78` (AV-04) |

## Rollback

- CI pin: restoring `61231de` in `.github/workflows/ci.yml` returns to the previous
  pairing, at the cost of the frontend build.
- Writing config: `writing_assist.SOURCE_CONFIG` is derived from the code, so a revert
  restores the `~/Code/uCore` path — do not, that path is the defect.
- Ollama plan: the reason string is the only change; no expiry decision differs, and
  `scripts/ollama_models.py` keeps its receipts under `$UDOS_HOME/runtime/ollama/receipts`.
- The monitor branches are untouched by this phase; the Phase 2 rollback in the round log
  still applies.

## Environment

| Field | Value |
| --- | --- |
| Host | macOS 27.2.1, arm64 |
| Python | 3.15.2 host; uCore `.venv` for the backend suite |
| Node / pnpm | 22.23.1 / 10.33.0 |
| uCore | `2961953d4d` plus this commit |
| uCoreMac | `031dc5b70d` |
| uCoreLinux | `852e2d7a8b` |
| uCoreGoo | `c130902c54` |
| SonicScrewdriver | `4693521a99` |
| uCode | `5dbba7365e` |
| global-knowledge | `ad4a871bdb` |
| uEngineering | `9f84f5e6b3` |
