# A01 / C04 · One reviewed app catalogue and a real installer

Owner: uCore Engineering. Card `C04` (`a7ab027b642e29b4ac71`),
board `ucore`. Source plan:
[CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md](../plans/CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md).
Contract: [APP_CATALOGUE_SPEC.md](../APP_CATALOGUE_SPEC.md).

Round scope: one reviewed catalogue, a resolver that detects before it offers, an
installer that stages and verifies bytes, and the removal of every installer simulation
that ran `git`, `pip`, `npm` or `rm` on an operator's behalf. Execution (A02), the
reading-pack payload (A03), downloads (A04), skill manifests (A06) and data-preserving
uninstall (A03/C06) are out of scope and refused with a reason.

## What changed

- `backend/app/core/artifact_store.py` owns hashing, atomic JSON, destination refusal and
  the retain/restore pair. It is new and has no caller in `backend/app/knowledge/editions.py`:
  that module is the K03 surface and its next touch should delegate here.
- `backend/app/services/app_catalogue/manifest.py` validates
  `config/app-catalogue.json` with field-path errors.
- `backend/app/services/app_catalogue/resolver.py` reports `state`, `blocking`,
  `installable` and a `detection` block without writing anything.
- `backend/app/services/app_catalogue/installer.py` stages, verifies and activates an
  artifact under `UDOS_HOME/apps/<id>`, retains the previous version, activates atomically
  and refuses removal.
- `backend/app/api/catalogue_api.py` exposes `GET /api/catalogue`, `GET
  /api/catalogue/{id}`, `POST …/install`, `…/verify`, `…/rollback` and `DELETE …` (501),
  gated by the new `manage_applications` capability.
- `config/app-catalogue.json` is the committed catalogue: one reviewed entry (Ollama,
  host-provided) and the eight discovery rows folded in from the old `KNOWN_EXTERNAL`
  list as `discovered-unqualified`.
- `scripts/check_app_catalogue.py` gates the file and is wired into `scripts/validate_all.sh`.
- `frontend-vue/src/surfaces/snackbar/panels/SnackbarAppsPanel.vue` is the Applications
  tab: state, blocking reason, licence, size, Install only when `installable === true`,
  and the returned steps after an install.

Simulations removed at the source:

- `backend/app/snackbar/modules/extensions.py`: install, install commands and repair
  refuse and spawn nothing; `_derive_status` never derives `running` from a persisted
  flag; the dead `updated_at` expression is gone.
- `backend/app/services/package_manager/package_manager.py`: `remove_package` changes
  nothing; `check_integrity` verifies the recorded checksum and answers `False` when there
  is none.
- `backend/app/api/catalog.py`: `POST /api/catalog/sync` answers `501` instead of
  `{"status": "synced"}`.
- `frontend-vue/src/stores/extensions.ts`: no optimistic `status = "running"`; a refused
  toggle leaves the state alone and surfaces the message; `installExtension` and
  `repairExtension` are gone.
- `frontend-vue/src/surfaces/snackbar/panels/SnackbarExtensionsPanel.vue` is deleted: it
  was unmounted, and its two primary buttons now always fail.

## When something is refused

- **Install Ollama.** `POST /api/catalogue/ollama/install` answers `409`: "provided by the
  host; installing a second copy beside 'ollama' is not offered". The panel shows
  `provided-by-host` and disables Install. This is the card's first honest demonstration,
  not a gap: no reviewed application is installable until A03/A04 deliver one.
- **Install a `python-package` or `node-package` runtime.** Refused; uCore does not create
  a second Python or Node environment.
- **Install over a present host tool** the entry declares in `conflicts_with`.
- **Install an artifact whose digest does not match.** Refused before any byte is written.
- **Install into the repository, the Vault or canon.** Refused with the guarded root named.
- **Remove an application.** `DELETE` answers `501` with the reason; nothing is deleted.
- **Install or repair an extension.** `success: false` in the body, no subprocess.
- **Sync the dormant catalog.** `501`; nothing was ever synced.

