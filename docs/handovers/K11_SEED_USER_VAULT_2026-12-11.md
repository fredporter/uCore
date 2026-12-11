# K11 — Distribution-ready seed user vault (card `fb070`)

Date: 2026-12-11 · Owner: uCore Engineering · Board: K11, physical Act-17
row kept as queue truth (edges only, no rows moved).

**K11 is not closed.** This pass ships the bounded first pass only.
Closure waits on `8707b` K10 closing, which waits on `a46e5` K09
(hard-for-closure, currently unsatisfied): no Wizard/canon permission
qualification is claimed. `8707b` K10 is satisfied-by-code for this pass
(the `ucore.curation/1` report schema + classify labels are its content
contract); `ec4f6` K03 soft/satisfied-by-code (editions/overlay contracts
shipped; the seed installs into the user vault only, never canon).

## Placement and edges

Edges recorded in
`docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md` (K11 amendment):
hard After `8707b` K10 (already recorded; satisfied-by-code now, hard for
closure); hard-for-closure After `a46e5` K09 (new, explicit though
transitive via K10 — the K14 treatment); soft After `ec4f6` K03 (new,
satisfied-by-code); soft/satisfied After `7e8b4` C02 and `9a836` N01
(already recorded). Explicitly no edge to `40b08` A03 (Act-18 adjacency);
`90aa6` K12 is a content follower (supplies candidates *into* the K11
package shape later), not a prerequisite. Followers: `2c647` K14
hard-After `fb070` (already recorded; K14 closure still waits on K11
closure + `ec4f6` + `a46e5`); `3f392` K13 no new edge. Operator decisions
D1–D6 adopted as recommended: edges-only at Act-17; seed endpoint
vault-only with reset tasks behind explicit `seed_tasks: true`;
receipt at `$UDOS_HOME/data/seed_install.json`; content stays 2 files;
backend-only pass 1; bounded pass ≠ closure.

## What shipped (bounded first pass)

- **S0 — spike** (recorded here): `PlateMeta`/`load_plate` parse only
  `raw["plate"]` (`plate_refresh/refresh.py:81`), and pydantic already
  ignores the extra `vault_layer`/`structure`/`seed_files` keys inside it —
  so K11's `seed_package:` block goes in as a **top-level sibling** of
  `plate:` with zero renderer risk (verified: `load_plate` still returns
  v3.1.0). `roots=` injection through `resolve_refs`/`stage_*` confirmed
  (the K10 test seam); `stage_validate` already lints
  credential/home-path leaks via `KnowledgeOverlayResolver.lint_preflight`.
  Nothing previously recorded an installed seed's identity in the vault.
- **S1 — Package + manifest builder** (`backend/app/services/seed_vault.py`,
  `plates/vault/user_vault_seed.yaml` v3.1.0,
  `plates/vault/user_vault_seed.manifest.json`,
  `scripts/check_seed_vault.py`): the plate gains the top-level
  `seed_package:` declaration (`ucore-seed-vault/1`,
  `seed_id: vault.user_vault_seed`, `licence: CC0-1.0`, provenance
  `builtin`/`uCore`) and the Sandbox entry page is enriched (first Binder,
  first note, capture-with-citation, where things live); the file list
  stays at 2. `build_package()` stages the files to a temp tree, runs the
  K10 pipeline as `shared`-root refs, and **refuses** unless every item is
  `label == "seed"`, `status == "ok"` and not a duplicate. Installed bytes
  carry licence frontmatter (the staged bytes are the installed bytes).
  The manifest digest covers only the canonical
  `{schema, seed_id, version, licence, files}` core. Gate:
  `check_seed_vault.py` rebuilds and requires the committed manifest to
  digest-match (credential-pattern and unknown-licence fixtures fail by
  name in tests).
