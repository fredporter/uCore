# K07 — Remote/local repository and publishing alignment (first pass)

Status: first pass complete · 11 December 2026 · owner uCore Engineering · evidence for card `6579c` (K07 / C14).

Import key: `87c88fceb7734114ecb2`. Source plan:
`docs/plans/CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md` K07 / C14 line.
Board order: see the Delivery order amendment of this date — K07 is **After
`ec4f6`** (K03) and `a05d6` (K08) is **After `6efca`** (K04) and after K07.
This round ran after that edge was satisfied by code on `main`; it does not
re-run K03. Consolidation C01–C08 (closed) are not curated-programme C09–C14;
K07/C14 here is the curated-programme card, not backlog `6d43c` N06 /
`f1185` C08 closeout.

## What the card asked for

Compare active checkouts/branches/remotes, retain unrelated projects, archive
proven remnants with recovery manifests, finish protected app releases and
knowledge publication independently. SnackMachine is optional catalogue
tooling, not another Server; Google/Publish scaffolds do not claim deployment
until tested.

## Bounded first pass (what this round did)

Documentation/register alignment plus one dead-code removal. No new service,
store, scheduler, runtime publishing path, sibling-repo edit, archival move,
branch, worktree, or catalogue promotion was made. Live inventory was
read-only (`gh repo view`, branch/tag APIs, local `git status`/`rev-parse`/
`for-each-ref`); no `fetch`, push, or deletion was performed outside this
repository, and nothing was pushed from this repository in this round.

## Subtask 0 — live read-only inventory (2026-12-11T03:23Z)

Method: `git pull --rebase --autostash` in uCore (already up to date),
`git worktree list`, `gh auth status` (account `fredporter`, scopes include
`repo`), `gh repo view`, GitHub branch/tag/list APIs, and local read-only git
inspection in each sibling checkout. `git ls-remote` over HTTPS timed out in
this environment after 30 s, so remote heads were taken from the GitHub API
instead and are quoted verbatim below; no partial `ls-remote` result is
claimed.

Scope: the ten repositories named in
`frontend-vue/src/surfaces/system/GitHubCIPanel.vue` (`projectRepositories`),
plus retained/out-of-scope `wpmudev-agent`, the `fredporter` profile
repository, remote-only `bangle-io`, and remote-only `uCode2`.

| Repo | Local path | Branch / HEAD (local) | Remote `main` SHA (GitHub API) | Match | Dirty | Worktrees | Local branches | Remote heads |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| uCore | `~/Code/uCore` | `main` `12ff9bfcc34bba8193b10be4b2a26cfc1e7ba29c` | `12ff9bfcc34bba8193b10be4b2a26cfc1e7ba29c` | match | 0 | 1 (primary) | `main` | `main` |
| uCode | `~/Code/uCode` | `main` `c572d83a4b0c4b2a5d56876436659bc3594ae258` | `c572d83a4b0c4b2a5d56876436659bc3594ae258` | match | 0 | 1 | `main` | `main` |
| uCodePlus | `~/Code/uCodePlus` | `main` `f4cc9648e85f819803dfa5bea7e8d1a21dcd29b7` | `f4cc9648e85f819803dfa5bea7e8d1a21dcd29b7` | match | 0 | 1 | `main` | `main` |
| SonicScrewdriver | `~/Code/SonicScrewdriver` | `main` `9a3845058fdcbf5c636d0fd355572be5a87284da` | `9a3845058fdcbf5c636d0fd355572be5a87284da` | match | 0 | 1 | `main` | `main` + 5 dependabot branches (see subtask 1) |
| global-knowledge | `~/Code/global-knowledge` | `main` `3c4e54622fd050246b23f850271dfe2010cabcb4` | `3c4e54622fd050246b23f850271dfe2010cabcb4` | match | 0 | 1 | `main` | `main` |
| uCorePub | `~/Code/uCorePub` | `main` `d66ec6c48d0a38b666b74e25a8c34c9989a1c285` | `d66ec6c48d0a38b666b74e25a8c34c9989a1c285` | match | 0 | 1 | `main` | `main` |
| uCoreGoo | `~/Code/uCoreGoo` | `main` `74564ce72afdf0b62168b753881b8bba0a13dbb2` | `74564ce72afdf0b62168b753881b8bba0a13dbb2` | match | 0 | 1 | `main` | `main` |
| SnackMachine | `~/Code/SnackMachine` | `main` `91eb927d171e98ec1574733decf2da10d6aed511` | `91eb927d171e98ec1574733decf2da10d6aed511` | match | 0 | 1 | `main` | `main` |
| HomeNook | `~/Code/HomeNook` | `main` `e2cae2d198c9b7b747c28c8feb40beebc521a0f6` | `e2cae2d198c9b7b747c28c8feb40beebc521a0f6` | match | 0 | 1 | `main` | `main`; MIT licence recorded by GitHub |
| Groovebox | `~/Code/Groovebox` | `main` `d8bc03d3f2edb1e04208072861b774b44cd39821` | `d8bc03d3f2edb1e04208072861b774b44cd39821` | match | 0 in primary | **2** (primary + detached, see subtask 1) | `main` (+ detached `03e0964…` contained in `main`) | `main`; MIT licence recorded |
| wpmudev-agent | `~/Code/wpmudev-agent` | `main` `92f407774417c7b3475bc886dfca0cd13ecb4706` | `92f407774417c7b3475bc886dfca0cd13ecb4706` | match | 0 | 1 | `main` | `main` |
| fredporter (profile) | `~/Code/fredporter` | `main` `c3192510377350407d356334bfd7ec1dbea8f4b2` | `c3192510377350407d356334bfd7ec1dbea8f4b2` | match | 0 | 1 | `main` | `main`, pushed 2026-04-09 |
| bangle-io | _(remote only)_ | — | `4e589f9f07854c31d997f7211487429e2a6f9adb` | remote-only | — | — | — | `main`; **fork**, AGPL-3.0 |
| uCode2 | _(remote only; no `~/Code/uCode2` checkout)_ | — | `a175b74ef1e9a3ff73df1e2a01ac6eda868c295e` | remote-only | — | — | — | `main` |

