# Product refactor — P0 delta assessment (uCore scope)

Status: assessment only · 12 December 2026 · card `c66c3` (references, not work)
Revision assessed: `1ee8e94644c6a7dd604881d267bda05af5296958` on `main`, clean tree,
single worktree (verified at preflight: `git pull --rebase --autostash` →
"Already up to date", `git status` clean, `git worktree list` one entry).
Authority: `docs/UDOS_PRODUCT_REFACTOR_PLAN_2026-09-12.md` (§§1, 4, 15–17, 19) and
`docs/HANDOVER_GEMINI_PRODUCT_REFACTOR_2026-09-12.md`. This document authorizes no
runtime change; §7 (S5) is a spec-only gap note, §8 lists the operator decisions
that gate any follow-on work.

Scope boundary: **this repository only.** Sibling repositories (uFlow, uKnowledge,
uCode, SonicScrewdriver, HomeNook, Groovebox, SnackMachine, udos-google,
`Vendor/ARCHIVED`) were not accessed and no claim is made about their state —
per plan §19 each is assessed in its owning repo. Where a §17 bullet names a
sibling lane, the uCore-side evidence is recorded and the rest is marked
"assess in owning repo".

## 1. §17 verification table (uCore-evidence column)

| Plan §17 claim | Verdict in this repo | Evidence |
|---|---|---|
| uKnowledge `library.py` is filesystem-first, no uCore/AppFlowy/model dependency | **Confirmed** (in-repo copy) | `backend/app/knowledge/library.py:1-5` docstring states exactly this; imports are stdlib + `.config` only. No AppFlowy runtime import anywhere in `backend/app/` (only a docstring mention and an unimplemented integration note in `backend/app/knowledge/routes.py:155-156`) |
| uFlow `routes.py` still imports `app.api.tasker_api` — host independence incomplete | **Confirmed** | `backend/app/flow/routes.py:16` `from app.api.tasker_api import handle_workflow_tasks, register_tasker_routes`; same coupling in `backend/app/flow/context_routes.py:16` and `backend/app/flow/task_delegator.py:118`. Sibling-repo half: assess in uFlow repo |
| uCode/GridCore package boundaries; manifest versions do not prove releases | **Confirmed as-register-state** | `docs/EXTENSION_REGISTER.md` (2026-12-11) lists `ucode`/`groovebox`/`snackmachine`/`ucode2` as `discovered-unqualified` (no `ucore-extension.json` in owning repo, discovery cannot load, installation not offered). Release truth belongs to owning repos |
| uCore has Bangle/editor/diff/research components worth qualifying | **Confirmed, already dispositioned** | Delivery-order amendment 2026-12-11 (Bangle round) dispositioned `67f9a` + six phase cards with named gaps closed; `EditorPanel` is the canonical open/save path. Not re-opened here |
| `udos-google` `drive_sync` reports success for local ledger creation | **Not verifiable here** | Sibling repo absent from this assessment. Correctness rule (local ledger ≠ remote success) recorded in §5; assess in owning repo |
| SnackMachine docs place Snackbar/Popcorn in uCore; extraction is real work | **Confirmed uCore-side** | Extension register `snackmachine` row: in-tree `backend/snackmachine/` + vendored pin + sibling repo all present; packaging/catalogs are SnackMachine's, queue/scheduling uCore/uFlow's per `docs/specs/SNACKBAR_SNACKMACHINE_EXTENSION_BOUNDARY_2026-08.md`. Extraction belongs to SnackMachine repo |
| `udos-vaults` documents AppFlowy scaffolding + stale uDev path | **Not verifiable here** | uCore-side: no AppFlowy runtime dependency (above). Vault-repo half: assess in owning repo |
| Archived WordPress code has cloud-specific assumptions; portal shell is scaffold | **Partially confirmed uCore-side** | Local edition path exists (`backend/app/knowledge/editions.py`, `binder_engine.accept_edition`, `docs/plans/EDITION_PUBLISHING_SPRINT_2026-11-11.md`); GitHub/WordPress targets remain unqualified — no remote-success claim is made by this assessment |
| HomeNest/HA/Sonic handovers + intentional uncommitted work are historical until rerun | **Confirmed by construction** | This assessment reran only uCore tests (baseline §6); sibling handovers are treated as leads, per plan §4 |
| Several extensions have placeholder documentation | **Handled by register, not README inference** | `docs/EXTENSION_REGISTER.md` carries disposition-only rows with explicit `none`/blank-is-defect semantics and the `retained-pending-qualification` state; this assessment cites the register, never README claims |

