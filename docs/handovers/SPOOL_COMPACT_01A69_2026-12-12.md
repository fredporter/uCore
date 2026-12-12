# 01a69 — Spool compact/detangle/archive maintenance (spool_compact hardening)

Card `01a69` · 2026-12-12 · pinned base `263d7edb5f753ca32f5d44fb6ff9fc06f94a6870`.
Bounded verification/gap-closure pass over the already-shipped `spool_compact`
capability (house precedent: stays-physical-Act-25, reclassified semantically
as a Waves-maintenance/archive verification pass, parallel-safe with Act 24
and Act 26). Local commits only; final closure standard remains the board
operator's.

## What was already on `main`

`backend/app/services/spool_compact.py` (`plan`/`apply`/`detangle`, essence =
sha256 of component id/type/version + event + salvaged + lessons + schema),
manifest + receipt (schema `ucore.spool.compact/1`) under
`$UDOS_HOME/flow/archive/spool-compact-<run>/`, index at
`$UDOS_HOME/spool/index.json`; the `spool_compact` skill registered in
`backend/app/skills/catalogue.json` and published in
`config/app-catalogue.json` (`skill-spool_compact`); scheduled daily at
04:45 in `maintenance_scheduler.DEFAULT_JOBS` beside `flow_dedupe` 04:40,
authorized, with the authorized/scheduler-bound sets pinned by
`test_maintenance_scheduler.py` and `test_skill_registry_discovery_policy.py`.

## Gaps closed in this round

- **CP1 (`6bbb0bd`) S1 fixture tests first** — `backend/tests/test_spool_compact.py`:
  equal-timestamp determinism, index union across runs, superseded-archive
  detangle, hash+archive-path-per-removal, CLI `--check` no-write, CLI
  `--apply` manifest/receipt/index. Five failed on the pinned code; seven
  existing stayed green.
- **CP2 (`e3221a7`) S2 service hardening** — `plan()` keeper order is now
  `(timestamp, filename)` (equal timestamps deterministic, `flow_prune`
  precedent); `apply()` unions `superseded`/`archives[]` into the index
  instead of overwriting, carries `archive_path` + `sha256` on every manifest
  entry, receipt entry and index record (legacy `archive` filename kept;
  entry-level fields name the most recent removal), hashes each duplicate
  **before** `shutil.move` and verifies after, refuses a corrupt index before
  moving anything, and derives `component` from the record content (ids
  containing `_` no longer truncate). `detangle()` now also reports
  `missing_archives` (superseded file gone from its run archive) and
  `index_error`. Docstring carries the `Removal:` line and the retention
  note below. `flow_prune`/`activity_prune` untouched.
- **CP2 S3 CLI** — new `scripts/spool_compact.py` mirroring
  `scripts/flow_prune.py`: `--check` (default; `plan()` + `detangle()`
  report, writes nothing), `--apply`, `--json`, owner/lifecycle and removal
  docstring. Skill params unchanged (`apply:false` ≡ `plan()`).
- **S4 registration/schedule verification (read-only)** — catalogue,
  app-catalogue and `DEFAULT_JOBS` still agree; `check_app_catalogue.py` and
  `check_home_path_policy.py` exit 0; authorized-set tests green. The
  legacy `backend/snackmachine/scheduler.py` 6-job list is untouched (D5);
  canonical docs already name `spool_compact 04:45`
  (`CRONOVA_MILESTONE4A_SHADOW_2026-12-01.md`).
- **S5+S6 docs** — this handover and the delivery-order amendment below.

Explicitly not touched: `skill_nuggets_and_spool.py` (`spool_prune`/
`spool_archive`), `spool_package.py`, the snackmachine scheduler, frontend.

## Retention & removal (owner: uCore Engineering)

Owning repository: **uCore** (`~/Code/uCore`). Retention: `spool-compact-*`
archive directories under `$UDOS_HOME/flow/archive/` are **never
auto-deleted** by this service (in this pass — expiry needs a
storage-admission review); they stay inspectable until the operator deletes
them. Removal procedure, in order:

1. Delete `backend/app/services/spool_compact.py`, `scripts/spool_compact.py`
   and `backend/tests/test_spool_compact.py`.
2. Delete `backend/app/skills/builtin/spool_compact.py` and its
   `backend/app/skills/catalogue.json` entry; delete the
   `config/app-catalogue.json` `skill-spool_compact` entry.
3. Remove the `spool_compact` `DEFAULT_JOBS` entry from
   `backend/app/services/maintenance_scheduler.py` and its pins in
   `test_maintenance_scheduler.py` / `test_skill_registry_discovery_policy.py`.
4. Delete `$UDOS_HOME/spool/index.json` and any
   `$UDOS_HOME/flow/archive/spool-compact-*` directories. Nothing is
   auto-deleted at any step.

## Deferred (explicitly not this card)

Live run against the real `$UDOS_HOME/logs` (wants a disposable copy +
operator go); auto-purge/retention expiry for `spool-compact-*` archives;
migrating `spool_list`/`spool_unfurl` onto the index as a resolver (D1:
record-only kept); retiring/updating the legacy snackmachine 6-job
scheduler (D5); AV-04 itself.

## Board placement (record edges only; no rows moved)

`01a69` keeps its physical Act-25 row, reclassified semantically as a
Waves-maintenance/archive verification pass, parallel-safe. Edges:
**After `791b3`** Act 13 durable uFlow runs (hard-before any *unattended
scheduled* claim; disposition-only, satisfied-by-code); **After `94e2c`**
Plan 1 Cronova cutover (soft/sequence — the daily-schedule semantics this
job lives under; window cleared 2026-12-07, act 2026-12-08); **`a7e78`
AV-04 After `01a69`** (soft — governed recurring archive sync consumes the
Gate A/B schedules and the receipt/index evidence hardened here; operator
to confirm on the board). No edge either way to `55528` AV-03, `4f52c` F06
(Act 26), `c66c3`, Bangle phases, or E1/E2. The delivery-order sprint-
narrative line naming `01a69` as a reference is flipped by the amendment
to point at this card.

## Verification (this round)

```
cd backend && .venv/bin/python -m pytest tests/test_spool_compact.py tests/test_skill_spool_prune.py tests/test_maintenance_scheduler.py tests/test_maintenance_shadow.py tests/test_skill_registry_discovery_policy.py -q   # 71 passed
cd backend && .venv/bin/python -m pytest tests/test_spool_package.py -q   # green (untouched)
python3 scripts/spool_compact.py --check          # exit 0, writes nothing (fixture UDOS_HOME)
python3 scripts/spool_compact.py --check --json
UDOS_HOME=<fixture> python3 scripts/spool_compact.py --apply   # manifest+receipt+index
python3 scripts/check_app_catalogue.py            # exit 0
python3 scripts/check_home_path_policy.py         # exit 0
git diff --check && git status
```