All ten panel repositories and both additional local checkouts are on `main`
only, clean, single-worktree (Groovebox exception below), and at the same SHA
as their remote default branch. No repository is archived or a fork except
`bangle-io`. No `HomeNest` checkout exists on this machine (`~/Code/HomeNest`
absent; `HomeNook` is the current product — see `EXTENSION_REGISTER.md`).

GitHub `pushedAt` (verbatim, for staleness reading): uCore
`2026-12-11T03:21:49Z`, uCode `2026-12-11T01:09:41Z`, uCodePlus
`2026-12-02T05:55:39Z`, SonicScrewdriver `2026-12-09T01:01:52Z` (MIT),
global-knowledge `2026-12-09T16:18:35Z`, uCorePub `2026-12-10T12:16:42Z`,
uCoreGoo `2026-12-09T01:35:41Z`, SnackMachine `2026-12-02T05:41:19Z`,
HomeNook `2026-12-08T14:22:36Z` (MIT), Groovebox `2026-12-05T12:51:33Z`
(MIT), wpmudev-agent `2026-12-02T05:41:44Z`, fredporter profile
`2026-04-09T02:22:41Z`, bangle-io `2026-08-04T05:43:23Z` (fork, AGPL-3.0),
uCode2 `2026-09-12T15:02:17Z`.

Tags/releases: uCore carries version tags (`v4.13.1`, `v4.13.0`, `v4.12.0`,
`v4.11.0`, `v4.10.0`, …) and no GitHub Releases. SnackMachine carries one
archive tag (`archive/branches/2026-12-02/archive/cline-cbd94-capture`).
global-knowledge carries preservation/archive tags (subtask 1). uCode,
uCorePub and uCoreGoo carry no tags and no releases.


## Subtask 1 — remnant classification under the one-branch rule

No branch, worktree, checkout, or remote was deleted, merged, or archived in
this round. Every non-`main` ref found is classified here; disposition actions
belong to their owning cards with per-item operator approval.

- **uCore, uCode, uCodePlus, uCorePub, uCoreGoo, SnackMachine, HomeNook,
  wpmudev-agent, fredporter profile:** `main`-only locally and remotely.
  Compliant; nothing to do.
