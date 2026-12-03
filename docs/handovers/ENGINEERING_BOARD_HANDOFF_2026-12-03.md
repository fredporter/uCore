# Engineering board handoff — uCore dev tooling removed

Status: complete · 3 December 2026 · owner Engineering · uCore + uEngineering.

## Result

uEngineering owns the development board, approval decisions, round checkouts,
review evidence and Actions receipts. uCore keeps the surface links and removed
the tooling that used to drive the paused Cline Kanban board.

| Area | Before | After |
| --- | --- | --- |
| Board, cards, dependencies | Cline Kanban on `127.0.0.1:3484`, exported to `kanban.json` | uEngineering board in `$UDOS_HOME/runtime/engineering/boards.sqlite3` |
| Approval decisions | uCore Approvals panel and `/api/approvals` | uEngineering **Approvals and receipts** |
| Review of output | worktree previews, captures and annotations through uCore | uEngineering review evidence: file, loopback browser inspection with annotation, or note, hashed and bound to the handed-off commit |
| Checkout ownership | Cline worktrees per card | one manual round per repository reserving primary `main` |
| CI | no coupling between run and card | handoff records the run ID for the exact commit; approval requires it completed successfully |
| Feedback to Cline | stored annotation delivered to the board runtime | copyable handoff text pasted into the operator's own session |

## uEngineering changes

Released as `1c60369 Gate rounds on one checkout, CI and reviewed evidence`.

- `rounds.py` is now wired into the service: start, hand off and interrupt, with
  one active round per repository, a clean `origin/main` match, a single Git
  worktree, a descendant commit check and a run/commit/branch check.
- `review.py` records review evidence bound to the handed-off commit. A file
  must exist in that commit and is hashed; a browser item must be a loopback
  URL with an annotation and an optional hashed capture; a note covers a
  decision with no visible change.
- Approval now requires the commit on `main`, successful completed CI for it and
  at least one review item bound to it. Park and interrupt release the checkout
  and keep a round history.
- The round page emits a copyable Cline handoff. Nothing starts, pays for or
  observes a Cline session.
- 14 tests: contention, handoff, interrupt/recovery, CI gate, evidence binding,
  handoff text and page rendering.

## uCore removals

| Removed | Reason |
| --- | --- |
| `scripts/dev_kanban.py`, `kanban_supervisor.py`, `kanban_cli_round.py`, `kanban_advance.py`, `kanban_round_settings.py` | board launch, heal, dispatch and advancement now belong to uEngineering or are retired |
| `scripts/preview_server.py`, `backend/app/api/approvals.py`, `backend/app/services/annotations.py`, `preview_registry.py` | worktree preview, capture and annotation path; the worktrees are gone and uEngineering records review evidence |
| `backend/app/services/round_accept.py`, `round_advance.py`, `round_settings.py`, `round_state.py` | board-to-git reconciliation of the frozen export |
| `frontend-vue/.../panels/ApprovalsPanel.vue` and the Approvals tab | rehomed to uEngineering |
| `docs/APPROVALS_SURFACE.md` | described the removed surface |
| `config/kanban-advance.json` | advanced cards on the removed board |
| six backend test modules for the above | no code left to test |

`scripts/kanban_toolchain.py` stays: it still resolves and verifies the managed
Cline CLI that operators run. Its Kanban pin is retained only as a rollback
artefact, and `install-engineering-toolchain.sh --check` now requires only
`cline`.

## Host retirement

- `com.udos.kanban-supervisor.plist` and `com.udos.kanban-plan-dispatch.plist`
  were not loaded; both moved to `$UDOS_HOME/runtime/retired-launchd/` with
  `retired-2026-12-03.json`.
- `$UDOS_HOME/runtime/kanban-paused` is read by no code any more. It is kept as
  `kanban-paused.retired` beside `kanban-paused.retirement.json`.
- `com.udos.uengineering` serves `http://127.0.0.1:3486/`. It was restarted and
  the board, round and approval pages return HTTP 200.

## Verification

| Check | Result |
| --- | --- |
| `python3 -m unittest` in uEngineering | 14 passed |
| `pnpm test` (uCore backend) | 1546 passed, 2 failed — both pre-existing and unrelated (`test_ollama_models.py::test_plan_trims_below_disk_floor` reason ordering, `test_software_library.py` global-knowledge dataset drift) |
| `pnpm exec vitest run` | 68 files, 257 tests passed |
| `pnpm build` | type-check and build pass |
| `python3 scripts/check_home_path_policy.py` | OK |
| `python3 scripts/check_content_contract.py` | 25 pre-existing theme contrast errors, none in the touched files |
| `ruff check backend` | 55 pre-existing findings, none in the touched files |
| uEngineering pages | `/`, `/round?board=ucore&card=ca976`, `/approvals?...` all 200 |

## Open items

- Paid dispatch stays paused until an exclusive host-wide run claim, an
  enforceable provider budget and explicit reauthorization exist.
- Browser evidence records an inspection and an optional capture; it does not
  take the screenshot. Use `ucdev · check-visual` or a manual Safari capture and
  point the round page at the file.
- The frozen `kanban.json` export and the legacy receipts remain as audit data.
  They are not read by any current code path.
