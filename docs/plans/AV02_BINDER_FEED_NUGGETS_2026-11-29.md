# AV-02 · Binder editions, Feed and Nuggets — round record

29 November 2026 · Cline round (card 69a7d)

Acceptance contract: [Vault preservation and platform sync sprint](VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md),
SHA-256 `bd7dede0f625b6c39befa805783eb8abe81d75e04e42a8828f4926ad860b3c17`.
Launch brief: `CLINE-SPRINT-2026-11-29.txt` (AV-02 follows the merged AV-01 round).

## Base state

| Item | Value |
| --- | --- |
| Branch | `sprint/av-02-reference-pins` (local only, no push, no merge) |
| Round base | **`65c551d`** — local `main` tip, "chore: tidy uCore imports and record the uFlow inbox sprint". The branch was cut while inspecting `b6705df` and the operator re-pointed it to `65c551d` before Act; that is the base recorded for this round. |
| Remote | `origin/main` is older at `82d9937`, so no newer upstream exists to re-sync |
| Re-read after the correction | `backend/app/api/feed_api.py`, `backend/app/clipboard/clipboard_buffer.py`, `backend/app/menu/snacks/clipboard_snack.py`, `backend/app/menu/unified_menu_simple.py`, `backend/app/services/ollama_library_feed.py`. The `b6705df..65c551d` diff in these five files is import ordering and one blank line only; it adds no tests and touches no AV-02 surface. |
| Working tree at start | clean |
| Baseline suite | **1042 collected (1041 passed, 1 skipped)** at `65c551d`, measured in a detached worktree at that commit with the same interpreter and the virtualenv's `bin` on `PATH`. The operator expected about 1043; this checkout collects 1042 at `65c551d`, and the delta below is measured on this tree so it is unaffected. |
| Scope discipline | Only AV-02 paths are committed. If the board re-syncs this worktree to a newer `main` mid-round, stop and report rather than committing the synced files as AV-02 work. |

## Delivered contracts

- **Reference pin** (`services/reference_pins.py`): one exact revision per artifact —
  source bytes, normalized Markdown, edition output, Nugget extract or publication — with
  a fixed field projection, a canonical `pin_digest` over the sorted set, head-reusing
  capture and fail-closed resolution (`pinned`, `revised`, `unavailable`).
- **Edition manifest v2** (`flow/binder_engine.py`): additive `source_pins`, `output_pins`,
  `recipe`, `pin_digest`, `pin_summary`, `pins_complete`, `draft_sha256`, `output_sha256`
  and `schema_version`. Every attached source is committed at accept time; a missing or
  post-intake-changed source refuses the accept. Edition numbers come from the highest
  existing edition, and an unchanged draft plus unchanged sources reuses the accepted
  edition instead of minting a duplicate.
- **Publication** (`flow/binder_engine.py`): verifies the accepted manifest and the edition
  bytes, refuses an edited pin set or unverifiable history, exports each edition into
  `editions/<binder>/edition-<n>/` with its own receipt, keeps a binder-root pointer page,
  and records `edition_pin`, `edition_source_id`, `source_pins_digest`, output and Markdown
  digest and the previous receipt. Legacy manifests without pins still export and report
  `pin_state: unavailable` instead of being rewritten.
- **Nugget citation** (`skills/builtin/skill_nuggets_and_spool.py`): a file cites a bounded
  byte span (offset, length, digest, text), a folder cites a canonical inventory digest.
  Both are verified against the stored payload. An unciteable source refuses with
  `reason: citation_unavailable` and writes no Nugget. `nugget_list` reports
  `pinned`/`citation_revision` and accepts an optional `pinned_only` filter.
- **Reference catalogue** (`services/reference_catalogue.py`): rebuildable FTS5 index at
  `$UDOS_HOME/indices/references.db` projected from Vault history commits, accepted edition
  manifests, Nugget citations, publication receipts and verified SPOOL packages. Scope,
  kind and Binder filters apply before listing; `resolve_reference` verifies the named
  revision (or package) and never substitutes a current file.

