# Approvals surface

Status: **A1 delivered**, 30 November 2026. Owner: uCore Engineering tooling.
Lifecycle: the read-only ledger and its tab; later milestones add previews,
annotations and acceptance. Removal: delete `services/round_state.py`,
`api/approvals.py`, the Engineering tab entry and this document.

## Why it exists

A Cline card is a claim ("in review", "in progress"). The work is real only when
its patches are in main, and a replayed round carries different commit hashes.
Comparing card state with object identity therefore misses the exact case that
matters: work that landed without an acceptance decision.

The ledger compares with `git cherry` patch equivalence, reports foreign paths
and base drift, and never writes.

## What A1 provides

| Piece | Contract |
| --- | --- |
| `backend/app/services/round_state.py` | Bounded, read-only facts per live card: branch, commits, applied/pending patches, main ahead, dirty paths, foreign paths, flags |
| `GET /api/approvals` | Authenticated local profile; `review` and `in_progress` by default; `?columns=review,in_progress,backlog` to include quiet rows |
| Engineering → **Approvals** | The queue with git facts, flags and an **Open board** link-out; no approve, reconcile or annotate yet |

Flags:

- `landed_while_in_review` — every patch is in main while the card still asks for review;
- `foreign_paths` — dirty paths the round did not create (for example a board re-sync);
- `main_ahead` — main has commits the card branch does not;
- `no_worktree` — the card has no code on disk.

## Decisions already taken

| Question | Decision |
| --- | --- |
| Who may approve | Owner / Wizard only, with an explicit confirm header (A4) |
| Preview strategy | Fix the worktree Vite defect and prefer the real worktree build; fall back to main-frontend + card-backend only when necessary |
| Annotation delivery | Session first, then queue for the next start if no session is live |
| Board in uCore | Link-out only until framing and CSP are proven stable |

## Next milestones

| # | Deliverable |
| --- | --- |
| A2 | `preview_registry`: start/stop a preview per card, thumbnail, Open in browser |
| A3 | Annotation canvas → `POST /api/approvals/{card}/annotate` → session input + receipt |
| A4 | `approve` / `reconcile` / `park` through `round_accept`, grant-gated, with a `ucore.round.receipt/1` |
| A5 | Contradiction notifications on the System surface with deep links |
| A6 | Optional board tab once framing is verified |

## Verification

`backend/tests/test_approvals.py` (six tests) covers replayed-commit equivalence,
partial replay, foreign paths, a missing worktree, the backlog default and route
registration. `ApprovalsPanel.test.ts` covers the landed card, the error state
and the empty state.

Live check: the route reported three live cards and flagged `69a7d` as
`landed` with `landed_while_in_review` and `main_ahead` — the contradiction that
prompted this work.
