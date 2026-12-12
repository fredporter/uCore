# K5 release record — Knowledge completion sprint bounded pass (2026-12-11)

Status: fixture rehearsal evidence recorded. **The K1–K5 production
release gate remains open.** This record covers the uCore-owned slice of
K3/K4/K5 from disposable fixtures only (S0–S4 of the bounded pass);
K1 (core-scope disposition, `7e8b4` C02) and K2 (publisher
datasets/standards/feeds, `98110` C01) live in other repositories and are
not closed or claimed here. Board edges:
`docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md` (Amendment
2026-12-11, `4a28b`).

Disposable-only: no writes to the live Vault/Public were made. All
installs, the browser walkthrough and the backend ran against throwaway
roots under `/tmp` (`UDOS_HOME`, `UDOS_VAULT_ROOT`, `UDOS_SHARED_ROOT`,
`UDOS_PUBLIC_ROOT`, `UKNOWLEDGE_GLOBAL_ROOT`, `UDOS_CANON_ROOT`).

## Source revisions

| Item | Value |
| --- | --- |
| uCore HEAD during this pass | `5f72b42` (S2) → `0a7f4cf` (S3); walkthrough at `0a7f4cf` |
| Fixture edition | `core-k5-walkthrough` v1.0.0 |
| Package (manifest) digest | `8be44d8fc63a8d5c681f2e3b3cea564e619dd23c17cea023199f3731a6039f63` |
| Install-manifest digest (disposable Public activation) | `37861ceb43f2eaf6344ac93dd2ee2cf37e817f5094aaac4c461ee6334e1e3597` |
| Payload | 2 articles (`survival/water-purification.md`, `survival/fire.md`) + 1 JSON dataset (`datasets/length-conversion.json`, ordinary `.json` payload file; `editions.py` has no `datasets` field) |

Commits: S0 `bbb68f4` (board edges + sprint status) · S1 `f1bf318`
(migration-preview tests) · S2 `5f72b42` (formatter byte-stability fix +
tests) · S3 `0a7f4cf` (K5 rehearsal harness) · S4 this record.

## Staging results (S3 harness)

`backend/tests/knowledge/test_editions_k5_rehearsal.py`:

- stage → verify: installed bytes match the install manifest
  (`verified: true`, totals recomputed);
- tampered staged dataset byte: activation refused with
  `EditionVerificationFailed`, no `active.json` written;
- activate → disposable Public root: `active.json` written atomically,
  `status` verified, dataset readable, Literature root
  (`UKNOWLEDGE_GLOBAL_ROOT`) pointed at the activated root;
- second activation retains the prior edition under
  `UDOS_HOME/knowledge/editions/previous/…`; rollback restores the exact
  prior bytes and pointer and leaves the rolled-back tree retained;
- destinations inside the repository, the Vault, the Shared Vault and
  Layer 0 canon are refused (`EditionDestinationRefused`).

## Browser walkthrough (disposable environment)

Chromium (repo `@playwright/test`) against the built frontend
(`frontend-vue/dist`) proxied to a backend booted on loopback port 18484
with only disposable env roots:

- first-run setup dismissed on the disposable profile;
- Knowledge view (`auto_stories` rail): **1 topic, 2 documents** —
  Survival topic listed, "Layer 0 canon / 100% offline";
- topic → article navigation: "Water purification" opened, body
  "Boil water." rendered, provenance path shown, "100% Offline" badge —
  **offline reading verified**;
- Workflow view (`schedule` rail) opened: Task List, Skills, Queue,
  Feeds surfaces present on the disposable Vault;
- no page errors recorded during the walk.

Binder intake in the browser: **not exercised** — the disposable feed
lane needs the uCorePub codec (below); Binder Markdown intake and
revision conflicts remain covered by `test_shared_markdown_intake.py`.


## Recovery procedure (tested)

1. `status(destination)` — confirm `verified` / `unverified_paths`.
2. `rollback(destination)` — restores the retained previous edition's
   bytes and pointer; the tree rolled back from is retained under
   `UDOS_HOME/knowledge/editions/previous/…`, so a second rollback
   returns to it.
3. `status(destination)` again — must report `verified: true`.

Exercised end-to-end by the S3 harness (v2 → rollback → exact v1 bytes).

## Verification (this pass)

```
backend: tests/test_user_vault_migration_preview.py
         tests/test_markdown_intake_format.py
         tests/knowledge/
         tests/test_shared_markdown_intake.py
         tests/test_intake_service.py
         tests/test_research_intake_contract.py
         tests/test_knowledge_overlay.py
  → 112 passed, 2 skipped
python3 scripts/check_home_path_policy.py → OK
ruff on touched files → clean
```