## Changed paths

```
backend/app/services/reference_pins.py                      new
backend/app/services/reference_catalogue.py                 new
backend/app/flow/binder_engine.py                           accept, publish, manifest helpers
backend/app/skills/builtin/skill_nuggets_and_spool.py       nugget citation + list filter
backend/app/api/library.py                                  read-only reference routes
backend/tests/test_reference_pins.py                        new  16 tests
backend/tests/test_binder_edition_pins.py                   new   8 tests
backend/tests/test_publication_preservation.py              new   8 tests
backend/tests/test_nugget_citation.py                       new   6 tests
backend/tests/test_reference_catalogue.py                   new   8 tests
backend/tests/test_baby_shark_reproduction.py               new   5 tests
backend/tests/test_api_library_references.py                 new   4 tests
backend/tests/baby_shark_fixture.py                         new  (test support)
backend/tests/fixtures/baby_shark/**                        new  (derived fixtures + goldens)
backend/tests/test_binder_engine.py                         inject a disposable history store
backend/tests/test_notebook_milestone_p4.py                 inject a disposable history store
backend/tests/test_legacy_spool_cleanup.py                  inject a citation store
scripts/verify_reference_routes.sh                          live HTTP proof (free port only)
docs/FEED_SYSTEM_SPEC.md                                    Nugget definition, rebuild, pins
docs/plans/AV02_BINDER_FEED_NUGGETS_2026-11-29.md           this record
```

## Baby Shark reproduction (derived fixtures)

`backend/tests/fixtures/baby_shark/MANIFEST.json` states explicitly that these are **derived
fixtures, not recovered records**; no authoritative archive exists in the repository, the
workspace, `~/Code/ARCHIVED`, `~/Code/Depot` or the Inbox `uCore archive prototype` folder
(that prototype holds behaviour scripts only). The manifest records the mechanics and the
SHA-256 of every file, and `expected.json` holds the goldens.

| Figure | v1 | v2 (revised) |
| --- | --- | --- |
| Tickets | 12 (11 matched, 1 outside every window) | 15 (14 matched, 1 outside) |
| Tickets per window | W1 4, W2 4, W3 3 | W1 6, W2 4, W3 4 |
| Resolved / open | 9 / 3 | 11 / 4 |
| Matched spend windows | W1, W2, W3 | W1, W2, W3 |
| Spend / conversions | $4,000.00 / 256 | $4,300.00 / 270 |
| eCPA (half-up cents) | $15.63 | $15.93 |
| 75% plan | $4,500.00, 300 conversions, plan eCPA $15.00, ceiling $16.00 | same plan |
| Spend attainment | 88.89% of plan | 95.56% of plan |

The edition text in each fixture carries these figures; tests assert the derivation, the
goldens and the archived text agree.

## Verification

| Check | Scope | Result |
| --- | --- | --- |
| Focused AV-02 suites | reference pins, edition pins, publication, nugget citation, catalogue, Baby Shark, reference routes | **59 passed** (16/8/8/6/8/5/8) |
| Targeted regressions | Binder engine/API, notebook lifecycle, publish, vault history, SPOOL, preservation gate, storage admission, legacy cleanup, spool prune, feed store/uFlow/rules, library index, dispatch feed | **133 passed** |
| Earlier targeted pass | binder + vault + spool + preservation + admission + feed (mid-round) | **68 passed** |
| Full backend suite | `pytest -q backend/tests` in foreground chunks (dirs, `test_[a-c]`, `[d-i]`, `[j-p]`, `[q-s]`, `t`, `u`, `v`, `w`/workflow) | **1100 passed, 1 skipped** (1101 collected) |
| Delta vs baseline | 1101 − 1042 | **+59**, exactly the new tests; no regressions |
| Ruff | every changed file | clean; the 52 repo-wide errors remain in untouched files |
| Path policy | `python3 scripts/check_home_path_policy.py` before each commit | OK |
| Whitespace | `git diff --check` | clean |