- **S2 — Installer core** (`seed_vault.plan_install`/`apply_install`):
  per-file `create | unchanged | upgrade | conflict | foreign`.
  `create` writes fresh files; `upgrade` overwrites only where the
  installed sha still equals the receipt sha (unedited); anything
  differing from the receipt is `conflict` and is **never overwritten**;
  case-variant/symlink/non-file targets are `foreign`. Component-by-
  component case-insensitive walk (the `_preview_legacy_sandbox` pattern,
  generalised past the old immediate-parent-only check). Downgrades and
  foreign-seed receipts are refused by name. Ownership is recorded
  atomically in `$UDOS_HOME/data/seed_install.json` keyed by the resolved
  vault path (D3); a missing/tampered receipt fails safe (differing files
  read as conflicts, no data loss).
- **S3 — Rewire** (`backend/app/api/user_workflow.py`):
  `_seed_plain_user_vault` delegates to `apply_install`, preserving its
  return shape (`vault_path/created_count/created/existing/legacy_review`,
  plus additive `upgraded`/`seed`/`plan`) for the recovery script and the
  demo. The legacy Sandbox-Binder branch is untouched (its pinned tests
  pass unchanged). `POST /api/user/workflow/seed` gains the
  authenticated-non-guest gate (K10 D4 predicates verbatim; no capability
  invented — K09 owns consolidation) and `{"preview": true}` → plan only,
  zero writes.
- **S4 — Task decoupling** (isolated behaviour change): the seed endpoint
  writes vault docs only — the unconditional `_seed_user_tasks`/
  `_seed_workflows` calls (4 technical tasks + Daily Review) are gone.
  `_reset_and_seed_user_workflow(..., seed_tasks=False)` keeps tasks only
  behind explicit `{"seed_tasks": true}` on the reset endpoint (and
  `scripts/flow_prune.py --reset-seed`, which passes it on purpose).
  `_seed_user_tasks` is retained for the disposable demo/`flow_prune`,
  gains an existence guard instead of overwrite, and is documented
  demo/maintainer-only. Existing reset test updated to pass
  `seed_tasks: true` explicitly (the one intentional behaviour change).
- **S5 — Recovery/demo alignment** (zero-touch, verified): scripted
  tmp-vault runs — repair ×2 (second is a no-op: `created_count == 0`,
  receipt written), destroy→restore round trip (`keep.txt` survives) via
  `scripts/user_vault_recovery.py --apply`; `demo_seed_workflow.py`
  imports unchanged (it calls `_seed_user_tasks`/`_seed_user_vault_docs`/
  `_seed_workflows` directly in its disposable root).

## Explicitly not claimed / deferred

K11 closure (waits `8707b` ⇔ `a46e5`); signing (digest-only until the
operator chooses the Ed25519 trust root — K14 D2, inherited); the
shared-workspace seed and optional example packs behind explicit import
(K12 supplies content later); setup/first-run UI wiring or an opt-out
toggle (backend preview/apply is the contract; nothing auto-triggers
seeding today, preserving opt-out by construction); per-file selective
import UI, downgrade path, multi-seed selection; any Layer-0/canon
interplay (`ec4f6` K03 owns editions). Untouched: `UCodeSurface.vue`,
identity, `curation_pipeline.py`, `editions.py`, all frontend,
`_seed_user_vault_docs` legacy lane.

## Verification

Automated: `test_seed_vault_package` (9: determinism, unknown licence,
credential leak, duplicates, path safety, tampered digest, committed
pair), `test_seed_vault_install` (9: fresh+repeat no-op, edited-file
upgrade survival, receipt deletion, case-variant, symlink, downgrade,
foreign receipt, tampered receipt, identical-bytes receipting),
`test_seed_vault_api` (6: guest/unauthenticated/empty-role 403, preview
zero-write, vault-docs-only apply, reset gating both ways, task
existence guard), existing `test_user_workflow_seeding` +
`test_shared_markdown_intake` (plain-lane `created_count == 2`,
`list_binders() == []`, edited README preserved) and K10 suites green.
Gates: `check_seed_vault.py`, home-path policy, app catalogue, whitespace
(see round record). Frontend untouched, so vue-tsc/vitest are not gating
this pass.