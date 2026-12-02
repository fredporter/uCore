# Consolidation C03 — current planning published, remote head qualified

Status: complete · 2 December 2026 · owner uCore maintainer · evidence for card `2a4bc`.

## What the card asked for

Publish current planning and the Mission-led branch, with acceptance evidence: tests and
checks recorded, the remote branch matching the local SHA, and review/merge qualification
kept distinct from push.

## What changed in the answer

The card predates the linear-workflow rule. There is no Mission-led branch to publish and
none is created: `main` in the primary checkout is the one line of work, and a second
branch beside it is the divergent line the workspace contract removed on 2 December. The
reconciliation is that the planning documents are published on `main`, and the remote head
is qualified against the local commit rather than against a branch tip.

## Recorded facts

| Fact | Value |
| --- | --- |
| Local `main` | `232222b95575b1fa03d398955bbbc262791c11ba` |
| `origin/main` (fetched) | `232222b95575b1fa03d398955bbbc262791c11ba` |
| `git ls-remote origin refs/heads/main` | `232222b95575b1fa03d398955bbbc262791c11ba` |
| Current branch | `main` |
| Working tree | clean, 0 changed paths |
| Branches in the repository | `main` only |

The three refs agree, so the published planning matches the reviewed commit. Push is not
the qualification: what was pushed was a reviewed commit whose checks are recorded below,
and no review or merge step is being claimed by having pushed it.

## Planning published in this round

- `docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md` — the uCore delivery order, the
  two card-data faults that stopped dispatch, and the 23 cards that are references.
- `backend/app/services/round_settings.py` with `scripts/kanban_round_settings.py` — the
  `--repair` mode that made 40 cards dispatchable again (`b660d93`).

## Checks

`bash scripts/check_all.sh`, 2 December 2026, from a clean tree:

- 12 of 13 steps passed: home path policy, depot coverage, depot reconcile, device dataset,
  published canon manifest, knowledge doctrine, uKnowledge index, device docs, software
  library and its doc, depot drill (offline restore of every artifact), shadow window
  (2 of 7 nights observed, today received), local models (10 models, none pinned missing),
  and the 293 cronova and ops tests.
- 1 step failed, outside this repository's authority: `global-knowledge` canon index is
  stale for `standards/GRIDCORE-LATTICE-SPEC.md`. The index is Layer 0, Wizard-owned, so it
  is reported here and not rebuilt by this round.

`backend/tests` full suite: 1642 passed, 1 failed.
The failure is `test_ollama_models.py::test_plan_trims_below_disk_floor`, which asserts the
first expiry reason is the disk floor while the record is also past its 30-day mark; it is
date-sensitive, pre-existing, and untouched by this round.

Focused suite for this round: `backend/tests/test_round_settings.py` 20 passed, `ruff`
clean.

## What is not claimed

No branch, pull request or merge was created. No remote history was rewritten. The
Mission authoring and Queue attribution work belongs to `06d2d` and `202a4`, which remain
references until a current source gap is confirmed.