## Evidence

Every command below was run in this checkout on 2026-12-10, with the owned environment
reported by `scripts/check_backend_environment.py` ("uCore backend environment: owned,
Python 3.12, core imports and AES-GCM OK").

| Command | Result |
| --- | --- |
| `backend/.venv/bin/python scripts/check_backend_environment.py` | exit 0, owned Python 3.12 |
| `backend/.venv/bin/python -m pytest -q backend/tests/test_app_catalogue.py backend/tests/test_app_installer.py backend/tests/test_installer_fail_closed.py` | 58 passed |
| `backend/.venv/bin/python -m pytest -q backend/tests/knowledge/ backend/tests/test_binder_api.py backend/tests/test_extension_register.py` | 60 passed |
| `python3 scripts/check_app_catalogue.py` | "reviewed and consistent", exit 0 |
| `python3 scripts/audit_duplicate_routes.py` | 425 unique routes, 0 duplicates |
| `python3 scripts/validate_extension_manifests.py` | 2 manifests parsed, validation passed |
| `python3 scripts/check_extension_register.py` | register matches packages and contract |
| `python3 scripts/validate_all.sh` | all steps completed |
| `python3 scripts/validate_planning_governance.sh` | no active planning outside `docs/archive` |
| `python3 scripts/validate_docs_nonregression.py` | no documentation regression |
| `python3 scripts/check_documentation_guides.py` | guides and redirects resolve |
| `cd frontend-vue && npm run type-check` | `vue-tsc` exit 0 |
| `cd frontend-vue && npx vitest run` | 82 files, 329 tests passed |

The installer's own refusals are covered by execution, not by reading:
`test_digest_mismatch_is_refused_before_any_write`,
`test_a_tampered_staged_byte_never_activates` (leaves `active.json` absent and writes
`last-attempt.json` with `failed_step: manifest`),
`test_update_then_rollback_restores_the_previous_bytes_and_keeps_both_trees`,
`test_status_reports_unverified_after_on_disk_tampering`, and
`test_installer_fail_closed.py`, which monkeypatches `subprocess.run` to raise.

## Decisions taken, and one deviation

D1 `UDOS_HOME/apps/<id>/`. D2 the discovery rows are folded into the catalogue as
`discovered-unqualified`, so there is one file rather than a second silent list. D3 a new
`manage_applications` capability in the existing `publishing_capabilities` map. D4
digest-only accepted, declared signatures refused, licence allow-list a code constant. D5
the extension install and repair routes stay registered and refuse. D6 the dead
`SnackbarExtensionsPanel.vue` and the store's install/repair actions are deleted.

Deviation: the resolver detects presence with `shutil.which` and reads the pinned version
from `config/host-tools.json` rather than awaiting `app.tools.registry.check_tool`. The
resolver is intentionally synchronous (one evaluation path shared by the API and the
panel), and the pin is the version uCore installs. The tool registry probe remains the
async owner of version discovery for the tools surface; if the two ever disagree, the pin
is what an install would stage.

## Deferred

- Executing an installed application, mounts, limits, logs, cancellation — A02/C05.
- The reading-pack payload and its preview — A03/C06.
- Uninstall with data preservation: `DELETE /api/catalogue/{id}` answers 501 — A03/C06.
- Network fetching of release artifacts and resumable progress — A04/C08.
- Model and skill entries: the types exist, the entries arrive with A04 and A06.
- Ed25519 signature verification: needs the trust root only an operator can choose (D4).
- Delegating `editions.py` to `artifact_store` — K03/A03.
- `maintenance_service`'s simulated backup/archive/compost, the dormant
  `backend/app/services/catalog` and `scripts/init_catalog.py` are the same class of
  dishonesty but are not installers; they are recorded here for their owning cards.

