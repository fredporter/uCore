# Extension Register

Owner: Product owners. Updated 2026-12-11.

Authority for the discovery contract is [EXTENSION_REGISTRY_SPEC.md](EXTENSION_REGISTRY_SPEC.md)
and `backend/app/extensions/manifest.py`. This document carries **disposition only**: what each
package is, who owns it, how it is discovered and removed, and whether it stays. It does not
redefine the manifest contract, and it is not a plan.

Fields marked `none` mean the owning package declares no such value. A blank cell is a defect,
not a shorthand.

Capabilities are recorded as Kind + API prefix plus, where one exists, the matching
`config/capability_requirements.json` key (C04 decision Q5, 2026-12-11): `google_ai_bridge`
→ `ucore-google`, `publishing_mirror` → `ucore-publish`. There is no separate Capabilities
column; the checker cross-checks the requirements file (see "Evidence and drift checks").
This register is the sole disposition authority for the consolidation C04 card
(`a80a9`, 2026-11-10 sprint — not the curated-programme `A01/C04`/`A06/C04` cards that
reuse the label); it supersedes contradictory prose in the closed consolidation plan,
which carries a dated addendum recording that reconciliation.

<!-- register:begin -->

| Extension id | Repo | Owner | Kind | API prefix | Dependencies | Qualification | Lifecycle | Budget | Removal | Disposition | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `ucore-google` | uCoreGoo | Product owners — Studio | `plugin` | `/api/google` | `ucore-core`, `ucore-secrets` | Studio operations qualify separately from Workspace sync | discover and toggle in the Snackbar catalogue; installation and repair require a reviewed app-catalogue release | Provider calls and any local mirror are reviewed before enabling | Disable consumers, remove the manifest from discovery, then review credentials and mirrored content separately | retained-optional | Manifest `uCoreGoo/ucore-extension.json` |
| `ucore-publish` | uCorePub | Product owners — Publishing | `plugin` | `/api/publishing` | `none` | Local edition builds are covered; cloud delivery stays unqualified | discover and toggle in the Snackbar catalogue; installation and repair require a reviewed app-catalogue release | Output and temporary storage per edition | Migrate consumers off the route, then remove the manifest and package | retained-optional | Manifest `uCorePub/ucore-extension.json`; capability `publishing_mirror`; in-tree fixture `backend/app/api/publish_api.py` + `backend/app/services/publish_service.py` is a local binder fixture, not the extension route |
| `ucode_plus` | uCodePlus | Product owners — Spatial | `tool` | `/api/vector` | `none` | Installation and conversion qualify per supported target | discover and toggle in the Snackbar catalogue; installation and repair require a reviewed app-catalogue release | Toolchain, build artifacts and generated assets | Detach consumers before removing discovery and build artifacts | retained-optional | Manifest `uCodePlus/ucore-extension.json`; overlap recorded: in-tree `/api/vector` is served by `backend/app/api/vector_api.py` via `backend/app/api/routes.py`, and in-tree `ucode_plus/` is an unrelated client sharing the id — neither is this extension's engine (Rust `uvcore` lives in uCodePlus) |
| `homenook` | HomeNook | Product owners — Living room | `surface` | `/api/playback` | `ucore-core` | Standalone player and console surface; uCore integration stays optional | discover and load; no enable, disable, install or repair entry in the Snackbar catalogue | Media library and playback cache belong to the product | Remove the surface and its own media stores after consumers move | retained-optional | Manifest `HomeNook/ucore-extension.json` |
| `sonic` | SonicScrewdriver | Product owners — Devices | `surface` | `/api/sonic` | `ucore-core` | Diagnostics, explicit state intake and offline library lookup only; no disk-writing or flashing is advertised | discover and load; no enable, disable, install or repair entry in the Snackbar catalogue | Capsule artifacts and per-device reports | Preserve device reports and capsules before removing the surface | retained-optional | Manifest `SonicScrewdriver/ucore-extension.json`; catalogue alias: `sonicscrewdriver` (see checker alias map) |
| `ucore-mac` | uCoreMac | Product owners — Platform | `plugin` | `/api/mac` | `ucore-core`, `ucore-secrets`, `uflow` | Platform-gated to `darwin`; Apple access depends on host permissions | discover and load on the declared platform only | Host automation and captured Apple data | Remove the platform addon after disabling Apple capture | retained-optional | Manifest `uCoreMac/ucore-extension.json` |
| `ucore-linux` | uCoreLinux | Product owners — Platform | `plugin` | `/api/lin` | `ucore-core`, `ucore-secrets`, `uflow` | Platform-gated to `linux`; host integration stays partially qualified | discover and load on the declared platform only | Host notifications and desktop integration | Remove the platform addon after disabling host integration | retained-optional | Manifest `uCoreLinux/ucore-extension.json` |
| `ucode` | uCode | Product owners — Runtime | `none` | `none` | `none` | Runtime ownership sits with uCode; no manifest is declared | listed in the app catalogue as discovered-unqualified; discovery cannot load it and installation is not offered | Not applicable to uCore | Consumers move with the runtime, not with this register | retained-pending-qualification | no `ucore-extension.json` in the owning repo |
| `groovebox` | Groovebox | Product owners — Music | `none` | `none` | `none` | Standalone music suite; onboarding as an extension is not proposed | listed in the app catalogue as discovered-unqualified; discovery cannot load it and installation is not offered | Not applicable to uCore | Remove the catalogue entry after consumers move | retained-pending-qualification | no `ucore-extension.json` in the owning repo |
| `snackmachine` | SnackMachine | Product owners — Snackbar | `none` | `none` | `none` | Managed artifact installation and cleanup still need end-to-end validation | listed in the app catalogue as discovered-unqualified; discovery cannot load it and installation is not offered | Installed artifacts per package | Review scheduled consumers and retained content before removing anything | retained-pending-qualification | no `ucore-extension.json` in the owning repo; three presences recorded: in-tree `backend/snackmachine/` (imported by `backend/app/menu/unified_menu_simple.py`), vendored pin (`vendor/sources.yaml`/`lock.yaml`, `uDosGo/snackmachine`), sibling repo — packaging/catalogs are SnackMachine's, queue/scheduling uCore/uFlow's per [SNACKBAR_SNACKMACHINE_EXTENSION_BOUNDARY_2026-08.md](specs/SNACKBAR_SNACKMACHINE_EXTENSION_BOUNDARY_2026-08.md); retirement is a follow-on, not this pass |
| `ucode2` | uCode2 | Product owners — Experiment | `none` | `none` | `none` | Experimental converter; lifecycle stays unqualified until a manifest is declared | listed in the app catalogue as discovered-unqualified (added 2026-12-11, C04 S2); discovery cannot load it and installation is not offered | Generated export artifacts | Preserve exports before removing optional integration | retained-pending-qualification | no `ucore-extension.json` in the owning repo; remote-only: no local checkout at `~/Code/uCode2` (verified 2026-12-11) |

