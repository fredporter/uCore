# C04 — Extension disposition verification (2026-12-11)

Card: `a80a9`, consolidation C04 (2026-11-10 sprint) — **not** the curated
programme's `A01/C04`/`A06/C04` label reuse. Import key `6840972faf5e7a244292`.
Owner: uCore plus extension owners. Verification/gap-closure over the register
shipped 2026-12-10 (`docs/EXTENSION_REGISTER.md`,
`scripts/check_extension_register.py`); no new registry/service/schema, engine
move, archival or promotion. Authority: `docs/EXTENSION_REGISTRY_SPEC.md` +
`backend/app/extensions/manifest.py`.

## S0 evidence inventory (read-only, 2026-12-11)

| Extension | Source read | SHA / state | Manifest |
|---|---|---|---|
| Google `ucore-google` | `~/Code/uCoreGoo` + `~/.udos/extensions/ucore-google` | `74564ce72afd…` | plugin, `/api/google`, deps `ucore-core, ucore-secrets`, v0.2.1 |
| Publish `ucore-publish` | `~/Code/uCorePub` | `d66ec6c48d0a…` | plugin, `/api/publishing`, v0.1.0 |
| Vector `ucode_plus` | `~/Code/uCodePlus` | `f4cc9648e85f…` | tool, `/api/vector`, v0.1.0 |
| SnackMachine | `~/Code/SnackMachine` | `91eb927d171e…`, present | **no `ucore-extension.json`** — pending confirmed |
| uCode2 | `~/Code/uCode2` | **absent locally** | remote-only; recorded "not verified", not assumed |

Also: HomeNook `e2cae2d198c9`, SonicScrewdriver `9a3845058fdc` (licences
present), uCoreMac `4fe6fb49e4ff`, uCoreLinux `852e2d7a8be9`; uCode/Groovebox
present, no manifest. Catalogue was 47 (1 reviewed app + 8 discovered +
38 skills) before S2.

## Five-extension evidence (field → register cell)

Capabilities = Kind + API prefix + `capability_requirements.json` key where one
exists (Q5); no Capabilities column.

| Extension | Owner | Capabilities | Dependencies | Qualification | Lifecycle | Budget | Removal |
|---|---|---|---|---|---|---|---|
| Google | Product owners — Studio | plugin `/api/google`; `google_ai_bridge` | `ucore-core, ucore-secrets` | Studio vs Workspace separate | discover/toggle; install needs reviewed release | provider calls + mirror reviewed | disable consumers; remove manifest; review credentials/mirror |
| Publish | Product owners — Publishing | plugin `/api/publishing`; `publishing_mirror` | none | local covered; cloud unqualified | discover/toggle; install needs reviewed release | output/temp per edition | migrate consumers; remove manifest+package |
| Vector | Product owners — Spatial | tool `/api/vector` | none | per-target | discover/toggle; install needs reviewed release | toolchain/artifacts | detach consumers; remove discovery+artifacts |
| SnackMachine | Product owners — Snackbar | none/none (no manifest) | none | e2e install/cleanup owed | catalogue discovered; cannot load/install | artifacts per package | review scheduled consumers + content first |
| uCode2 | Product owners — Experiment | none/none (no manifest) | none | experimental, unqualified | catalogue discovered (S2); cannot load/install | generated exports | preserve exports before removing |

## Overlaps recorded (no duplicate engines introduced/moved)

- **Publish:** in-tree fixture `backend/app/api/publish_api.py` +
  `backend/app/services/publish_service.py` is a local Tomb-binder fixture,
  not the `/api/publishing` route. Row note only.
- **Vector:** in-tree `/api/vector` (`vector_api.py` via `routes.py`), in-tree
  `ucode_plus/` unrelated client sharing the id, Rust `uvcore` in uCodePlus.
- **SnackMachine:** three presences (in-tree `backend/snackmachine/`, vendor
  pin `uDosGo/snackmachine`, sibling repo); packaging SnackMachine's,
  queue/scheduling uCore/uFlow's per
  `docs/specs/SNACKBAR_SNACKMACHINE_EXTENSION_BOUNDARY_2026-08.md`. Follow-on
  owner: SnackMachine/Snackbar product owners (Q4 record-only).
- **Sonic:** register `sonic` ↔ catalogue `sonicscrewdriver` alias (Q3).
- **uCode2:** absent from catalogue despite register claim — fixed in S2.

## Changes

- S1 register: capability-evidence + sole-authority notes, overlap notes,
  sonic alias, uCode2 correction, drift-check description. Columns intact.
- S2 catalogue: `ucode2` discovered-unqualified entry (47→48, 8→9); guide
  counts in `OFFLINE_MODELS_APPS_AND_SKILLS.md` updated.
- S3 checker+tests: register↔catalogue cross-check (`catalogue_path`
  injectable; `None` opts out; default = checked-in catalogue). Explained:
  catalogue-only `ollama`; register-only `ucore-mac`/`ucore-linux`. Tests:
  missing-id both ways, alias accepted, match accepted.
- S4 record-only: dated addendum in `CONSOLIDATION_SPRINT_2026-11-10.md`;
  delivery-order amendment recording edges (a80a9 After `98110` hard-evidence,
  After `7e8b4` disposition-only, A-series satisfied-by-code, `6d43c` After
  a80a9, `f1185` After `6d43c`, `90aa6`/`2c647` soft, `6579c` consumed) —
  **no board rows moved**.

## Not touched / not claimed

`manifest.py`/`registry.py`; frontend `extensions.ts` ids (type-check/test
N/A — deliberate exclusion stands); `backend/snackmachine/`, `vendor/`,
`vector_api.py`; `capability_requirements.json`; sibling repos. No promotion,
no archival, no live qualification (Google/Publish-cloud/Vector stay with
`98110`/`55528`). `validate_extension_manifests.py` discovers 2 manifests
from `$UDOS_HOME/extensions/` alone — S0 above is the bounded sibling proof.
Deferred: owner-repo manifests for SnackMachine/uCode2/uCode/Groovebox;
in-tree/vendor retirement; `/api/vector` registrar move / `ucode_plus/`
rename; `discovered-unqualified`→`reviewed` promotions; archival gate;
frontend id renames; branch protection.