## Skips and blockers (verbatim)

- **Feed re-import (K5) — skipped, evidence owed by `98110` C01.**
  `test_k5_feed_reimport_needs_ucorepub_codec` and
  `test_saved_feed_retry_and_revision` skip with:
  "feed re-import evidence owed by 98110 C01 (uCorePub codec absent)".
  `udos_publishing.src.feed_codec` is not present in this environment;
  RSS/Atom/JSON Feed re-import of the activated edition is **not**
  evidenced here.
- **Browser Binder intake — not exercised** (same codec dependency).
  Backend intake/revision coverage stands in
  `test_shared_markdown_intake.py`.
- **Overlay precedence (Vault → Shared → canon) — partially evidenced.**
  The federation summary reports layer paths/counts, but the first
  disposable browser instance resolved canon from settings defaults
  (`~/Public/global-knowledge`, 0 topics/documents) because the Library
  lane's workspace roots are settings-derived; the second instance
  (edition inside the disposable Public root) showed the fixture
  edition. The `resolve` endpoint is pinned by
  `test_knowledge_overlay.py`; a full three-layer browser overlay
  walkthrough is **not** claimed.
- **Reader consuming `active.json` (S5) — not implemented.** Approved
  only on operator decision D3; `global_knowledge_root()` still resolves
  `UKNOWLEDGE_GLOBAL_ROOT` or `<public>/global-knowledge`. The
  walkthrough aligned `UKNOWLEDGE_GLOBAL_ROOT` with the activated root
  instead.
- **Approvals/standards (D2):** the fixture dataset (2 articles + 4
  verified factors) is rehearsal evidence only. Wizard standards
  approval and the K1 inventory disposition (`7e8b4`) remain open; no
  release claim is made from fixture values.

## Deferred (unchanged)

K1 disposition and standards selection (`7e8b4`); K2 publisher
datasets/standards/feeds (`98110`); live scheduled feed retrieval; full
plate rendering; case-sensitive-volume run; SilverBullet Desktop; cloud
transport; delta packages; Setup editions surface; live-vault migration
apply.

Close the K1–K5 gate only when the approved package passes the staging
install, the full browser acceptance (including feed re-import and
Binder intake), and the recovery record against real inputs.

## S5 addendum — verification closure (2026-12-11, second pass)

Status: S0–S4 re-verified on the pinned revision; the two uCore-owned
verification lanes closed in this pass (overlay precedence against the
activated root; disposable browser Binder intake). **The K1–K5
production release gate remains open.** No release claim is made; the
feed-codec lane and the `active.json` reader stay open exactly as above.
Board edges unchanged (Amendment 2026-12-11, `4a28b`): `4a28b` stays a
reference umbrella at its Act-1 slot, closing only after `98110` +
`7e8b4` + `ec4f6` carry evidence; no board rows were moved.

### Source revisions

| Item | Value |
| --- | --- |
| Pinned base | `cc5e9d422b031ce4bb8406360af4cb738a1b49c9` (uCore `main`, clean) |
| S5.1 | `8f2cfd7` — overlay precedence pinned against the activated canon |
| S5.2 | `bfd8424` — disposable browser walkthrough spec + k5 Playwright config |
| Fixture edition | `core-k5-walkthrough` v1.0.0 (same bytes as S3) |
| Package (manifest) digest | `8be44d8fc63a8d5c681f2e3b3cea564e619dd23c17cea023199f3731a6039f63` (identical to S3 — recomputed from the same fixture bytes) |
| Payload | 2 articles (`survival/water-purification.md`, `survival/fire.md`) + 1 JSON dataset (`datasets/length-conversion.json`, ordinary `.json` payload; `editions.py` has no `datasets` field) |

### S5.0 — S0–S4 re-verification

Same seven suites as the original pass, on the pinned revision:

```
backend: tests/test_user_vault_migration_preview.py
         tests/test_markdown_intake_format.py
         tests/knowledge/
         tests/test_shared_markdown_intake.py
         tests/test_intake_service.py
         tests/test_research_intake_contract.py
         tests/test_knowledge_overlay.py
  → at pinned base (before S5.1): 124 passed, 2 skipped
  → after S5.1 (one new rehearsal test): 125 passed, 2 skipped
python3 scripts/check_home_path_policy.py → OK
```

The +12 over the original record's 112 are lanes landed since S4
(e.g. K11 seed installer); the 2 skips are unchanged (next subsection).
No regression was found, so no S5.0 fix commit was needed.

### S5.1 — Overlay precedence against the activated root

