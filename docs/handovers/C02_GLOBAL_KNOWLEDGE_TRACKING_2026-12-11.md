# C02 — Global-knowledge delivery tracking (bounded first pass)

Status: first pass complete · 11 December 2026 · owner global-knowledge
maintainer (tracked from uCore) · evidence for card `7e8b4` (consolidation
C02).

Import key: `610c8cebbf8e34f47c58`. Source plan:
`docs/plans/CONSOLIDATION_SPRINT_2026-11-10.md` C02 row. Board order: see
the Delivery order amendment of this date
(`docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md`) — `7e8b4` sits in
Wave 3 cross-board tracking and keeps its physical Act-7 slot as a
parallel-safe evidence gate. This is consolidation C02, **not** `[4f52c]`
F06/C02 (Act 30, curated-programme numbering), and K1
(core-scope selection, `fdf6b`, GK-owned) is linked to C02, not identical
to it.

This round was uCore-docs-only and read-only toward `global-knowledge`:
no GK edits, no fetch/push/delete in GK, no installed-canon writes, no
blind reset/pull/merge, no branch or worktree created in either
repository. Selective canon delivery itself, rights/provenance review of
the 518 local-only paths, revision of the three held specs, and closing
the K1–K5 production gate remain open and are **not claimed** here.

## What the card asked for

Owner: global-knowledge maintainer. Track the owner's work on the
global-knowledge Kanban board. Acceptance evidence (verbatim from
`CONSOLIDATION_SPRINT_2026-11-10.md:15`): "Recorded SHAs, untracked
inventory/checksums and recovery reference; reviewed content decisions;
no blind reset/pull or installed canon writes."

## Subtask 0 — live read-only verification (2026-12-11T06:15Z)

Method (K07 precedent): `gh repo view`, GitHub branch/tag APIs
(`gh api repos/fredporter/global-knowledge/...`), and local read-only
git inspection in `~/Code/global-knowledge` (`status`, `rev-parse`,
`for-each-ref`, `merge-base`, `ls-tree`, `cat-file`). No `fetch`, push,
pull, merge, or deletion was performed in GK.

| GK ref | Local | Remote (`gh api`) | Note |
| --- | --- | --- | --- |
| `main` (HEAD) | `3c4e54622fd050246b23f850271dfe2010cabcb4`, branch `main`, clean, 1 worktree | `3c4e54622fd050246b23f850271dfe2010cabcb4`, `pushedAt 2026-12-09T16:18:35Z`, not archived, not a fork | Match. Sole remote branch. |
| `preserve/canon-local-main-2026-11-24` | tag `ec4dddc346a0dea7c47cc7951556b306c2551a48` → commit `1a64f69613d7d8eec379816c3f4fddf7f5a44e96` | `1a64f69613d7d8eec379816c3f4fddf7f5a44e96` (peeled) | Annotated tag; retained. |
| `preserve/contributor-corpus-2026-11-26` | tag `83042ae5b2514d4ed634d3d0f04700578f317959` → commit `5bb1c457dc9f21c61b5f231f6b3437946b4b3297` | `5bb1c457dc9f21c61b5f231f6b3437946b4b3297` (peeled) | Annotated tag; retained. |
| `archive/branches/2026-12-02/plan/selective-canon-reconciliation` | `5ef7c6b09bae522000424a12457ae42ae50e1e7a` | same | Lightweight tag at proposal tip. |
| `archive/branches/2026-12-02/recovery/consolidation-2026-11-10` | `f45573ca4f36b9b4c2efbd2eadd52db3ff85c114` | same | Recovery commit; holds 4 files. |
| `archive/branches/2026-12-02/preserve/local-2026-11-10` | `5e6abf3327b56f8902d25fcb0f2a263339d00bf8` | same | Original local `main` tip. |
| `archive/branches/2026-12-02/preserved/installed-baseline-2026-11-09` | `5e6abf3327b56f8902d25fcb0f2a263339d00bf8` | same | Same commit, second tag. |
| `archive/branches/2026-12-02/plan/c02-divergence-record-2026-11-24` | `090f158d1abf79eef4c06caf0fd67f09074649dd` | same | Divergence record. |
| `archive/branches/2026-12-02/canon/curation-tranche-1-2026-11-26` | `4b8db7c5aed592af3a1b831ccd8d9663c4b84d64` | same | — |
| `archive/branches/2026-12-02/canon/tranche-2-2026-11-27` | `9c8571342e679c1aa19f82b26ab0ff68e25610f9` | same | — |
| `archive/branches/2026-12-02/candidate/contributor-corpus-2026-11-26` | `5bb1c457dc9f21c61b5f231f6b3437946b4b3297` | same | Same commit as preserve tag. |

