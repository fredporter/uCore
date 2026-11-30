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
| Engineering → **Approvals** | The queue with git facts, flags, previews, annotations and the settle actions (approve / reconcile / park) |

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

## Previews (A2)

`services/preview_registry.py` starts up to two loopback processes per card on
demand:

| Process | Purpose |
| --- | --- |
| the card's backend | `python -m app --port 54xx` for a uDOS-shaped repo, `python -m uvicorn app.main:app` for a FastAPI app, run from the worktree with a disposable `UDOS_HOME` under `$UDOS_HOME/runtime/previews/<card>/` |
| `scripts/preview_server.py --port 53xx` | serves the frontend and proxies `/api/*` to that backend |

`data/` and `identity/` (about 1 MB) are copied from the live home on first
start so the preview boots as the current profile without touching live state.
Ports come from reserved ranges (53xx previews, 54xx backends), the registry is
`$UDOS_HOME/runtime/previews/registry.json`, and `stop` only signals processes
whose command line still matches the recorded port.

Not every card is a uCore clone, so discovery is explicit rather than assumed:

| Surface | Detected as | Strategy |
| --- | --- | --- |
| Vite app in the worktree (`frontend-vue`, `groovebox-vue`, `frontend`, `web`, `ui`) | `index.html` + `vite.config.*` | `worktree-build`: built into the preview runtime (`vite build --outDir <runtime>/dist`), never into the repository |
| Existing build | `frontend-vue/dist`, `dist`, `build`, `app/static`, … | `worktree-static` / `repo-static` with a rebuild warning |
| Bundle demo only (uCode's `packages/viewport-renderer/demo`) | `*/demo/index.html` | `demo-static`, served with `--index demo/index.html` so `../dist/*.js` resolves; no backend |
| Repository app shell | `shell/index.html` or `app-shell/index.html` | `repo-shell`: the repository root is the document root and `shell/index.html` the entry, so the shell reaches `packages/` and `library/` by relative path; dotfiles and `node_modules` are refused |
| Nothing | — | refused with "no web surface in this repository" |

The backend side matches the same reality: `backend/app/__main__.py` or
`app/__main__.py` runs as a module, `app/main.py` containing `FastAPI(` runs under
uvicorn, and a repository with no web backend still previews — `--api` is omitted
and `/api/*` answers 404 with `{"error": "this preview has no card backend"}`.
The interpreter is chosen from the repository's `.venv`, the uCore venv, the
`python3` on `PATH` and the Homebrew pythons, and must be able to import the
framework it is asked to run; the launchd service PATH alone is not trusted.

Fidelity: the card's own build always wins, and the warning says which build is
on screen. A worktree cut before the `vite.config.ts` `CODE_ROOT` fix cannot
build; the preview then falls back to the committed build and says so.

The preview host serves symlinked build outputs. pnpm links
`packages/<pkg>/dist` to the real build, which used to fail the "must stay under
the root" check and fall back to `index.html` — so a demo page fetched its
bundle, received HTML and died with `Unexpected token '<'`. Traversal written as
`..` is still refused; a symlink inside the tree is the repository's own output.

Routes (read requires a local profile; start/stop require Owner or Wizard and
`x-ucore-confirm: yes`):

| Route | Effect |
| --- | --- |
| `GET /api/approvals/previews` | every registered preview with liveness |
| `GET /api/approvals/{card}/preview` | one preview |
| `POST /api/approvals/{card}/preview` | start or reuse |
| `DELETE /api/approvals/{card}/preview` | stop the processes this service started |

## Annotations (A3)

The panel captures the running preview with WebKit (`scripts/capture_preview.mjs`,
1280×800, from the same Playwright install the golden tests use), shows it above a
drawing canvas and a note field, and sends the composite PNG plus the note to
Cline. The capture is written to `$UDOS_HOME/runtime/approvals/<card>/capture.png`;
each annotation becomes `<id>.png` plus a `<id>.json` receipt with
`ucore.approval.annotation/1`.

Delivery is checked before it is claimed. `runtime.sendTaskSessionInput` answers
`ok: true` even for a card with no session of its own — it reports another
session's state — so the service reads `workspace.getState` first and only posts
when `sessions[<card>].state` is `running`. Otherwise the annotation is stored
with `delivery.ok: false`, `reason: "no live card session; queued"`, and the panel
says so. An annotation is input, never approval: it cannot move a card.

Routes (read requires a local profile; capture and annotate also require
`x-ucore-confirm: yes`):

| Route | Effect |
| --- | --- |
| `POST /api/approvals/{card}/capture` | screenshot the running preview into the card's runtime directory |
| `GET /api/approvals/{card}/capture` | the latest capture as PNG, `no-store` |
| `POST /api/approvals/{card}/annotate` | store note + markup + composite, deliver to the session, return the receipt |

## Settling a round (A4)

Three intents, one route, one receipt. Every intent moves the card through
`workspace.saveState` with the revision read at the same moment, so a concurrent
board change is a conflict instead of a silent overwrite.

| Intent | Allowed when | Effect |
| --- | --- | --- |
| `approve` | `review`, every patch in `main`, no live session | card → **Done** |
| `reconcile` | `approve` plus the `landed_while_in_review` contradiction | card → **Done**, receipt records that git landed it first |
| `park` | `review` or `in_progress`, reason of 8+ characters | card → **Backlog** |

A settle never deletes a branch or a worktree — the CLI's `task trash` does, this
does not — and it refuses a card with a running session. Receipts are
`ucore.round.receipt/1` under `$UDOS_HOME/runtime/approvals/<card>/rounds/`, with
the column before and after, the branch, applied and pending patch counts, the
main ref and head, the flags that justified it, the actor, the reason and the new
board revision.

`POST /api/approvals/{card}/round` takes `{"intent": "approve" | "reconcile" |
"park", "reason": "…"}` and requires an Owner or Wizard profile plus
`x-ucore-confirm: yes`.

## Next milestones

| # | Deliverable |
| --- | --- |
| A5 | Contradiction notifications on the System surface with deep links |
| A6 | Optional board tab once framing is verified |

## Verification

`backend/tests/test_approvals.py` (six tests) covers replayed-commit equivalence,
partial replay, foreign paths, a missing worktree, the backlog default and route
registration. `backend/tests/test_previews.py` (twenty tests) covers dist
selection, invalid card ids, idempotent start, refusing to stop processes the
service does not own, liveness, a sibling Vite app that must be built, an existing
backend-served build, a bundle demo page, a repository with no surface, the
uCore-shaped and FastAPI backends, interpreter selection (repository venv, host
fallback, refusal), a static preview with no backend, and the preview host serving
a symlinked bundle. `backend/tests/test_annotations.py` (eight tests) covers
storage and receipt hashes, the delivered message, the queue when no session
exists, the refusal to post without a session, note and image validation, the
shape cap and the capture script invocation. `backend/tests/test_round_accept.py`
(seven tests) covers the move to Done, the landed requirement, the reconcile
contradiction, the live-session refusal, park with its reason, an unknown intent
and a foreign board. `ApprovalsPanel.test.ts` covers the landed card, a running
preview, the capture behind **Annotate**, **Reconcile** posting to the board
runtime, the error state and the empty state.

Live checks: the route reported three live cards and flagged `69a7d` as `landed`
with `landed_while_in_review` and `main_ahead`. A preview started for `69a7d` on
`http://127.0.0.1:5300/` with the card backend on `5400` and reported the
shared-build warning because that worktree predates the `CODE_ROOT` fix.
Capturing it produced a 1280×800 PNG (127 KB); the browser composite with one
drawn region measured 129 KB with a different hash, and the annotation was stored
as queued — the first smoke had reported `ok: true` from another session's state,
which is why the guard exists. Reconciling `69a7d` on 2026-11-30 moved it
`review` → `trash` at board revision 187 with
`20261130T033409-31bdd6aa.json`, kept the branch and worktree, and stopped its
preview.
