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
