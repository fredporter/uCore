# A06 / C04 · Publish reviewed Skills through the registry

Owner: uCore Engineering. Card `1683f` (A06/C04), After `60784` (A05) and `780ec`.
Source plan:
[CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md](../plans/CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md).
Contract: [APP_CATALOGUE_SPEC.md](../APP_CATALOGUE_SPEC.md) § Skill entries; skills
registry `backend/app/skills/catalogue.json` (v2).

Round scope: publish reviewed skill manifests through the existing skills registry
and the A01 app catalogue — no new agent/plugin tree, no third registry. Typed
arguments, source/capability provenance, persisted enable/disable for optional
skills, declared dependencies and clear uninstall effects. Executing externally
packaged code, data-preserving uninstall and bundle fetching stay with their cards
and are refused with reasons.

## Decisions taken (D1–D8)

- **D1 (a)** Publish now; execution of external Python/shell bundles refused until
  A02 (`22c21`). In-host import of runtime user Python stays refused — the
  discovery-policy test (`test_registry_does_not_scan_runtime_user_python`) is
  untouched and still green.
- **D2** All 38 non-developer-lane builtin skills (40 registry skills over 27
  modules; `git_maintenance`/`lint_fix` publish nothing) land in
  `config/app-catalogue.json` as `type: skill`, `review_status: reviewed`,
  Apache-2.0, `release.source: host-tool` → resolver reports `provided-by-host`.
- **D3** Installation-wide (`$UDOS_HOME/skill-state.json`, `_skills_enabled`),
  default enabled, gated by the existing `manage_applications` capability;
  reads stay open (mirrors `catalogue_api.py`).
- **D4** `optional` defaults true; `false` for the ten scheduler-bound skills
  (the nine `maintenance_scheduler.DEFAULT_JOBS` plus `spool_prune`, which
  shares the nuggets/spool module — per-skill projection is authoritative).
- **D5** Declared params type-check (`bool` ≠ `int`/`number`, `number` accepts
  int), defaults apply in `run_skill_by_id`, `Missing: <name>` format kept,
  unknown params still allowed.
- **D6** `requirements.host_tools` for host programs plus a skill `requires`
  block (`extensions` / `apps` / `capabilities`); unresolvable dependencies
  block with `kind: dependency` (apps existence is gate-enforced cross-entry).
- **D7** Disable ≠ uninstall. Builtins: hidden from run paths, source retained,
  prefs retained. Packaged removal keeps A03's `501`. Each manifest carries
  verbatim `uninstall_effects`.
- **D8** No runnable Roundtable wrapper skill; `output_kind: draft` reserved
  with A05's `validation: not-run`. Vault/workflow bridges stay unregistered.

## What changed

- `backend/app/skills/base.py`: `version`, `provenance_source`, `requires`
  (`SkillRequires`), `optional`, `uninstall_effects`, `output_kind` on
  `SkillMeta` with safe defaults; typed `validate()`.
- `backend/app/skills/registry.py`: additive manifest projection in
  `list_skills` (version/provenance/licence/review/requires/optional/enabled/
  uninstall_effects/output_kind/params); disabled refusal before confirmation;
  defaults applied on the run path; catalogue validator now v2.
- `backend/app/skills/catalogue.json`: v2 reviewed roll-up for all 27 modules.
- `backend/app/skills/state.py`: path resolved per call via `settings`, atomic
  writes via `write_json_atomic`, write errors raised; additive
  `_skills_enabled` key (`health.py` reads unchanged).
- `backend/app/api/skills.py` + `routes.py`: `POST /api/skills/{id}/enable|disable`,
  `manage_applications`-gated; core disable answers `409` with effects text.
- `backend/app/services/app_catalogue/{manifest,resolver,installer}.py`: `skill`
  block validation; registry-backed resolution (`provided-by-host`,
  `detection.skill`, never installable, `kind: dependency` blocking); installer
  refusal naming A02 before any write.
- `config/app-catalogue.json`: 38 `skill-*` entries. `scripts/check_app_catalogue.py`:
  cross-file drift gate (unknown `skill_id`, version/effects drift, unknown
  `requires.apps` refused).
- `backend/app/services/executable_registry.py`: real `enabled`/`version`/
  `optional` (was hardcoded `True`); disabled skills refused on run.
- Frontend: `SkillsSettingsPanel.vue` (manifest detail + toggle with verbatim
  refusals; hardcoded `workflowSkillIds` untouched) and
  `SnackbarSkillsPanel.vue` (Disabled badge, Run disabled).
- Docs: `APP_CATALOGUE_SPEC.md` skill section, sprint A06 evidence line. No
  `EXTENSION_REGISTER.md` rows — skills are not extensions.

## When something is refused

- **Run a disabled skill.** Registry/API/Executables answer `success: false`,
  "Skill '…' is disabled"; listing still shows it with `enabled: false`.
- **Toggle without `manage_applications`.** `403` ("administrator profile");
  a guest confirm header changes nothing.
- **Disable a core skill.** `409` with `optional: false` and the verbatim
  `uninstall_effects`.
- **Install a skill entry.** `409` naming A02; nothing written under
  `$UDOS_HOME/apps` (tested).
- **Remove a packaged skill/app.** `DELETE` stays `501` (A03/C06).
- **Catalogue drift.** `scripts/check_app_catalogue.py` exits 1 naming the
  entry, the unknown `skill_id`, or the version/effects disagreement.

## Deferred

- Executing externally packaged Python/shell; import policy — `22c21` A02.
- Data-preserving uninstall — `40b08` A03. Bundle fetching — `3290c` A04.
- Curation skills themselves — `8707b` K10. Role-model hardening — `a46e5` K09.
- uCode validator/bridges (F05/K09); Roundtable-as-skill wrapper (after the
  manifest pattern is proven); per-module `optional` split for the shared
  nuggets/spool file if a finer roll-up is ever needed.

## Evidence

Final commands in the implementation session: focused skill/catalogue/scheduler
pytest suites, `check_app_catalogue.py`, `check_extension_register.py`,
`validate_extension_manifests.py`, `audit_duplicate_routes.py`,
`check_home_path_policy.py`, `scripts/validate_all.sh`, `vue-tsc` exit 0 and the
panel vitest files. Manual demo: `GET /api/skills` shows version/params/enabled →
disable `summarise_excerpt` as wizard → run refused → executables list shows
disabled → re-enable → runs; `GET /api/catalogue?type=skill` lists 38 entries
`provided-by-host`.