- **SonicScrewdriver remote dependabot branches (5):**
  `dependabot/github_actions/actions/checkout-7`
  (`e5bbe9a08c0eced321caa0af3e94185f27772bda`), `setup-go-7`
  (`a6d0d6973d4248372c9e071ce505bf2bff70faf0`), `setup-python-7`
  (`074eaafced85a24e05fc1570b651101abc485b15`),
  `softprops/action-gh-release-3` (`a1ea3f0bac9a3cce19bda05fa4032432599b27df`),
  `dependabot/pip/cli/setuptools-gte-84.2.1`
  (`1a9541e9a0729eaf5f4cf575e94049067b0b1b93`). Each is 1 ahead / 47–70 behind
  `main` (diverged, GitHub compare API). Disposition: **merge-forward or
  delete candidates in the SonicScrewdriver owner repo** — recorded here as
  inventory input only; this round edits no sibling repository.
- **Groovebox detached worktree:** `~/.cline/worktrees/3f238/Groovebox` at
  detached `03e0964b914b20abead70cd2220ddba92a49c7df`, which is contained in
  `main` (`git branch --contains` → `main`), i.e. no unique commit. The
  worktree itself is dirty (`M .tasker.dev-flow.yaml`, deleted built asset,
  …). Disposition: **delete candidate only after the dirty files are inspected
  by the Groovebox owner** — the dirty state, not the commit, is the risk.
  Recorded; not removed here (outside this repository, and removal is
  destructive).
- **global-knowledge preservation refs — retained, no pull/merge.** Local
  `main` is the only branch; the recovery history now lives in tags, present
  locally and remotely: `preserve/canon-local-main-2026-11-24`,
  `preserve/contributor-corpus-2026-11-26`, and
  `archive/branches/2026-12-02/{preserve/local-2026-11-10,
  preserved/installed-baseline-2026-11-09, recovery/consolidation-2026-11-10,
  plan/selective-canon-reconciliation, plan/c02-divergence-record-2026-11-24,
  canon/tranche-2-2026-11-27, canon/curation-tranche-1-2026-11-26,
  candidate/contributor-corpus-2026-11-26}`. There is still no common ancestor
  to merge; selective canon delivery remains `7e8b4` C02 work. No force-push,
  ever.
- **Retained/out-of-scope (explicit):** HomeNest (no checkout; superseded by
  HomeNook), Groovebox (retained product; only its detached worktree is a
  disposition candidate), wpmudev-agent, the `fredporter` profile repository,
  remote-only fork `bangle-io`, and remote-only `uCode2`. None is archived,
  deleted, or merged by this card.
- **`f919b` precedence:** K07's inventory above is the input to `f919b`
  (Merge 11 branches to main, Act 5). No remnant archival/merge decision in
  this round precedes this disposition; read-only inventory was not blocked.

Any future archival move requires a recovery manifest (SHAs, untracked hashes)
and the register's five-part archival gate (`docs/EXTENSION_REGISTER.md`,
Archival gate). None was performed here.


## Subtask 2 — app-release (source) alignment

**Source publication in-repo:** `.github/workflows/ci.yml` has three jobs —
Planning Governance, Backend Tests, Frontend Build — on push/PR to `main`.
The sprint's release gate (`CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md`,
Release and rollback gates) is *repository → checks → protected PR → required
CI → reviewed merge → versioned artifact → clean-install smoke*, with content
edition publication independent. The C03 handover already reconciled this
with the one-branch rule: no Mission-led branch, planning published on `main`,
remote head qualified by SHA, “push is not the qualification.”

**Branch protection — recorded honestly, not claimed:**
`gh api repos/fredporter/uCore/branches/main/protection` returns HTTP 404
“Branch not protected”, and `repos/fredporter/uCore/rulesets` returns `[]`.
So at inventory time uCore `main` has **no branch-protection rule and no
ruleset**: there is no required-CI check, review requirement, or force-push
restriction enforced by GitHub. CI runs on push/PR, but nothing compels it.
Changing that is a GitHub-side operator decision (who holds admin, whether
“protected” means required-CI + reviewed PR to `main` or direct-push with a CI
receipt per the C03 precedent, and any signing/versioned-artifact rule). This
round records the state verbatim and changes nothing GitHub-side. No entry was
promoted to reviewed/installable because of this pass.