## 2. Implemented / stubbed / retired matrix (plan phases P0–P9)

| Phase | State in uCore at pinned revision | Evidence; residual |
|---|---|---|
| P0 Assess | **This document** | §17 re-verified above against code, not READMEs. Sibling inventories deferred to owning repos (§19) |
| P1 Contracts | **Partially landed** | Binder records + edition manifest exist (P4 row). Document/task/action/edition schemas are not yet locked as cross-repo contracts — deferred, needs `79cd1` evidence cards (§4) |
| P2 External development | **Backend mutations retired; GET reads residual** | Retired: `backend/app/api/dev_layer_api.py` read-only (`_retired_state`, GET state/hud only, no enable/toggle); `backend/app/services/executor_selector.py:102-104` developer scope → `PermissionError("Developer execution scope is retired; use external developer tools")`; `frontend-vue/src/router/index.ts:67-70` `/developer/*` → redirect to `/`; `backend/tests/test_development_retirement.py` + `test_dev_readiness_gate.py::test_developer_scope_is_retired`. **Residual (decision D2):** live GET `/api/developer/repos/{files,file-preview,diagnostics,diff,diffs,review,status,search,github}` + conversations/operations/command-runs reads and the two cancel POSTs (`backend/app/api/routes.py:215-245`); dead `frontend-vue/src/surfaces/developer/*` (9 files incl. tests); `stores/shell.ts:24,50` developer tab state; `seeds/surface-registry.json:46` `developer` entry (`devTab/devOnly`); NanoCoder wiring in `backend/app/services/developer_operations.py` + `vendor/sources.yaml:5-14` |
| P3 Vault/intake | **Filesystem vault + intake landed; converter matrix thin** | `backend/app/knowledge/library.py` filesystem-first (see §1); `backend/app/services/intake_service.py` preserves originals byte-for-byte, SHA-256 source/output hashes, receipt JSON per doc; `backend/app/services/markdown_import_pipeline.py` `_CONVERTERS` covers markdown/text/html/json only. **Gaps (spec-only, §7):** no Pandoc/Docling/DOCX/PDF; binary decode falls back to latin-1 (`intake_service.py:67,154`) then fenced fallback — a binary original is preserved but its *markdown* is meaningless; receipt lacks populated author/publication-date, converter version/config, extraction losses and redistribution status (author defaults to `"Unknown"`) |
| P4 Notebook | **Structure real; draft assembly is template boilerplate** | `backend/app/flow/binder_engine.py` (1,368 lines) cites plan §8: 7 canonical records, state machine, `base_hash` revision safety, source pins, edition manifest `ucore.binder.edition/2` (`EDITION_MANIFEST_SCHEMA`, line 29), `accept_edition` (line 951). **`assemble_draft` (lines 613–724) generates templated sections** ("Based on evidence synthesized from … this section addresses …", canned sovereign-contracts bullets) — deterministic template fill, not a durable model run. Labelling it a stub is decision D6; the durable run is `791b3`'s scope |
| P5 Publishing | **Local edition path real; remote targets unqualified** | `accept_edition` + `backend/app/knowledge/editions.py` + edition-publishing sprint doc. GitHub Pages / WordPress adapters: no verified remote evidence in this repo; plan §9 receipts discipline applies unchanged |
| P6 Snackbar | **Extraction owned elsewhere** | See §1 SnackMachine row. uCore keeps queue/scheduling; standalone launcher is SnackMachine's lane |
| P7 Runtime/device | **Register-state only** | uCode/Groovebox/uCode2 `discovered-unqualified`; Sonic/Mint qualification belongs to owning repos |
| P8 Portal/commercial | **Deferred** | Portal proof and WordPress hosting per plan §15 gates; nothing in this pass touches them |
| P9 Closure | **Vendor is distribution pins here** | `vendor/` in this repo = `README.md`, `dist/`, `lock.yaml`, `patches/`, `sources.yaml` (NanoCoder pin at `:5-14`) — not source clones. Deletion/disposition follows D2 (NanoCoder) and the register |