Full-suite chunk counts on this branch: 38 (dirs) + 312 + 205 + 172 + 201 + 56 + 105 + 12
(uknowledge) = 1101. The same chunks at `65c551d` give 38 + 291 + 205 + 158 + 177 (176 + 1
skipped) + 43 + 25 + 62 + 43 = **1042**; the branch differs only in the new files (`[a-c]`
+21, `[j-p]` +14, `[q-s]` +24), which is the +59 above.

Two measurement notes so the numbers are reproducible:

- In a bare detached worktree the four `test_skill_lint_fix.py` tests fail with
  `FileNotFoundError: 'ruff'` because that skill shells out to a bare `ruff` command. With
  the virtualenv's `bin` on `PATH` (how this round ran, via `./.venv/bin/python`) they pass;
  the baseline figure above is the `PATH`-correct one.
- `test_uknowledge_search_integration.py` mixes fast and host-dependent tests. Eleven of its
  twelve pass in well under a second each; `test_knowledge_index_rebuild_endpoint` rebuilds
  through the real `build_index` (settings are bound at import, so its fixture cannot redirect
  the vault paths) and can exceed the command limit on this host. It passed in this round's
  earlier full-file run (12 passed in 25.19 s), the file is identical at `65c551d` and on this
  branch, and no AV-02 code is on that path.

## Byte accounting (derived fixtures, disposable store)

Capturing both fixture versions (3 sources × 2 revisions = 6 payloads):

| Measure | Bytes |
| --- | --- |
| Original payload bytes | 3,957 |
| Stored payload bytes (zlib, only where it saves) | 1,176 |
| Unique payload bytes added | 993 (the unchanged `plan.json` was reused) |
| Commit JSON (6 commits) | 2,733 |
| Whole history tree (objects, commits, refs, receipts, dedup) | 9,633 |

Catalogue for a v1 Binder with 3 sources, one edition and one publication: **16 rows**
(12 `binder_source`, 3 `edition_output`, 1 `publication`), **16 verified**, `references.db`
**65,536 bytes**. No corpus copy: the catalogue stores references and bounded extracts.

## Example receipts

Accepted edition (trimmed):

```json
{
  "schema": "ucore.binder.edition/2",
  "edition": 1,
  "sha256": "686d2433d0d3b34c018ee27186194dde99fd2636e6838142c2b64222437b722b",
  "source_pins": [
    {"kind": "binder_source", "reference_id": "binder_source:baby-shark:src_tickets",
     "source_id": "tickets-<digest>", "revision": "<uuid7>", "payload_sha256": "<sha256>"}
  ],
  "output_pins": [
    {"kind": "edition_output", "reference_id": "edition_output:baby-shark:1",
     "revision": "<uuid7>"}
  ],
  "pin_digest": "<sha256 of the sorted pin set>",
  "pins_complete": true
}
```

Publication receipt (trimmed):

```json
{
  "schema": "ucore.binder.publication/1",
  "receipt_id": "<sha256>",
  "edition": 1,
  "edition_sha256": "686d2433...",
  "edition_pin": "<uuid7>",
  "edition_source_id": "editions-<digest>",
  "source_pins_digest": "<sha256>",
  "pin_state": "pinned",
  "output_sha256": "<sha256 of index.html>",
  "markdown_sha256": "<sha256>",
  "output_path": ".../editions/baby-shark/edition-1/index.html",
  "previous_receipt_id": ""
}
```

Nugget citation (trimmed):

```json
{
  "schema": "ucore.citation/1",
  "reference_id": "nugget:baby-shark-tickets:1.0.0",
  "revision": "<uuid7>",
  "payload_sha256": "<sha256>",
  "extract": {"kind": "bytes", "byte_offset": 0, "byte_length": 34, "sha256": "<sha256>"}
}
```

Reference routes (read-only):

