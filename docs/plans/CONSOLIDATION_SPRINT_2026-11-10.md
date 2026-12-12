# Consolidation sprint — 2026-11-10

Status: closed; C01–C08 delivered, local qualification recorded, live-provider/release gates remain with the parent backlog. Owner: external Wizard/maintainer.
Authority: existing curated-applications backlog and bundled uFlow; this is a delivery plan, not a second task engine.

## Outcome and boundaries

Complete the repository, extension and documentation consolidation identified in REPOSITORY_ASSESSMENT_2026-11-10.md. Preserve source history and user material. Keep existing product owners; introduce no repository, service, environment or runtime state. This Markdown plan shares uCore's source lifecycle and negligible storage budget; remove/archive it through normal Git history after closeout. Live account migrations and broader application-platform implementation remain governed by the parent backlog.

## Ordered work

| ID | Owner | Deliverable | Completion evidence |
| --- | --- | --- | --- |
| C01 | uCore-Publish | Remove fabricated cloud success and readiness | Configured/unconfigured regression tests pass; no invented remote receipt. Implemented, awaiting publication. |
| C02 | global-knowledge maintainer | Recheck divergent commits and untracked assets; preserve and reconcile on a reviewed branch | Recorded SHAs, untracked inventory/checksums and recovery reference; reviewed content decisions; no blind reset/pull or installed canon writes. |
| C03 | uCore maintainer | Publish current planning and Mission-led branch | Tests/checks recorded, remote branch matches local SHA; review/merge qualification distinct from push. |
| C04 | uCore plus extension owners | One extension disposition register using existing registry contracts | Google, Publish, Vector, SnackMachine and uCode2 each have owner, capabilities, dependencies, qualification, lifecycle, budget and removal procedure; overlaps resolved without duplicate engines. |
| C05 | uCore | Correct documentation-mirror sources for bundled uFlow/knowledge | Fresh-install source discovery and missing optional repositories tested; reading/refresh preserved, no repository write-back. |
| C06 | Product documentation owners | Consolidate task-focused user guidance under uDos Documentation | Source/destination/provenance inventory; canonical guides and redirects; broken-link check; uCode curriculum and restricted maintainer reference retain their owners. |
| C07 | Product owners | Correct stale descriptions and unsupported capability claims | Sonic hardware-revival description, HomeNest scope and family/extension links audited; claims match qualified behavior. |
| C08 | uCore maintainer | Closeout and handoff | Changed-product checks pass, path policy passes for path changes, remote SHAs recorded, remaining parent-backlog work explicitly linked. |

C02 precedes corpus cleanup. C04 precedes archival decisions. C05 and C07 can proceed independently after source inspection. No repository/archive deletion is required by this sprint. Remote publication never implies release certification.

## Integration with existing programme

Workspace W01–W06 remain in WORKSPACES_AND_VAULT_GOVERNANCE_2026-11-10.md. Role/Drone enforcement and curation/edition delivery remain K09/K14/K10/K12/K03 in CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md. This sprint reconciles foundations and documentation rather than declaring those features complete.

## Validation record

Kickoff: uCore-Publish unittest suite: six passed; both repositories' whitespace checks passed. No live provider writes, vault moves or canon changes performed. Existing uCore feature commits retain their earlier validation records; this planning pass does not re-certify those features.

C02 started: fetched upstream; histories have no common ancestor. Both tips retained and four untracked files committed on a local recovery branch. See GLOBAL_KNOWLEDGE_RECONCILIATION_2026-11-10.md. Selective corpus comparison and provenance review remain open; no installed canon changes.

C02 comparison checkpoint: 518 local-only paths, upstream VERSION only, differing README; full object inventory and content holds recorded in GLOBAL_KNOWLEDGE_RECONCILIATION_2026-11-10.md. Tomb semantics and unsupported runtime claims require revision before selective delivery.

C02 selective delivery proposal prepared on global-knowledge branch `plan/selective-canon-reconciliation`, based on upstream. Includes edition plan plus revised README, layering, host reference and container contracts; historical corpus/assets remain on the recovery branch. Removed stale Tomb meaning, fixed model recommendations, fabricated implementation guarantees and unmeasured capacity promises. Relative Markdown links, whitespace and uCore home-path policy pass. No installed baseline changes or release certification; content/edition approval and publication remain open.