## 3. Instruction / plan conflicts (recorded, not silently rewritten — plan §4)

| # | Conflict | Positions | Assessment |
|---|---|---|---|
| C1 | External dev toolchain naming | Plan + handover: Gemini / Google Antigravity (`docs/UDOS_PRODUCT_REFACTOR_PLAN_2026-09-12.md:5,10,54,119`). Workspace `AGENTS.md:66-69` + `INSTRUCTIONS.md`: "Use the shared `uDOS.code-workspace` in VS Code. Copilot handles bounded quick edits and Cline handles longer development rounds." `README.md:6`: "External software development uses VS Code with Copilot/Cline or Cline CLI" | **Decision D5.** Assessment records both; no doc rewritten here. Practical note: the workspace contract is the later, operative instruction for this checkout |
| C2 | Vault root path | Plan §7 + workspace `AGENTS.md:10,123`: `~/Documents/Vault`, `~/Documents/Shared`, `~/Public`. Settings defaults agree: `backend/app/core/settings.py:38-41` (`Path.home() / "Documents" / "Vault"` etc., overridable via `UDOS_*_ROOT` env / `vault_paths.json`). `README.md:18,30` shorthand says `~/Vault`, `~/Shared`, `~/Public` | **Correction to the resume brief:** code and plan already agree on `~/Documents/Vault`; only the README shorthand differs. Decision D4 reduces to a one-line README fix when approved — no migration, no data move |
| C3 | Home product naming | Plan §3: "HomeNest". Repo truth: `CONTEXT.md:44-49` — "HomeNook is the living-room media player… The earlier HomeNest/HomeRuntime naming is superseded"; router alias `frontend-vue/src/router/index.ts:135-136` (component still `HomeNestSurface.vue`, title "HomeNook Console") | **Decision D7:** adopt HomeNook in assessment text (done here); no rename work in this pass |

## 4. Board placement

`c66c3` is reclassified from Act 25 to a **Backlog/Reference** card
(`autoReviewEnabled: false`) — the adopted delivery order already lists it
there (`docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md:344-361`,
"References, not work… the cards that carry their work are the ones above";
echoed in `docs/handovers/SPOOL_COMPACT_01A69_2026-12-12.md`). The appended
amendment in the delivery order records the full edge list; summary:

- **After (hard evidence):** `791b3` (durable uFlow runs — the P4 successor to
  `assemble_draft`), `22c21` (A02 isolated executor — P2/P6 negative tests),
  `79cd1` (GridCore canonical migration — P1 contracts), `90aa6` K12 +
  `8707b` K10 (layer/archive reconciliation — P0/P9 truth).
- **Soft/evidence After:** `60bc8` (P5), `67f9a` (Bangle disposition —
  satisfied-by-code per delivery order amendment 2026-12-11; do not re-run phases).
- **Explicit no-edge:** `94e2c`, `a7e78`, `55528`, `1d243`, `40b08` (downstream
  of `22c21`), `38478`, `80696`, `09aea` (narrative; carried by `791b3`/`780ec`),
  `9d9fe`, `4f52c` (soft coordinate only).
- **Followers (After `c66c3`):** `98110` C01 uCorePub, `233d0`
  Connections/User Setup, `c843c` workspace cleanup, `5bf4a` completion.
