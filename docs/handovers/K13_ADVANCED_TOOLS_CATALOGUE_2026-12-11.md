# K13 — Advanced tools/Wizard workspace and recipe catalogue (card `3f392`)

Date: 2026-12-11 · Owner: uCore Engineering · Board: K13, physical Act-21
row kept as queue truth (edges only, no rows moved).

**K13 is not closed.** This pass ships the bounded first pass: one
labelled read-only catalogue over the inventories that already exist,
plus its Wizard-workspace panel. Dependencies consumed, not
re-implemented: `a46e5` K09 (Wizard/Sorcerer/Knight matrix, edges
satisfied-by-code), `1683f` A06 (skills registry lifecycle, versioned
reviewed manifests, enable/disable), `ac963` (first editable recipe
example via the uFlow Inbox), and the F06 recipe disposition. Soft
consumers recorded earlier (`8707b` curation skills, `6efca` K04
Advanced labelling for direct-cloud Google, `2c647` profile labelling,
`2bff7` BitChat labelling) are satisfied by the rows below; none is
re-opened by this pass.

## What shipped (bounded first pass)

- **S1 — Pure projection** (`backend/app/services/advanced_tools_catalogue.py`,
  schema `ucore.advanced-tools/1`): four injected inventories become
  rows carrying explicit `kind` / `capability` / `effect` / `status` /
  `owner` / `provenance` / `destination` / `detail` / `available`.
  Skills come from the live A06 registry projection (`list_skills`):
  enabled non-developer-lane skills are `runnable`, disabled ones
  `disabled`, draft-output ones `preview` (validation: not-run);
  developer-lane skills are excluded entirely — they publish nothing
  (A06 D2) and no row may imply they run in user scope. Applications
  keep the reviewed catalogue's own review/resolver state:
  `discovered-unqualified` is `unqualified` with no install action
  offered, `provided-by-host`/`ready` is the only `runnable` label.
  Recipes reuse the F06 destinations verbatim (task-list → Tasks,
  authoring → Editor, prose → reader, card-matrix → Home, settings →
  Settings, story → Setup, system-page → Server, alerts → Queue,
  teletext/terminal → uCode) — `preview` for the four mounted views,
  `reference` for the inspectable contracts; no sample records.
  Workflow rows inventory the reviewed Google/engineering surfaces
  one by one (below). No new registry, store, scheduler, executor or
  route family; `capabilities` is the caller's K09 block and
  `advancedView` is never consulted.
- **S2 — Read-only API** (`backend/app/api/advanced_tools_api.py`,
  registered in `routes.py`): `GET /api/advanced-tools` assembles
  registry + resolver-described catalogue server-side (no caller
  paths), requires an authenticated non-guest profile (the K10 D4
  gate shape), and stamps each row `available` from the K09
  capability block — a Knight sees every label without being offered
  an action the server would refuse. There are no writes; opening a
  row goes to its owning surface, which keeps its own gates. A broken
  inventory degrades to labels-only instead of hiding the catalogue,
  and the failure is logged.
- **S3 — Wizard panel** (`AdvancedToolsPanel.vue`, System tab
  `advanced`): reuses the shared `SystemCatalogue` (cards/list,
  filter, selection) exactly as `SkillsSettingsPanel` does. The detail
  always states kind, status, capability (plus "not held by this
  profile" when the K09 flag is false), effect, owner, provenance and
  detail; the only action affordance is a link to the owning surface,
  absent for reference/retired rows. The tab itself is role-
  information, not the `advancedView` display toggle (a Knight in
  calm view still sees labels; the Wizard `pages` tab keeps its
  `manage_applications` gate). `UCodeSurface.vue` untouched.
- **S4 — Normal-mode visibility pin**: a Dashboard regression test
  proves Sonic and BitChat cards render with `advancedView` off
  (only snackbar/banana sit behind the display preference — the
  pre-existing `advancedSurfaceIds` set, unchanged). Their catalogue
  rows use `authenticated-user` capability and say "never
  advanced-gated".

## Honest ceilings found while inventorying

- **Google AI Studio grounding/code are unsupported in this build.**
  `GoogleStudioSurface.vue` POSTs `/api/google/grounded-search` and
  `/api/google/code/execute`; neither route exists anywhere under
  `backend/app` (the unit tests mock the transport). Both rows are
  therefore labelled `unsupported` with the missing route named —
  never `runnable` — and arbitrary code execution stays behind its
  own provider/capability/scope qualification. The surface itself is
  preserved untouched; wiring a real backend is a separate decision.
- **Retired arbitrary development execution stays retired.**
  `workflow:retired-execution` is `retired`, destination-less, owned
  by "External development", citing the live 410 contract
  (`generic_execution_retired` on `/api/exec`, retired developer
  mutations). Read-only repository inspection is a separate
  `reference` row. Nothing in the catalogue re-offers the generic
  shell, internal IDE or fabricated execution states.
- **Google Workspace collections** (`direct_google`, Sorcerer/Wizard)
  remain a `reference` row: account data stays provider-owned until
  explicitly imported into a chosen Binder/Vault scope (K04/K05).
- **Engineering workflows** (round recovery, device research) point at
  their governed skills as the runnable rows; the workflow rows are
  `reference` summaries so nothing double-counts as an executor. The
  K10 curation pipeline is `reference` (dry-run); its `curate_*`
  stage skills carry the runnable labels via the registry.

## Verification

- `backend/tests/test_advanced_tools_catalogue.py` (17): every row
  carries capability/effect/status/owner; enabled→runnable,
  disabled→disabled, draft→preview, developer-lane excluded;
  unqualified apps never installable, provided-by-host runnable;
  recipes equal the F06 destination map exactly; retired execution
  stays retired with an external owner and no destination; Google
  Studio rows unsupported with the missing route named; direct-Google
  and manage_applications availability track the K09 matrix per role;
  Sonic/BitChat normal-mode rows; live registry/catalogue projection;
  API 200 for wizard, 403 for guest and unauthenticated.
- `AdvancedToolsPanel.test.ts` (4): labels + owner link, retired row
  offers no action, capability-not-held marking, unavailable-catalogue
  reporting. `DashboardSurface.test.ts` +1: Sonic/BitChat visible with
  advancedView off. `vue-tsc` exit 0.
- Gates: duplicate-route audit (470 unique, 0 duplicates), home-path
  policy OK, ruff clean on the new backend files.

## Explicitly not claimed / deferred

Any Google Studio backend (grounded search or code execution);
repository-code execution or IDE restoration; qualifying the
`discovered-unqualified` catalogue applications (A01/A02 territory);
per-row run actions inside the catalogue (owners keep their verbs);
canon editing ( Wizard curation of candidates happens in the K10
pipeline + external IDE tooling, not here); live-account Google
qualification (K09/K04 operator evidence); exporting recipes to an
external IDE (the destinations already point at working surfaces;
recipe source stays inspectable in-repo).