**Catalogue gaps (unchanged, still `discovered-unqualified`):** in
`config/app-catalogue.json`, `ucore-publish`, `ucore-google` and
`snackmachine` each carry licence `unknown`, `version: null`,
`signature: null`, and the note “Not installable until its release is
reviewed.” That matches the register: `ucore-google` “Studio operations
qualify separately”; `ucore-publish` “cloud delivery stays unqualified”;
`snackmachine` “Managed artifact installation and cleanup still need
end-to-end validation”, `retained-pending-qualification`, no manifest. No
promotion is made here; licence/version/digest/signature review belongs to the
owning repos, and installable execution also waits on `22c21` A02 / `40b08` A03.

**SnackMachine wording drift found and fixed:** `CONTEXT.md` described
SnackMachine as “Snack registry, scheduler, spool, MCP knowledge conduit”
pointing at `uDosGo/snackmachine` — an older Server-shaped description that
contradicts the register/catalogue position (optional catalogue tooling,
`discovered-unqualified`, not installable, no manifest). `CONTEXT.md` now
records the register position and points at the register. The catalogue
description (“Standalone action runner and Apple activity capture”) is the
owner-repo product description and was left as recorded; it does not claim a
Server role.


## Subtask 3 — knowledge-publication alignment (independent of subtask 2)

Capability → owner repo → in-repo evidence → external evidence still needed →
claim allowed:

| Capability | Owner | In-repo evidence (this repo) | External evidence still needed | Claim allowed |
| --- | --- | --- | --- | --- |
| Local Binder/Tomb fixture compile | uCore (`backend/app/services/publish_service.py`, fixture-only) + `backend/app/api/publish_api.py` (`POST /api/publish/binder`, Wizard/owner-gated, registered in `routes.py`) | `backend/tests/test_publish_binder.py` (fixture compile, private front-matter stripped, missing/malformed refused) | Real (non-fixture) binder qualification in uCorePub flow | Fixture compile only; no deployment claim |
| Knowledge-edition install (stage/verify/activate/rollback) | uCore (`backend/app/knowledge/editions.py` + `backend/app/api/knowledge_editions_api.py`, `manage_knowledge_canon` gate, `allow_canon` exception, prior edition retained under `UDOS_HOME`) | `backend/tests/knowledge/test_editions_install.py` | Disposable-Public install, browser walkthrough and recovery record (`docs/plans/KNOWLEDGE_COMPLETION_SPRINT.md`) — K03/`ec4f6` evidence, not K07 witness | Install contract shipped; K5 disposable-Public record still owed by `ec4f6` |
| Runtime docs deploy | uCore (retired in-repo) | `backend/app/services/docs_publish.py` `deploy_site` returns `runtime_deployment_retired`; POST docs publish 410; `execute_git` rejected before writing (`backend/app/api/user_workflow.py`, test in `test_docs_publish.py`); export confined to Vault/Shared | External maintainer publishing (C03 precedent) | **No runtime deployment** — 410 is the shipped behaviour |
| Edition compile (uCore-Publish compiler) | uCorePub (`98110` C01 track) | Register row only: “Local edition builds are covered; cloud delivery stays unqualified” | uCorePub remote/local alignment evidence from its own board (`98110`) | Local builds covered; cloud delivery unqualified |
| Live starter-collection URLs | External hosts (udo.guide / udo.place) | Claimed live in `docs/plans/EDITION_PUBLISHING_SPRINT_2026-11-11.md` (“Five editions … returned HTTP 200 on both hosts”); unverifiable from this snapshot in this round | Live re-verification by the publishing owner | Recorded as an **external claim owed**, not re-verified here |

No scaffold claims deployment: Google/Publish entries stay
`discovered-unqualified`, runtime docs deploy stays 410, and the local export
path is not cloud deployment (`docs/guides/EDITIONS_AND_PUBLISHING.md`).

## Subtask 4 — scaffold-honesty sweep

Caller inventory (`git grep` over tracked files):