- Why not an Act gate: physical adjacency (Act 25 between `4f52c` and `09aea`)
  is queue truth, not dependency truth (delivery order, a10c2 amendment).
  Its evidence cards lie both before it (`791b3` Act 13, `22c21`, `90aa6`) and
  after it (`60bc8` Act 32). As a gate it would also violate plan §15 —
  independent products (Groovebox, uCode+, HomeNook) must not wait for the
  notebook programme — and repeat the 2026-12-02 lesson where a
  whole-programme card timed out Plan at 180 s. Fallback if an Act umbrella
  must be retained: move after `60bc8` as closeout audit only. Board moves are
  the operator's; this repo records edges only.

## 5. Missed-lane cross-references

Per plan §4, each lane below is recorded with its uCore-side truth and owner;
none is assessed beyond this repository's evidence:

| Lane | uCore-side record | Disposition |
|---|---|---|
| Groovebox / uCode+ / uCode2 | `discovered-unqualified` in `EXTENSION_REGISTER.md:33-36`; standalone journeys per plan §3/§12 | Owning repos; this repo offers no installation path |
| SnackMachine / Snackbar | Register row (§1); boundary spec linked there | SnackMachine repo owns catalogue/packaging; uCore/uFlow own queue/scheduling |
| HomeNook + HA | `CONTEXT.md:44-49` supersession recorded (C3); HA upstream owns state, adapter owns connection | HomeNook repo; optional integration only |
| Identity / budget / agents / Dreamscape | Present as uCore domains (`backend/app/identity/`, budget API in `routes.py`, agents API) — not inventoried beyond existence here | Classify in owning-repo assessments; no disposition invented |
| Google adapters | No `drive_sync` claim made or trusted here (see §1) | Owning repo; truthfulness rule: local ledger ≠ remote success, never substitute a mock success (plan §13) |
| Branding/docs, legacy publishing | Edition sprint doc (§2 P5) is the live uCore record | Owning repos for brand/docs lanes |

## 6. Smallest useful slice + verification baseline

This pass (CP1 docs → CP2 tests) is the smallest complete change the plan
permits without operator decisions: P0 delta-assessment (this file) + delivery
order amendment + retirement negative-test extension. S4 (dead Developer
surface removal) is **not** executed — it is gated on D2. Deferred per plan
§15: P1 contract lock, Obsidian profile + AppFlowy cutover (sibling), Pandoc/
Docling/Quartz code, replacing `assemble_draft`, P5 GitHub/WordPress adapters,
P6 extraction, P7/P8 product releases, P9 Vendor deletion, Google `drive_sync`
truthfulness (sibling absent), surface screenshot baseline.

Baseline at pinned revision (preflight evidence, this session):

- `python3 scripts/check_home_path_policy.py` → `Home path policy: OK` (exit 0)
- `backend/.venv/bin/python -m pytest -q tests/test_development_retirement.py
  tests/test_dev_readiness_gate.py tests/test_binder_engine.py
  tests/test_intake_service.py tests/knowledge/` →
  **83 passed, 1 skipped**

## 7. Converter gap note (S5 — spec only, no code)

Current seam: `markdown_import_pipeline._CONVERTERS` maps
`markdown/md`, `text/txt`, `html`, `json` to pure-str→str functions returning
`ConversionResult(markdown, source_format, plugin_id)` (3 fields, lines 71-75).
`convert_content_to_markdown` falls back to `_convert_unknown` (fenced) for any
other declared format and to text on converter exception — silently. Binary
inputs reach the seam already mangled (latin-1 decode in `intake_service.py`),
so a DOCX/PDF fixture today yields a fenced blob of replacement characters,
not a loss report.