Addendum, 11 December 2026 (C02 tracking pass `7e8b4`): the proposal branch was archived 2026-12-02 as tag `archive/branches/2026-12-02/plan/selective-canon-reconciliation` at `5ef7c6b09bae522000424a12457ae42ae50e1e7a` (`1b19557` is its ancestor; it was not merged to GK `main` at `3c4e54622fd050246b23f850271dfe2010cabcb4`), and the recovery history is preserved in remote tags, not only locally — see the addendum in `GLOBAL_KNOWLEDGE_RECONCILIATION_2026-11-10.md` and `docs/handovers/C02_GLOBAL_KNOWLEDGE_TRACKING_2026-12-11.md`. Content/edition approval and publication remain open; the content holds above are unchanged.

C05 complete locally: default documentation-mirror roots now reference uCore, uCode and uCode+, removing retired sibling uFlow/uKnowledge assumptions. Bundled service documentation remains under uCore; optional missing roots remain tolerated. Existing extension discovery and read-only/writeback boundaries are preserved. Twelve mirror tests pass, including fresh-install/missing-optional coverage; home-path policy and whitespace checks pass. C04 remains open: SnackMachine README assigns packaging metadata/catalogs to the extension and queue/lifecycle to uCore; uCode2 describes spatial conversion. Runtime manifest/dependency and install/removal qualification are still required before a disposition decision.

C08 closeout: C01–C05 were delivered in PRs #43 (`55e7da7`) and #46 (`144e1fa`); C06 landed at `110743f` and C07 at `0ea555b`, the pre-closeout `origin/main` tip. This closeout commit becomes the new `origin/main` tip; its own SHA is captured in the round handoff because a commit cannot contain its own hash. Changed-product checks pass for this documentation-only change: planning governance, home-path policy (full and `--diff-stdin`), documentation guides and redirects, extension register and documentation non-regression were run against the branch. No source, path or runtime change is introduced, so the path policy records no new path. The full backend, frontend, build and action-audit suites recorded above remain the qualification for the delivered product; the docs non-regression gate currently reports two pre-existing runbook findings (`Stop-the-line bundle is required` and `validate_legacy_settings_cleanup.py` were removed from `docs/specs/AUTONOMOUS_DEV_ROUNDS_RUNBOOK.md` in `e8c1223`) that predate and are unrelated to this closeout.

## Extension disposition

These packages remain with their current owners. Installation, budgets and removal apply only where the named component is actually enabled. The existing extension registry remains the discovery contract.

| Package | Ownership and dependencies | Lifecycle and budget | Qualification |
| --- | --- | --- | --- |
| uCore-Google | Optional Google Studio bridge. Manifest depends on ucore-core and ucore-secrets. uCore owns Google Workspace connections and Drone grants. | Opt-in extension discovery and Google credentials. Review provider usage and local mirrors before enabling. Remove the extension from discovery and its owning environment after disabling consumers. Review credentials and mirrored content separately. | Qualify Studio operations independently from Workspace sync. |
| uCore-Publish | Optional edition/export package. The publishing manifest declares /api/publishing. | Build selected editions with explicit destinations. Budget output and temporary storage per edition. Remove package/discovery entry after migrating consumers. Keep exported editions according to owner retention. | Local publishing tests cover the adapter's unavailable state. WordPress transport remains open. |
| uCode+ | Optional Rust vector engine and Python binding. Manifest declares /api/vector. | Build/install only for consumers that need conversion. Account for toolchain, build artifacts and generated assets. Detach consumers before removing discovery and package artifacts. | Qualify packaging and conversion on supported targets. |
| SnackMachine | Optional package catalog and install metadata. uCore owns host execution and bundled uFlow owns scheduling. | Use the package's environment for catalog tooling. Budget installed artifacts per package. Remove via the owning package contract after reviewing dependencies, scheduled consumers and retained content. | Managed artifact installation and cleanup need end-to-end validation. |
| uCode2 | Experimental spatial converter and voxel export CLI. uCode owns BBC BASIC and GridCore. | Run on demand in its owning environment. Budget generated voxel assets per export. Remove optional integration and package after checking launcher/route consumers and preserving exports. | Keep experimental. Qualify extension lifecycle before wider distribution. |