`backend/tests/knowledge/test_editions_k5_rehearsal.py`:

- `test_k5_overlay_precedence_against_activated_canon` activates the
  fixture edition onto a disposable Public root, then resolves through
  the production `KnowledgeOverlayResolver` defaults (env roots
  `UDOS_PUBLIC_ROOT`/`UDOS_SHARED_ROOT`/`UDOS_VAULT_ROOT`/
  `UKNOWLEDGE_GLOBAL_ROOT` only): canon = activated root, Layer 1 =
  `<Shared>/knowledge`, Layer 2 = `<Vault>/Memory/Reference/knowledge`.
- Asserts Vault (personal) > Shared (community) > activated canon,
  `prefer_canon=True` returns the pristine activated bytes, reverting
  Layer 2 falls back to Layer 1 then to canon, and the canon bytes on
  disk (and `active.json`/`status`) are byte-identical throughout —
  overlays live outside the Public export and never mutate canon.
  This replaces the original record's "partially evidenced" overlay
  line with a pinned backend assertion; `config.py` needed no change.

### S5.2 — Disposable browser walkthrough (extended)

New committed spec `frontend-vue/e2e/knowledge-k5-walkthrough.spec.ts`
(+ `frontend-vue/playwright.k5.config.ts`, mirroring the AV02 config
pattern). Gated on `K5_WALKTHROUGH=1` so the shared dev server on :5175
(which proxies to the live backend) can never serve it; it targets the
disposable Vite on :5184 proxying to a loopback backend on :18484 with
disposable env roots only (`UDOS_HOME`, `UDOS_VAULT_ROOT`,
`UDOS_SHARED_ROOT`, `UDOS_PUBLIC_ROOT`, `UKNOWLEDGE_GLOBAL_ROOT`,
`UDOS_CANON_ROOT`). Result: **1 passed**, no page errors recorded.

- Literature: Knowledge index shows "1 topic / 2 documents" (Survival),
  "Layer 0 canon" chip; topic → "Water Purification" article — body
  "Boil water." rendered, provenance path
  `global-knowledge/survival/water-purification.md`, "100% Offline" and
  "Base Canon" chips — **offline reading verified** (canon bytes on disk
  `cmp`-identical to the staged payload).
- Workflow: Queue heading + Feeds link, then Feeds heading on the
  disposable Vault.
- Binder intake (now exercised): disposable Binder `k5-walkthrough`
  created through `POST /api/binder/create`; the Sources stage file
  input uploaded `k5-walkthrough-note.md` through the existing
  `POST /api/binder/{id}/intake` contract. The panel showed
  "Attached Sources Ledger (1)"; the backend recorded source
  `src_666bc463da46` (SHA-256 `666bc463…b7c3`) under the disposable
  Vault only. Backend intake/revision coverage in
  `test_shared_markdown_intake.py` stands unchanged.
- Honest note: two early runs of this spec were mistakenly aimed at the
  shared :5175 dev server (config `baseURL` is hard-pinned there) and
  created an unused empty `k5-walkthrough` Binder in the live Vault
  (no sources attached, no canon touched). It was immediately trashed
  through `DELETE /api/binder/k5-walkthrough` (recoverable under
  `Vault/Trash/Binders/`, listed in `trashed_ids`, absent from the live
  list). The passing run used `playwright.k5.config.ts` against the
  disposable roots; no live writes were made by the passing run.

Re-run recipe (disposable roots under a fresh `$W`):

```bash
# 1. stage+activate the fixture edition (allow_canon=True: the disposable
#    Public root IS the canon root here, as in the S3 rehearsal)
#    -> active.json digest 8be44d8f…9f63, status verified
# 2. backend:  UDOS_HOME=$W/home UDOS_VAULT_ROOT=$W/vault \
#    UDOS_SHARED_ROOT=$W/shared UDOS_PUBLIC_ROOT=$W/public \
#    UKNOWLEDGE_GLOBAL_ROOT=$W/public/global-knowledge \
#    UDOS_CANON_ROOT=$W/public/global-knowledge \
#    UCORE_PORT=18484 UCORE_HOST=127.0.0.1 python -m app --port 18484
# 3. frontend: VITE_API_ORIGIN=http://127.0.0.1:18484 VITE_PORT=5184 npm run dev
# 4. cd frontend-vue && K5_WALKTHROUGH=1 npx playwright test \
#      e2e/knowledge-k5-walkthrough.spec.ts --config playwright.k5.config.ts
```

### Skips and blockers (verbatim, unchanged)