Discrepancies vs the 2026-11-10 snapshot — listed, none silently
"fixed":

- The selective proposal tip moved: `1b19557` ("docs: reconcile
  knowledge authority and container contracts selectively") is **an
  ancestor** of the archived-tag tip `5ef7c6b` ("Record Core knowledge
  candidate and source evidence", via `c3d69e2`). The proposal chain is
  **not merged to `main`**: `merge-base 1b19557 main` and
  `merge-base 5ef7c6b main` are both
  `c69c46c5491cddf186b8fe4519fdfe447bee4568` (the fetched-upstream tip),
  and neither is an ancestor of `main`. Disposition recorded: superseded
  as a branch by the 2026-12-02 archive tags; its content was not
  wholesale merged — `main` at `3c4e546` is a separate, later history.
- Still no common ancestor between the local line (`5e6abf3…`,
  `1a64f69…`) and `main`: `merge-base main
  preserve/canon-local-main-2026-11-24` exits 1 (no merge base). A
  routine pull/merge remains forbidden; there is nothing to merge.
- The three Markdown files that were untracked on 2026-11-10 have since
  been edited in GK `main` and no longer hash to their 2026-11-10
  values (see inventory below). The GIF is absent from the current GK
  working tree but present in the recovery commit. This round changed
  nothing to cause or conceal that drift.

## Acceptance evidence (C02 phrases, answered)

### Recorded SHAs

- Local tip at divergence: `5e6abf3327b56f8902d25fcb0f2a263339d00bf8`
  (`GLOBAL_KNOWLEDGE_RECONCILIATION_2026-11-10.md:5`; still reachable
  via the two archive tags above).
- Fetched upstream tip: `c69c46c5491cddf186b8fe4519fdfe447bee4568`
  (`:7`); merge base of the proposal chain and current `main`.
- Current GK `main`: `3c4e54622fd050246b23f850271dfe2010cabcb4`
  (local = remote, 2026-12-11T06:15Z).
- Proposal `1b19557` → archived tip
  `5ef7c6b09bae522000424a12457ae42ae50e1e7a`; recovery
  `f45573ca4f36b9b4c2efbd2eadd52db3ff85c114`.

### Untracked inventory / checksums

Original 2026-11-10 inventory (bytes + sha256, verbatim from
`GLOBAL_KNOWLEDGE_RECONCILIATION_2026-11-10.md:13-36`) and
S0-verified recovery blobs:

| Path | Bytes (2026-11-10) | sha256 (2026-11-10) | Recovery blob (`f45573c…`) |
| --- | --- | --- | --- |
| `EDITION_PLAN.md` | 1748 | `64356dabf379a626aa59dfd7f334323146f68b7c09b142c57de0d0075cae6833` | `fc5eeac33eb3727278c5b8f9285d87908ddab687` |
| `elements/bob-zen_envelope-teletext_ceefax.gif` | 201 | `3568b0fc03f95c82e96ee531407415d85599699db9f9012a957b85c4938d1ae5` | `4924d7e67fb61882efb54735d26536367e86215a` |
| `standards/COMMUNICATIONS-LOOP-SPEC.md` | 3440 | `af2613d2be27fe47ef3695126fa0fefb4e1eb7c71da1cf9458d881da6f5cc15a` | `b34c00b60cebf76d1c177b1f4aea0d9cb29ba17a` |
| `standards/GRIDCORE-LATTICE-SPEC.md` | 3374 | `fb405c2e18c597e37465981ea9888c97e55eaaa106263048f48cb67cadd572da` | `2ccd9ea624572c7a73e521fd4eded9a139674943` |

Current GK working tree (2026-12-11, read-only `shasum`/`wc -c`):
`EDITION_PLAN.md` 1855 bytes,
`856007789418661d665f0b4d57757d624520dfbb81d7fee05934e36a5c9ee089`;
`standards/COMMUNICATIONS-LOOP-SPEC.md` 3567 bytes,
`09997afd99664c54d50e3f3765d625edd807bfd66d2ace7a8892da5668ea1e80`;
`standards/GRIDCORE-LATTICE-SPEC.md` 6084 bytes,
`a0ddb2a7728159cd19d802c9c5a9e83a84304b90e8177d4a6de04e5aaf9db419`;
the GIF is **absent** from the current working tree (preserved in the
recovery commit above). The drift is recorded, not reconciled here.

### Recovery reference

Both 2026-11-10 tips were retained as `preserve/local-2026-11-10` and
`preserve/upstream-2026-11-10` (`:9`); the four untracked files were
committed on `recovery/consolidation-2026-11-10` (`:38`). K07's
2026-12-11 inventory (`K07 handover:114-124`) records the same history
now preserved in remote tags, still with no common ancestor. S0
confirms those tags are present locally and remotely (table above).
The recovery reference is therefore off the "local branch only" footing
the 2026-11-10 record assumed — see the addendum correcting the stale
"remain local" line.

### Reviewed content decisions

Recorded in `GLOBAL_KNOWLEDGE_RECONCILIATION_2026-11-10.md:48-58` and
unchanged by this pass: 518 local-only paths, 1 upstream-only
(`VERSION`), 1 differing (`README.md`), 0 identical
(`GLOBAL_KNOWLEDGE_COMPARISON_2026-11-10.json`); holds on
`CONTAINER-STANDARDS` (Tomb semantics),
`KNOWLEDGE_LAYERING_AND_CONTRIBUTION_SPEC` (model/cloud claims),
`SOVEREIGN_HOST_REFERENCE` (wording); "No corpus files approved for a
release in this pass." Those holds still stand. The selective proposal
at `1b19557` addressed README/layering/host reference/container
contracts on its branch, but content/edition approval and publication
stayed open (`CONSOLIDATION_SPRINT:37`) and were never merged to
`main`. **Still open:** Wizard content/edition approval, standards
approval, and the 518-file provenance review.

### No blind reset/pull or installed canon writes

Satisfied and still satisfied: both histories were retained, no routine
pull/merge or wholesale replacement was used (`:9`), and no installed
Public baseline changed (`:38`, `CONSOLIDATION_SPRINT:37`). This round
performed read-only inspection only — no fetch/push/pull/merge/reset/
delete in GK, and no canon write was made or claimed.

## What is not claimed (closeout)

- Selective canon delivery itself: **not performed.** The `1b19557`
  proposal was not merged to `main` (`3c4e546`); no GK file was edited.
- Rights/provenance review of the 518 local-only paths: **open.**
- Revision of the three held specs (Tomb/Crypt, layering, host
  reference) in GK: **open**; ownership is an operator decision (see
  Delivery order amendment) — not silently absorbed here.
- Installed-canon writes: **none** made or claimed. Canon installation
  happens only via the separately validated edition workflow (`98110` /
  `ec4f6`).
- The K1–K5 production gate: **still open.** K1 disposition and Wizard
  standards approval are explicitly owed
  (`KNOWLEDGE_K5_RELEASE_RECORD:121-124`; `KNOWLEDGE_COMPLETION_SPRINT.md`
  bounded-pass section). K1 ≠ C02.
- Closure standard for `7e8b4`: this handover evidences tracking and
  preservation, not content approval. Whether `7e8b4` closes now on
  GK-board evidence (`3c4e546` + tags + `1b19557` proposal) or stays
  open pending Wizard approval and provenance review is an operator
  decision recorded in the Delivery order amendment; the board
  disposition is not taken from uCore docs.

## Verification (run in this round)

```bash
python3 scripts/check_home_path_policy.py
bash scripts/validate_planning_governance.sh
python3 scripts/check_documentation_guides.py
git diff --check
```

Results recorded at the S4 checkpoint in the Delivery order amendment
of this date.

## Addendum, 12 December 2026 (C02 re-verification pass `7e8b4`, S0–S3)

Resumed at pinned uCore `cb5f6491f8827b1a8b54e0972cd4a97f79afae8a`
(clean, primary checkout, one worktree). This addendum does not rewrite
the 11 December record above; it re-verifies it live and records the one
drift found. Method unchanged: `gh repo view`, GitHub branch/tag APIs,
and local read-only git inspection in `~/Code/global-knowledge`
(`status`, `rev-parse`, `for-each-ref`, `merge-base`, `ls-tree`,
`cat-file`, `diff --name-only`, `shasum`/`wc -c`). No `fetch`, push,
pull, merge, reset, or deletion was performed in GK, and no GK file was
edited; `~/Public/global-knowledge` was only stat-checked (not a Git
repository; directory mtime 2026-12-01).

Verification timestamp: 2026-12-12T02:00:22Z.

### S0 — live read-only re-verification

| GK ref | Local (2026-12-12) | Remote (`gh api`) | vs 11 Dec record |
| --- | --- | --- | --- |
| `main` (HEAD) | `f93e696384cdb27500dc85a3ace715532390cd5c`, branch `main`, clean, 1 worktree | `f93e696384cdb27500dc85a3ace715532390cd5c`, `pushedAt 2026-12-11T12:06:20Z`, not archived, not a fork; sole remote branch | **Moved** (see below); local = remote |
| `preserve/canon-local-main-2026-11-24` | tag → `1a64f69613d7d8eec379816c3f4fddf7f5a44e96` | same (peeled) | Unchanged |
| `preserve/contributor-corpus-2026-11-26` | tag → `5bb1c457dc9f21c61b5f231f6b3437946b4b3297` | same (peeled) | Unchanged |
| `archive/branches/2026-12-02/plan/selective-canon-reconciliation` | `5ef7c6b09bae522000424a12457ae42ae50e1e7a` | same | Unchanged |
| `archive/branches/2026-12-02/recovery/consolidation-2026-11-10` | `f45573ca4f36b9b4c2efbd2eadd52db3ff85c114` | same | Unchanged |
| `archive/branches/2026-12-02/preserve/local-2026-11-10` | `5e6abf3327b56f8902d25fcb0f2a263339d00bf8` | same | Unchanged |
| `archive/branches/2026-12-02/preserved/installed-baseline-2026-11-09` | `5e6abf3327b56f8902d25fcb0f2a263339d00bf8` | same | Unchanged |
| `archive/branches/2026-12-02/plan/c02-divergence-record-2026-11-24` | `090f158d1abf79eef4c06caf0fd67f09074649dd` | same | Unchanged |
| `archive/branches/2026-12-02/canon/curation-tranche-1-2026-11-26` | `4b8db7c5aed592af3a1b831ccd8d9663c4b84d64` | same | Unchanged |
| `archive/branches/2026-12-02/canon/tranche-2-2026-11-27` | `9c8571342e679c1aa19f82b26ab0ff68e25610f9` | same | Unchanged |
| `archive/branches/2026-12-02/candidate/contributor-corpus-2026-11-26` | `5bb1c457dc9f21c61b5f231f6b3437946b4b3297` | same | Unchanged |

Discrepancy vs the 11 December record — listed, not silently "fixed":
GK `main` advanced **after** that pass (06:15Z on 11 Dec → pushed
12:06Z on 11 Dec) by three commits on top of
`3c4e54622fd050246b23f850271dfe2010cabcb4`:
`382e9986681a334750ab3d465c84a34f6cf27797` (Revival lessons 1-2),
`aa746a9946b6726d4d0e73879618f83f7c186bf6` (Revival lessons 3-5),
`f93e696384cdb27500dc85a3ace715532390cd5c` (Revival README / index).
`git diff 3c4e546..main` touches only `_index.json` and
`learn/revival/*` (7 files); it touches **none** of the tracked C02
files (`EDITION_PLAN.md`, the two standards specs, the GIF,
`README.md`, `VERSION`) and none of the three held specs. No other
drift: the proposal chain is still unmerged (below) and there is still
no common ancestor with the local line.

### S1 — recorded SHAs re-confirmed

- Local tip at divergence:
  `5e6abf3327b56f8902d25fcb0f2a263339d00bf8` — unchanged.
- Fetched upstream tip:
  `c69c46c5491cddf186b8fe4519fdfe447bee4568` — unchanged; still the
  merge base of both `1b19557` and
  `5ef7c6b09bae522000424a12457ae42ae50e1e7a` with `main`.
- GK `main`: was `3c4e546…` on 11 Dec; is now
  `f93e696384cdb27500dc85a3ace715532390cd5c` (local = remote,
  2026-12-12T02:00:22Z). `3c4e546` is an ancestor of current `main`.
- Proposal `1b19557` → archived tip
  `5ef7c6b09bae522000424a12457ae42ae50e1e7a`
  ("Record Core knowledge candidate and source evidence", via
  `c3d69e2`); recovery
  `f45573ca4f36b9b4c2efbd2eadd52db3ff85c114` — both unchanged.
  `1b19557` is still an ancestor of `5ef7c6b`; `5ef7c6b` is still
  **not** an ancestor of `main`; `merge-base main
  preserve/canon-local-main-2026-11-24` still exits 1 (no merge base).

### S2 — untracked inventory / checksums re-hashed

Recovery blobs in `f45573c…` unchanged (`EDITION_PLAN.md`
`fc5eeac3…`, GIF `4924d7e6…`, `COMMUNICATIONS-LOOP-SPEC.md`
`b34c00b6…`, `GRIDCORE-LATTICE-SPEC.md` `2ccd9ea6…`). Current GK
working tree re-hashed read-only on 2026-12-12 — identical to the
11 December values, i.e. no new drift since that pass:
`EDITION_PLAN.md` 1855 bytes,
`856007789418661d665f0b4d57757d624520dfbb81d7fee05934e36a5c9ee089`;
`standards/COMMUNICATIONS-LOOP-SPEC.md` 3567 bytes,
`09997afd99664c54d50e3f3765d625edd807bfd66d2ace7a8892da5668ea1e80`;
`standards/GRIDCORE-LATTICE-SPEC.md` 6084 bytes,
`a0ddb2a7728159cd19d802c9c5a9e83a84304b90e8177d4a6de04e5aaf9db419`;
the GIF remains **absent** from the working tree (preserved in the
recovery commit). The 2026-11-10→current drift is still recorded,
not reconciled.

### S3 — recovery reference and content decisions

All ten tags above are present locally **and** remotely at the same
peeled commits; the recovery reference is therefore still off the
"local branch only" footing. Decisions unchanged: 518 local-only,
1 upstream-only (`VERSION`), 1 differing (`README.md`); holds on
`CONTAINER-STANDARDS` (Tomb), `KNOWLEDGE_LAYERING_AND_CONTRIBUTION_SPEC`
(model/cloud), `SOVEREIGN_HOST_REFERENCE` (wording, at `datasets/`);
"No corpus files approved for a release in this pass." The three
`3c4e546..main` commits touched no held spec, so no hold is loosened.
Selective canon delivery, the 518-path provenance review, and the
K1–K5 gate remain open and are **not claimed** here. S4/S5 follow at
Checkpoint 2.