C04 disposition and C06 task-oriented documentation are recorded here and in the uDos Documentation index. C07 source review confirms Sonic's current scope is diagnostics, explicit intake and offline lookup. HomeNest's first release is Linux Steam gaming and media. Historical product claims remain in their archive context.

## Closeout evidence

- Remote SHAs: C01–C05 were delivered in PRs #43 (`55e7da7`) and #46 (`144e1fa`); C06 is `110743f` and C07 is `0ea555b`, the pre-closeout `origin/main` tip. This C08 closeout commit becomes the new `origin/main` tip; its own SHA is recorded in the round handoff because a commit cannot contain its own hash.
- C01 and C05 are delivered. C02's selective proposal is published on Global Knowledge branch `plan/selective-canon-reconciliation` at `1b19557`. The recovery branch and broader corpus remain local for provenance and distribution review.
- Addendum, 11 December 2026 (C02 tracking pass `7e8b4`): "remain local" is superseded — the recovery/proposal history is preserved in remote tags (`archive/branches/2026-12-02/…`, including the proposal tip `5ef7c6b…` descending from `1b19557`, never merged to GK `main` `3c4e546…`); provenance/distribution review of the broader corpus remains open. Evidence: `docs/handovers/C02_GLOBAL_KNOWLEDGE_TRACKING_2026-12-11.md`.
- C04 and C06 have a disposition register and a canonical task guide. Package lifecycle qualification and archive-wide provenance review remain follow-up work.
- C07 GitHub descriptions for SonicScrewdriver and HomeNest now match their active product scope. The knowledge and publishing validation scripts use bundled uCore and the current uCore-Publish repository.
- Final local qualification passed with 770 backend tests against disposable roots, 164 frontend tests, production build, 917 action controls with zero unresolved handlers, six publishing tests, route contracts, extension manifests, packaging smoke, planning governance and home path policy. The build reports large chunks and a redundant dynamic import.
- Changed-product checks for this documentation-only closeout pass: planning governance, home-path policy (full and `--diff-stdin`), documentation guides and redirects, extension register and documentation non-regression. No path change is introduced. The docs non-regression gate's two findings are pre-existing runbook gaps from `e8c1223`, unrelated to this closeout.
- Remaining parent-backlog work, explicitly linked: [CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md](CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md) (K09/K14/K10/K12/K03); [WORKSPACES_AND_VAULT_GOVERNANCE_2026-11-10.md](WORKSPACES_AND_VAULT_GOVERNANCE_2026-11-10.md) (W01–W06); and [final qualification rounds](WORKSPACE_COMPLETION_SPRINT_2026-11-10.md#final-qualification-rounds) (live Google/Apple/WordPress, Linux native adapters, remote Drone enrollment, independent profile auth, optional package lifecycle).
- Release follow-up covers the disposable live Google and Apple rounds, populated Workflow layout checks, authenticated local profile switching and remote Drone enrollment. Linux native adapters, WordPress transport and optional package lifecycle certification remain open. See [final qualification rounds](WORKSPACE_COMPLETION_SPRINT_2026-11-10.md#final-qualification-rounds).

## Addendum, 11 December 2026 (C04 verification pass `a80a9`)

This addendum reconciles the self-contradiction between line 41 ("C04 remains
open… runtime manifest/dependency and install/removal qualification are still
required before a disposition decision") and the C08 closeout record above
(lines 43/64: "C04 and C06 have a disposition register… delivered in PRs
#43/#46") with this plan's Status line ("C01–C08 delivered"). Both statements
describe the same deliverable at different times: the register shipped
2026-12-10 (`docs/EXTENSION_REGISTER.md` + `scripts/check_extension_register.py`),
and line 41's "remains open" referred to the still-owed runtime qualification
(SnackMachine end-to-end install/cleanup, uCode2 manifest declaration), which
remains open as named follow-on work below — it was never a claim that no
register existed. The register is the sole disposition authority for C04;
contradictory prose here is superseded by it. This C04 pass (2026-12-11)
corrects the register's `ucode2` row, adds the missing `ucode2` catalogue entry
(47→48), records the Publish/Vector/SnackMachine overlaps, and extends the
checker to cross-check register↔catalogue. Evidence:
`docs/handovers/C04_EXTENSION_DISPOSITION_2026-12-11.md`. Note on labels: this
card is consolidation C04 (`a80a9`, 2026-11-10 sprint) only; the curated
programme's reuse of "C04" (`A01/C04`, `A06/C04`) is a different card.

## Addendum, 12 December 2026 (consolidation umbrella `38478` disposition)

This dated addendum closes the remaining stale-prose contradictions in this
plan without rewriting history. It supersedes the two lines named below;
the C04 addendum above (11 December 2026) already reconciled line 41
against lines 43/64, and the `7e8b4` addendum (line 63) already superseded
the first half of line 62. Reading order for contradictions: dated
addenda win over the prose they name, and `docs/EXTENSION_REGISTER.md` is
the sole disposition authority for C04.

- **Line 41 vs Status/lines 43, 64:** "C04 remains open" was never a claim
  that no register existed. The register shipped 2026-12-10 and is the
  sole C04 disposition authority; the open remainder is runtime
  install/removal qualification for SnackMachine and uCode2 only (named
  follow-on, below). No contradiction remains once line 41 is read as
  referring to that qualification.
- **Line 62 "remain local":** superseded. The proposal branch was archived
  2026-12-02 as tag `archive/branches/2026-12-02/plan/selective-canon-reconciliation`
  at `5ef7c6b09bae522000424a12457ae42ae50e1e7a` (`1b19557` is its ancestor;
  neither was merged to GK `main` `3c4e54622fd050246b23f850271dfe2010cabcb4`),
  and the recovery history is preserved in remote tags. Provenance and
  distribution review of the broader 518-path corpus remains open.
  Evidence: `docs/handovers/C02_GLOBAL_KNOWLEDGE_TRACKING_2026-12-11.md`.
- **C08 / `f1185`:** shipped as `eda480e68f5163b06a7a902d69b38eb280cb3dbc`
  (2026-12-05), completing the C01–C08 evidence chain on `main` (C04
  verification `a80a9`, C06 `110743f`, C07 `0ea555b`, N06 `6d43c` at
  `acb9065d` + `a15cab96`). The umbrella card `38478` is therefore
  dispositioned as **Done/Reference after `f1185`** (mirroring `4a28b` and
  the Bangle umbrella `67f9a` precedents): it stays listed under
  "Sprint narratives … are references, not work" in
  `docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md`, closes only
  after `98110` + `7e8b4` + `2a4bc` + `6d43c` + `f1185` carry their
  evidence (all present in this snapshot), and is not a predecessor of
  any downstream card. Full inventory:
  `docs/handovers/CONSOLIDATION_CLOSEOUT_2026-12-12.md`.

## Addendum, 12 December 2026 (C02 re-verification pass `7e8b4`, S4)

Dated addendum only; the 11 December `7e8b4` addenda above already
superseded the stale "remain local" line (line 62) and the proposal
record, and stand unchanged. Evidence:
`docs/handovers/C02_GLOBAL_KNOWLEDGE_TRACKING_2026-12-11.md`
(12 December addendum, live read-only verification
2026-12-12T02:00:22Z).

- GK `main` advanced after the 11 December pass to
  `f93e696384cdb27500dc85a3ace715532390cd5c` (local = remote,
  `pushedAt 2026-12-11T12:06:20Z`): three revival commits touching
  only `_index.json` and `learn/revival/*`. Recovery/proposal tags are
  unchanged and still remote; the proposal (`1b19557` →
  `5ef7c6b09bae522000424a12457ae42ae50e1e7a`) is still not merged to
  GK `main`, and there is still no common ancestor with the local
  line.
- No blind reset/pull, no installed-canon writes (S4): this pass was
  read-only toward global-knowledge (no fetch/push/pull/merge/reset/
  delete, no GK edit) and wrote no installed canon; the installed
  baseline under `~/Public/global-knowledge` was stat-checked only.
  Content/edition approval, 518-path provenance review, revision of
  the three held specs, and the K1–K5 production gate remain open
  elsewhere and are not claimed by C02.

## Addendum, 12 December 2026 (C04 re-verification pass `a80a9`, S4)

Dated addendum only; the 11 December C04 pass and the 12 December
umbrella disposition above stand unchanged. This resumed round
(pinned `fd3e2aaa25a64244d835036c6a7889130619f651`, clean `main`,
read-only verification at 2026-12-12T02:03:37Z) re-ran S0–S3 and found
**no drift**: `docs/EXTENSION_REGISTER.md` remains the sole C04
disposition authority (11 rows, no blank cells; `none` explicit), and
no register, catalogue, checker or test change was needed.

- S0/S1 (siblings read-only, none modified): Google `ucore-google`
  unchanged at `74564ce72afd…`; Publish `ucore-publish` advanced
  `d66ec6c48d0a…` → `392e7a6befc1…` with manifest unchanged (plugin,
  `/api/publishing`, v0.1.0; the Publish row's uCorePub evidence now
  also covers the C01 transport/acknowledgement pinning commits);
  Vector `ucode_plus` unchanged at `f4cc9648e85f…`; SnackMachine
  unchanged at `91eb927d171e…` with no `ucore-extension.json`
  (three presences re-confirmed: in-tree `backend/snackmachine/`,
  vendor pin, sibling repo); uCode2 still remote-only (no local
  checkout, no manifest). uCoreMac advanced to `7ff944c29844…` with
  manifest unchanged (plugin, `/api/mac`); HomeNook, SonicScrewdriver
  and uCoreLinux unchanged; uCode/Groovebox still manifest-less.
  Overlaps stand as recorded 11 December (Publish in-tree fixture vs
  extension route; Vector in-tree `/api/vector`+`ucode_plus/` vs Rust
  `uvcore`; Sonic `sonic` ↔ catalogue `sonicscrewdriver` alias).
- S2 (catalogue): `config/app-catalogue.json` now holds 53 entries
  (10 applications + 43 skills; 9 `discovered-unqualified`, incl.
  `ucode2` added 11 December, and 44 `reviewed`) — growth since the
  11 December 48 is skill entries only; application ids agree with
  the register under the documented alias/explained sets
  (catalogue-only `ollama`; register-only `ucore-mac`/`ucore-linux`).
  Guide counts in `OFFLINE_MODELS_APPS_AND_SKILLS.md` already read 53.
- S3 (drift gate): `python3 scripts/check_extension_register.py` and
  `python3 scripts/validate_extension_manifests.py` both exit 0;
  `backend/tests/test_extension_register.py` 16 passed.
  `manifest.py`/`registry.py`/`capability_requirements.json` untouched.

Placement and edges are unchanged and reaffirmed here (full record in
`UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md`, 12 December C04
amendment): Wave 3 — consolidation closeout, physical Act 6 slot
between `7e8b4` (Act 5) and `202a4` (Act 7), **no rows moved**;
`a80a9` After `98110` (hard-evidence — closure waits on the `98110`
board disposition or its recorded PR evidence) and After `7e8b4`
(disposition-only, satisfied-by-physical-order); A-series entry
conditions (`688d3`/`22c21`/`40b08`/`1683f`) already satisfied-by-code;
`a80a9` → `c68be` C05 → `1a80a` C06 → `6d43c` N06 → `f1185` C08 (plus
`a80a9` → `2ecec` C07 → `6d43c`) as recorded in Wave 3 — operator to
confirm the live labels/columns before creating any edge; `90aa6`/
`2c647` soft After `a80a9`; `6579c` satisfied-by-consumption; `38478`
Done/Reference After `f1185`, not directly After `a80a9`. Act-number
drift stands (11 December amendment says Act-8 slot; live board says
Act 6) — the operator confirms the live position; precedent is
record edges only. Deferred follow-ons are unchanged (owner-repo
manifests, in-tree/vendor retirement, `/api/vector` registrar move,
promotions, archival gate, live qualification, branch protection);
none is claimed by this pass.