| Candidate | Callers found | Classification |
| --- | --- | --- |
| `backend/app/api/github_ci_trigger.py` | **None.** Only self-references (`trigger_ci` / `wait_for_latest_run`); `git grep` excluding the file itself exits 1. Shells out to `curl` with `GH_TOKEN`; `__main__` example names the wrong org (`fredbook/SonicScrewdriver` vs `fredporter` everywhere else). | **Dead — removed** in its own checkpoint commit. |
| `backend/app/services/distribution_system/` (`DistributionSystem`, `package_manager.py`) | Self-contained: imported only within the package; no backend/frontend/scripts caller outside it (other `package_manager` hits are the separate `backend/app/services/package_manager/` used by installer-fail-closed tests). Reads `vendor/sources.yaml`. | Live-but-unqualified second pull/install path beside the A01 catalogue (`backend/app/services/app_catalogue/`). **Deferred** to its own card under A01 alignment; not touched here. |
| `vendor/sources.yaml` | Referenced by `distribution_system.py`, `scripts/setup.sh`, `scripts/vendor_sync.sh`, `CONTEXT.md`, `vendor/README.md`. Still points at `uDosGo/*` and lists GitHub-archived `udos-budget`/`udos-agents`/`udos-identity`. | Stale distribution pointers. **Recorded, not fixed** — overhaul deferred with `distribution_system` above. |
| `backend/app/api/publish_api.py` | Registered in `backend/app/api/routes.py` (`register_publish_routes`); covered by `test_publish_binder.py`. | Live, fixture-scoped, Wizard-gated. Retained as qualified-for-fixture only (subtask 3 table). |

Removal check for the dead helper: after deletion, `git grep` shows no
dangling import, and backend test collection plus the focused suites below
still pass (run in this round; results recorded at closeout). If an external
uFlow step outside this repository called it by path, that step has no in-repo
evidence and must be re-pointed; no such step was found in this repository.

## Subtask 5 — register/catalogue drift

Drift found: only the `CONTEXT.md` SnackMachine line (subtask 2) — fixed.
No register row or catalogue entry changed disposition, so
`docs/EXTENSION_REGISTER.md` and `config/app-catalogue.json` are untouched in
this round; their drift gates (`check_extension_register.py`,
`check_app_catalogue.py`, `validate_extension_manifests.py`) are run below and
must exit 0. The delivery-order board-edge correction (K07 After `ec4f6`, K08
After `6efca` + K07) is recorded in
`docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md` (amendment of this
date).


## What is not claimed (closeout)

- No branch protection, required-CI, or reviewed-merge gate exists on uCore
  `main` today (404 / `[]` above). “Protected release” remains an operator
  decision; this pass does not claim it.
- No catalogue entry was promoted to reviewed/installable. `ucore-publish`,
  `ucore-google`, `snackmachine` (and every other `discovered-unqualified`
  entry) stay unqualified pending owner-repo licence/version/signature review
  and A02/A03 execution work.
- No archival move, branch deletion, worktree removal, or remote archival was
  performed. SonicScrewdriver dependabot branches and the Groovebox detached
  worktree are inventory dispositions for their owner cards; `f919b` consumes
  this inventory.
- No canon/Publish alignment is claimed closed: remote truth for
  global-knowledge (`7e8b4` C02) and uCorePub (`98110` C01) lives in those
  sibling repositories. Their `main` SHAs are recorded above; their boards own
  the evidence.
- Live udo.guide/udo.place editions and the disposable-Public K5
  install/browser/recovery record are external evidence owed by `ec4f6` /
  their publishing owner; not witnessed here.
- `distribution_system` / `vendor/sources.yaml` overhaul, cloud/Google/Publish
  deployment adapters, WordPress transport, global-knowledge selective canon
  delivery, and GitHub protection/signing policy are all deferred (see the
  sprint plan evidence bullet).

## Verification (run in this round)

Recorded at closeout in the K07 evidence bullet of
`docs/plans/CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md`. Commands:

```bash
python3 scripts/check_home_path_policy.py
python3 scripts/check_extension_register.py
python3 scripts/check_app_catalogue.py
python3 scripts/validate_extension_manifests.py
python3 scripts/check_documentation_guides.py
bash scripts/validate_planning_governance.sh
backend/.venv/bin/python -m pytest -q \
  backend/tests/test_docs_publish.py backend/tests/test_publish_binder.py \
  backend/tests/knowledge/test_editions_install.py \
  backend/tests/test_home_path_policy.py backend/tests/test_app_catalogue.py
git diff --check
```

`scripts/check_all.sh` hard-codes sibling `~/Code/global-knowledge/bin/*.py`
steps (maintainer-machine coupling, absent from CI); any skipped/failed step
is recorded honestly per the C03 precedent rather than counted as a pass.