<!-- register:end -->

## Packages without a manifest

These packages are catalogued but cannot be discovered, because the owning repository ships no
`ucore-extension.json`. They are recorded here so the absence is a decision rather than an
oversight. Declaring a manifest moves the package into the table above with real field values.

<!-- register:pending:begin -->

- `ucode` — catalogue install and repair only; no manifest in `uCode`.
- `groovebox` — standalone product; no manifest in `Groovebox`.
- `snackmachine` — catalogue and host execution; no manifest in `SnackMachine`.
- `ucode2` — experimental; no manifest in `uCode2`.

<!-- register:pending:end -->

## Archival gate

No package is archived because of its name, an empty repository or a period of idleness. That
follows [the repository assessment](plans/REPOSITORY_ASSESSMENT_2026-11-10.md), which records that
a package is not legacy merely because it is idle. A product name, an unpopulated directory
product was renamed). A disposition to archive requires all of the following, recorded in the
row's Evidence cell:

1. A dependency search across uCore, uCode, uFlow, uKnowledge and the schedules that consume the package.
2. A qualified replacement for every capability the package currently provides.
3. Preserved history and assets, with the owning repository left readable at a recorded commit.
4. Remote parity recorded, so the decision is not based on a partial local checkout.
5. The decision visible in this register, dated, with its owner.

A product name, an unpopulated directory or a quiet quarter is not evidence for any of the five.
SnackMachine, uCode2 and HomeNook are recorded as retained: their names do not license removal.

## Deliberate exclusions

- `frontend-vue/src/stores/extensions.ts` and the `_DEFAULT_EXTENSION_REPO_NAMES` set in
  `backend/app/utils/config_loader.py` keep their compatibility identifiers (`homenest`,
  `udos-*`). They key announcements, routes, repository classification and tests; renaming them
  delivers no acceptance evidence and breaks live surfaces. This register records the manifest
  identity instead.
- The `udos-*` rows in [EXTENSION_REGISTRY_SPEC.md](EXTENSION_REGISTRY_SPEC.md) stay labelled as
  proposed migration targets, not as current extensions.

## Evidence and drift checks

```bash
python3 scripts/check_extension_register.py
python3 scripts/validate_extension_manifests.py
```

`check_extension_register.py` compares every row that has a discoverable manifest against that
manifest's `kind`, `api_prefix` and `dependencies`, requires each column to be filled, requires
every package without a manifest to be declared above, requires every extension id referenced by
`config/capability_requirements.json` to exist, cross-checks register ids against
`config/app-catalogue.json` application ids (with the documented alias map, e.g. register
`sonic` ↔ catalogue `sonicscrewdriver`; register-only ids such as `ucore-mac`/`ucore-linux`
are recorded in the checker's explained set), and requires the manifest field table in the
specification to match `ALLOWED_MANIFEST_FIELDS`. `validate_extension_manifests.py` remains the
contract gate for the manifests themselves. Together they record the current contract; neither
certifies a lifecycle that has not been exercised.