Future seam (when Pandoc/Docling work is authorised): converters must accept
bytes + declared format and return loss metadata; the receipt gains
`converter_version`, `converter_config`, `author` (populated or explicit
`unknown`), `publication_date` (or explicit `unknown`), `extraction_losses[]`,
`privacy`, `redistribution_status`. Named acceptance fixtures for that future
card: (a) a DOCX with a table + image → markdown with table preserved, image
relocated to assets, loss entry for tracked changes/footnotes; (b) a text-layer
PDF → heading structure recovered, loss entry for layout/columns; (c) an
encrypted/unsupported binary → original preserved, receipt states
`unsupported`, markdown absent (never a fenced latin-1 blob). No code in this
pass; fixtures are specified here so the follow-on card needs no re-derivation.

## 8. Operator decisions required before any follow-on implementation

- **D1 Scope:** assessment-only (this pass) vs assessment + S3 tests (done,
  CP2) vs + S4 decommission?
- **D2 Developer GET reads:** keep `/api/developer/repos/*` (+ conversations,
  operations/command-run reads, both cancel POSTs, `developer_operations.py` /
  NanoCoder) for an external MCP/CLI bridge, or remove routes + services?
  *This gates S4.* Note the S3 finding (§9): both cancel handlers currently
  resolve real managers — their safety depends entirely on D2's answer.
- **D3 Board:** accept reference reclassification (recommended; recorded in
  the delivery-order amendment) or Act umbrella after `60bc8`? Who moves the
  board row?
- **D4 Vault path:** adopt `~/Documents/Vault` wording in `README.md:18,30`
  (code + plan already agree; one-line doc fix, no migration)?
- **D5 Toolchain naming:** Antigravity (plan) vs VS Code Copilot/Cline
  (workspace `AGENTS.md`, README) in current docs?
- **D6:** label `assemble_draft` template output as a stub now (docstring/UI),
  pending the `791b3` durable-run successor?
- **D7:** HomeNook naming adopted in assessment text (done, C3) — confirm no
  rename work is wanted?

## 9. S3 result (negative-test audit, CP2)

What the extended suite proves on pinned code (see
`backend/tests/test_development_retirement.py`):

- **Route map (AST):** no POST/PUT/DELETE/PATCH binding exists anywhere under
  `/api/developer/` except the two cancels; `POST /api/developer/chat` and all
  `/api/dev-layer/*` mutations are absent; the only dev-layer bindings are the
  two retired GETs. (AST-level: `register_dev_layer_routes(app)` delegates to
  `dev_layer_api.py`, whose only bindings are the two GETs — verified in the
  same test by parsing that module too.)
- **Direct calls (mini-app):** `POST /api/developer/chat` → 405;
  `POST/PUT/DELETE /api/dev-layer/state` → 405; `POST /api/dev-layer/enable`
  and `POST /api/dev-layer/toggle` → 404. (405, not 404, because the retired
  GET paths exist — aiohttp answers method-not-allowed. The plan §5
  requirement "test direct calls to retired endpoints" is met; the retired
  *operations* are unreachable either way.)
- **Executor refusal (already covered, confirmed):**
  `test_dev_readiness_gate.py::test_developer_scope_is_retired` — developer
  scope raises `PermissionError` even with a healthy local provider. The
  extended suite re-asserts the refusal at the selector boundary with the
  health probe stubbed unhealthy, proving refusal precedes any provider
  contact.
- **Open decision documented (D2):** the two cancel POSTs and the GET repo
  reads remain live by design pending D2. The cancel handlers call
  `get_developer_operation_manager().cancel(...)` /
  `get_developer_command_manager().cancel(...)` — with an unknown id they 404
  via `KeyError`, but no test in this pass exercises a real manager (avoiding
  NanoCoder/runtime contact). Until D2 is decided, "cancellation only" is a
  routing fact, not a safety proof.

No gaps were recorded as xfail: every negative asserted here passes on current
code. Final focused-set result with S3 included: **89 passed, 1 skipped**
(retirement file alone: 9 passed — 3 pre-existing + 6 new); ruff clean on the
touched test file; `check_home_path_policy.py` OK. Frontend type-check/test are
not required by this pass (S4 not executed; `UCodeSurface.vue` untouched —
last change `630cb7b1`).
