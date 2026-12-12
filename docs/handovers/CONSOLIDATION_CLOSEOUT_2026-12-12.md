# Consolidation closeout — umbrella disposition `38478` (2026-12-12)

Card: `38478`, Consolidation sprint — 2026-11-10 (umbrella). Bounded
verification + disposition closeout only: no product code, no extension
packages, no GK/canon writes, no live accounts touched. Pinned revision
`16b6980e77260925220bf00fd5ff87db06723977` (clean `main`, one worktree).
Source plan: `docs/plans/CONSOLIDATION_SPRINT_2026-11-10.md` (addendum of
2026-12-12 in that file). Board record:
`docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md` amendment of this
date (`38478` stays in "references, not work", no rows moved).

## S1 — C01–C08 evidence inventory (this snapshot)

| ID | Card | Evidence on `main` |
|---|---|---|
| C01 | `98110` (uCorePub, cross-board) | PR #43 `55e7da77`; PR #46 `144e1fac` |
| C02 | `7e8b4` (global-knowledge, cross-board) | `docs/handovers/C02_GLOBAL_KNOWLEDGE_TRACKING_2026-12-11.md`; GK `main 3c4e546…`, archive tags incl. `5ef7c6b…` (proposal, not merged) |
| C03 | `2a4bc` | `561e127`; `docs/handovers/CONSOLIDATION_C03_PUBLICATION_2026-12-02.md` |
| C04 | `a80a9` | `docs/EXTENSION_REGISTER.md` + `scripts/check_extension_register.py`; `docs/handovers/C04_EXTENSION_DISPOSITION_2026-12-11.md` |
| C05 | `c68be` | PRs #43/#46; `backend/app/services/docs_mirror.py` roots = uCore/uCode/uCodePlus only |
| C06 | `1a80a` | `110743fdbb2a6282fb3450094b8a352f3431333a` |
| C07 | `2ecec` | `0ea555b0da6d4ebd07b42ddeb60e3ae90c5d6923` |
| N06 | `6d43c` | `acb9065db5dbf17de58b8ad23ee9e3b643baa4ee`, CI-stable follow-up `a15cab9609e0b07604bbb2fa47d43136ad5d053a` |
| C08 | `f1185` | `eda480e68f5163b06a7a902d69b38eb280cb3dbc` (closeout commit in the sprint plan) |

Final local qualification recorded in the sprint plan: 770 backend /
164 frontend / 917 action controls / 6 publishing tests.

## S2 — Register/docs drift check

- `python3 scripts/check_extension_register.py` — exit 0 ("Extension
  register matches the packages and the manifest contract").
- `python3 scripts/check_documentation_guides.py` — exit 0 ("Documentation
  guides and redirects resolve").
- Mirror roots in `backend/app/services/docs_mirror.py`:
  `("uCore", "uCode", "uCodePlus")` — retired sibling uFlow/uKnowledge
  assumptions gone; optional missing roots tolerated.

## S4 — Changed-product gates (docs-only change)

- `python3 scripts/check_home_path_policy.py` — OK.
- `bash scripts/validate_planning_governance.sh` — passed.
- `git diff --check` — clean (recorded at the checkpoint commit).

## Disposition

`38478` closes as **Done/Reference after `f1185`**, mirroring `4a28b`
(closes only after `98110` + `7e8b4` + `ec4f6` carry evidence) and `67f9a`
(Bangle umbrella, After all six). Explicit After edges recorded for the
board operator: `38478` After `98110` C01 (hard-evidence cross-board),
`7e8b4` C02 (soft/satisfied-by-consumption; `90aa6` K12 carries the hard
C02→corpus edge), `2a4bc` C03 (hard-evidence via `f1185`), `6d43c` N06
(hard, shipped), `f1185` C08 (hard, final predecessor). No follower:
`f1185` is the follower of `38478`'s work, not the reverse. Non-edges:
`38478` is not a predecessor of `ec4f6` K03 / `90aa6` K12 / `2c647` K14 /
`fb070` K11 / `22c21` A02 / `40b08` A03 / `791b3` Round 1 (those key off
`7e8b4`/`98110`/`a80a9` directly), is parallel to parent narrative `5bf4a`,
and `60bc8` Edition publishing (consumer of the C04/C06 register) is not
blocked by it. Final closure standard and move-vs-record choice remain
the board operator's; per every 2026-12-11 precedent this pass records
edges only and moves no rows.

## Deferred (not this card, parent backlog owns)

- SnackMachine/uCode2 runtime install/removal qualification
  (`docs/handovers/C04_EXTENSION_DISPOSITION_2026-12-11.md` deferred list).
- GK Wizard content/edition approval; 518-path provenance review; K1–K5
  production gate (`docs/plans/KNOWLEDGE_K5_RELEASE_RECORD_2026-12-11.md`).
- Parent-backlog programme work: K09/K14/K10/K12/K03 (curated-applications
  sprint), W01–W06 (workspaces/vault governance), live Google/Apple/
  WordPress rounds, Linux native adapters, remote Drone enrollment,
  authenticated profile switching (workspace-completion final
  qualification rounds).
- Pre-existing gap recorded, not gated here: `main` has no branch
  protection/ruleset (K07 finding,
  `docs/handovers/K07_REPOSITORY_PUBLISHING_ALIGNMENT_2026-12-11.md`).