```
POST /api/library/references/rebuild            → catalogue counts, db path and size
GET  /api/library/references/search?q=&kind=&binder=&scope=&limit=
GET  /api/library/references/resolve?id=        → pinned / revised / unavailable / missing
```

## Live HTTP proof (acceptance gate)

The two reference routes are acceptance-required because the operator checks the result in
the running webapp. They are registered by `register_library_routes` (called from
`api/routes.py`) and their handlers run the file and SQLite work through
`asyncio.to_thread`, so a surface stays responsive while the catalogue is replaced.

`scripts/verify_reference_routes.sh [port]` reproduces this proof: it seeds a Binder,
accepts and publishes an edition through the owning services, then starts the real backend
on a free port with disposable `UDOS_HOME`, `UDOS_VAULT_ROOT`, `UDOS_SHARED_ROOT` and
`UDOS_PUBLIC_ROOT`. It refuses to start if the port is already listening, so it can never
attach to the operator's harness.

Measured transcript (disposable root, port 8486, real `python -m app`):

```
health: 200
rebuild=200
search=200
filtered=200
resolve=200
rebuild: {"entries": 12, "kinds": {"binder_source": 8, "edition_output": 3, "publication": 1},
          "states": {"pinned": 12}, "db_bytes": 53248}
search: 12 results; first: binder_source:baby-shark:src_spend | pinned
filtered: 3 of kind edition_output
resolve: binder_source:baby-shark:src_spend -> pinned verified: True
```

**Action for the harness:** the backend already listening on `127.0.0.1:8485` (PID 66124 at
22:16) answers `/api/health` with 200 but answers both reference routes with **404**, so it
was started before these routes existed. It needs restarting against this branch; I did not
touch that process or the two `--port 8484 --auto-start` daemons. The frontend was not run
or built from this worktree (its `vite.config.ts` resolves `CODE_ROOT` to the worktree parent
and looks for `packages/gridcore` there).

## Remaining gaps

- No USX panel consumes the reference routes yet; the backend contract and the read-only
  routes are in place, which is what this round gates on.
- `POST /api/binder/<id>/intake` still mints a hash-derived `doc_id`, so a revised source
  arrives as a new source unless a caller supplies a stable id. Pins handle either case, but
  the API does not refresh `sources.json` for a reused `doc_id` (a connector concern for
  AV-03).
- `nugget_redeploy` remains a commentary writer; it is not a removal path and was out of
  scope.
- Pre-AV-02 edition manifests report `pins_complete: false` and `pin_state: unavailable`;
  they are not rewritten (deliberate, to preserve what was actually accepted).
- Catalogue package indexing covers the commits and digests a verified SPOOL manifest
  lists; it does not re-derive incremental base requirements beyond that.
- `65c551d` is the recorded round base and is not this round's work; the branch also sits
  ahead of `origin/main` (`82d9937`), so nothing here depends on an unpushed upstream.

## Rollback

`git reset --hard 65c551d` on the sprint branch (or delete `sprint/av-02-reference-pins`)
removes the round without touching `main`. Nothing was pushed or merged. All verification ran
against disposable `UDOS_HOME`/`UDOS_VAULT_ROOT`/`UDOS_PUBLIC_ROOT` under pytest `tmp_path`;
no writes reached `~/Vault`, `~/Public/editions` or `$UDOS_HOME/indices`. One empty
`$UDOS_HOME/runtime/vault-history-staging` directory created by a pre-fix test run at 21:52
was removed with `rmdir`; the test fixtures now inject a disposable store. The full-suite run
also rendered `plates/.rendered/` into the checkout (the same class of side effect AV-01
recorded); it was never staged and was removed, leaving a clean tree. Verified absent
afterwards: `~/Public/editions`, `~/Vault/Memory/Archive/History` and
`$UDOS_HOME/indices/references.db`.

## Next verified step

Review this round, then start AV-03 (platform connector contract in the owning repos) once
approved. AV-01 storage admission and this round's pins and catalogue are the contracts those
connectors should reuse.