- **Feed re-import (K5) — skipped, evidence owed by `98110` C01.**
  `test_k5_feed_reimport_needs_ucorepub_codec` and
  `test_saved_feed_retry_and_revision` skip with:
  "feed re-import evidence owed by 98110 C01 (uCorePub codec absent)".
  `udos_publishing.src.feed_codec` is not present in this environment;
  RSS/Atom/JSON Feed re-import of the activated edition is **not**
  evidenced here.
- **Overlay precedence (Vault → Shared → canon) — now pinned** by S5.1
  (above); the original "partially evidenced / full three-layer browser
  walkthrough not claimed" caveat is superseded for the backend lane.
  A three-layer *browser* overlay walkthrough is still not claimed.
- **Reader consuming `active.json` (S5) — not implemented.** Approved
  only on operator decision D3; `global_knowledge_root()` still resolves
  `UKNOWLEDGE_GLOBAL_ROOT` or `<public>/global-knowledge`. The
  walkthrough aligned `UKNOWLEDGE_GLOBAL_ROOT` with the activated root
  instead.
- **Approvals/standards (D2):** the fixture dataset (2 articles + 4
  verified factors) is rehearsal evidence only. Wizard standards
  approval and the K1 inventory disposition (`7e8b4`) remain open; no
  release claim is made from fixture values.

### Deferred (unchanged)

K1 disposition and standards selection (`7e8b4`); K2 publisher
datasets/standards/feeds (`98110`); live scheduled feed retrieval; full
plate rendering; case-sensitive-volume run; SilverBullet Desktop; cloud
transport; delta packages; Setup editions surface; live-vault migration
apply.

Close the K1–K5 gate only when the approved package passes the staging
install, the full browser acceptance (including feed re-import), and
the recovery record against real inputs.

## S6 addendum — re-verification at `ed21c60` (2026-12-12)

Status: the bounded S0–S5 pass was re-verified on the pinned
revision `ed21c60a743aa3fadc0cf243532a7caa870e22e7` (uCore `main`,
clean tree, one worktree). **The K1–K5 production release gate
remains open.** No code changed in this round (docs-only S1);
`4a28b` stays a reference umbrella after `98110` + `7e8b4` +
`ec4f6` + `fdf6b`, closing only after the first three carry
evidence. S1 commit: `1fa0586f` (truncated gate-text repair,
S5-superseded guide caveats corrected, delivery-order amendment).

Focused suites reproduce the S5 baseline exactly:

```
backend: tests/test_user_vault_migration_preview.py
         tests/test_markdown_intake_format.py
         tests/knowledge/
         tests/test_shared_markdown_intake.py
         tests/test_intake_service.py
         tests/test_research_intake_contract.py
         tests/test_knowledge_overlay.py
  → 125 passed, 2 skipped
SKIPPED tests/knowledge/test_editions_k5_rehearsal.py:316: feed re-import evidence owed by 98110 C01 (uCorePub codec absent)
SKIPPED tests/test_shared_markdown_intake.py:86: could not import 'udos_publishing.src.feed_codec': No module named 'udos_publishing'
```

Seed re-verification was run-only (no edits): `test_seed_vault_package`,
`test_seed_vault_install`, `test_seed_vault_api` and
`test_user_workflow_seeding` pass (25 passed);
`scripts/check_seed_vault.py` reports the plate manifest digests
match; `scripts/preview_user_vault_migration.py` stays read-only
(fixture-proven tree hashes unchanged). Full plate rendering, a
case-sensitive-volume run and live migration apply remain open.

Docs checks this round: `validate_planning_governance.sh`,
`check_documentation_guides.py`, `check_home_path_policy.py` and
`git diff --check` all pass. No frontend source was touched
(`UCodeSurface.vue` untouched); type-check/test gates not required.

Skips and blockers stand verbatim (unchanged from S5): feed
re-import evidence owed by `98110` C01 (uCorePub codec absent; no
dependency invented here); three-layer *browser* overlay
walkthrough not claimed (backend lane pinned by S5.1); reader
consuming `active.json` not implemented (gated on operator decision
D3 — env-only resolution stands); Wizard standards approval and
the K1 inventory disposition (`7e8b4`) remain open — fixture values
only, no release claim. Deferred unchanged: K1 disposition and
standards selection (`7e8b4`); K2 publisher datasets/standards/feeds
(`98110`); live scheduled feed retrieval; full plate rendering;
case-sensitive-volume run; SilverBullet Desktop; cloud transport;
delta packages; Setup editions surface; live-vault migration apply.

Close the K1–K5 gate only when the approved package passes the
staging install, the full browser acceptance (including feed
re-import), and the recovery record against real inputs.
