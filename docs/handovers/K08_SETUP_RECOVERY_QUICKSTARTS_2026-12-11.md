# K08 / C10 — Setup and recovery quickstarts (handover)

Card `a05d6` (import key `aec71338ba42253a1e61`). Docs-only consolidation on
`main`: no runtime, installer-script, or UI code changed;
`UCodeSurface.vue` untouched; no Documentation-surface code change (the
Documentation reader discovers `docs/guides/` from the filesystem tree — no
hard-coded guide list exists, verified in `documentationNav.ts`).

## Operator decisions recorded (no answers attached to this round)

The round arrived without answers to the plan's §6 questions, so the plan's
recommended defaults are recorded here explicitly — the same convention as the
K04 handover:

1. **Sequencing:** implement now. The After edges are satisfied by shipped code
   in this snapshot: `ec4f6` K03 edition install contract shipped **and** its
   K5 disposable-Public record exists (`613cac8`,
   `docs/plans/KNOWLEDGE_K5_RELEASE_RECORD_2026-12-11.md`, with named skips);
   `6579c` K07 first pass shipped 2026-12-11; `6efca` K04 fixture proof
   shipped. Board disposition of `6579c` leaving Review remains a board
   action, not a docs claim.
2. **Supported install path:** `git clone` + `scripts/setup.sh` is the sole
   supported beginner path. `bootstrap.sh`/`install.sh` are documented as
   maintainer/unverified with their hazards flagged, not presented as equal.
3. **Claim ceiling approved as the shipped truth** (see claim table below).
4. **Filenames/audience split** as planned; maintainer guides stay in
   `docs/guides/` but labelled, rather than moved.
5. **Guard scope:** docs + the minimal subtask-7 checker extension.
6. **Live evidence:** none run or claimed. Guides ship labelled fixture-proven
   / pilot-pending / unqualified where that is the truth.
7. **Qualification scope:** macOS (Apple Silicon) for the install guide;
   Linux/Sonic explicitly separate and unqualified-live.

If the operator rules differently on any point, the affected guide wording —
not the underlying facts — is what changes.

## Claim → source table (subtask 0, verified against this snapshot)

| Claim used in the guides | Source |
| --- | --- |
| Catalogue holds 47 entries: 1 reviewed app (Ollama, provided-by-host), 8 `discovered-unqualified` apps, 38 reviewed skills | `config/app-catalogue.json` (counted this round); `scripts/check_app_catalogue.py` exits 0 |
| Installing Ollama through the catalogue is refused — no second copy beside the host's | `backend/app/services/app_catalogue/installer.py` (`_refuse_uninstallable`), surfaced as HTTP 409 by `catalogue_api.py` |
| App installer stages/verifies/rolls back under `UDOS_HOME/apps/<id>`; it does not execute (A02) | `installer.py` module docstring + refusal paths |
| App removal is refused, `DELETE /api/catalogue/{id}` → 501 `not-implemented` | `installer.py refuse_removal()`; `catalogue_api.py handle_catalogue_delete` |
| Skills are host-provided; enable/disable persists in `$UDOS_HOME/skill-state.json`; drafts show `validation: not-run` | `backend/app/skills/state.py`; refusal text in `installer.py`; `SkillsSettingsPanel.vue:44` |
| Live model inventory is the single Ollama read model; reviewed packs are `[]` until Wizard seeds | `local_assistant.inventory()` / `reviewed_packs()` |
| Model pulls are durable jobs (restart-resume, attempts cap 3, bytes resumed server-side by Ollama), visible in the unified Queue | `model_download_jobs.py` (MAX_ATTEMPTS = 3); `unified_queue.py` KINDS incl. `model-download`/`roundtable` |
| Sync: fixture proof only (1 Reminders list push+pull, 1 Contacts group pull-only); live pilot operator-pending; global `qualified: False` | K04 handover 2026-12-10; `capabilities.py:267,279` |
| Edition install contract shipped; K5 disposable rehearsal recorded with named skips; K1–K5 gate open | K07 handover subtask 3; `docs/plans/KNOWLEDGE_K5_RELEASE_RECORD_2026-12-11.md` |
| Runtime docs deploy is retired (410); no branch protection on `main` | `docs_publish.py` / `user_workflow.py:1016`; K07 GitHub API inventory (404 / `[]`) |
| Linux live adapter deferred after AV-03 `55528` / AV-04 `a7e78`; `.vcf`/`.ics` import is the current boundary | K04 handover; `FILES_ON_LINUX.md` reconciliation |
| Setup seed: Recheck / Do-this-later, saved answers preserved | `UserSetupSurface.vue` (`recheckSeeds`, `later`); QUICKSTART location section |

Note on the plan's premise: the plan (written before `613cac8` landed in the
same snapshot) said the K5 disposable-Public record was “still owed”. It
shipped, but only as a bounded rehearsal with explicit skips (feed re-import
and browser Binder intake owed by `98110`, overlay precedence partial, S5
reader unimplemented). The guides state exactly that — neither “owed, does
not exist” nor “fully qualified”.

## What shipped (commits on `main`, this round)

1. `8a441b4` — QUICKSTART beginner hub: install pointer, shared status legend
   (Installed / Supported / Manual / Proposed / Unavailable), sync section
   shrunk to a link into `CONNECT_ACCOUNTS_AND_SYNC.md` (the
   `#connect-a-small-collection-first` anchor is preserved for
   `GOOGLE_OAUTH_SETUP.md`), Queue wording corrected to the unified kinds.
   README first-time-setup pointer updated.
2. `581b6f2` — three new guides (`INSTALL_MACOS.md`,
   `OFFLINE_MODELS_APPS_AND_SKILLS.md`, `RECOVERY.md`); neighbour
   reconciliation (sync single-source + recovery cross-link, editions honest
   ceiling, OAuth duplicate step 31–32 fixed + administrator label,
   Linux AV-03/AV-04 deferral wording, Snackbar setup pointer, backend
   environment audience line); three-audience index
   (`guides/README.md`), canonical index entries + target-matrix warning
   (`UDOS_DOCUMENTATION.md`), ownership note (`DOCUMENTATION_OWNERSHIP.md`).
3. `56cd6ec` — guard extension: `check_documentation_guides.py` now requires
   the four environment guides in `UDOS_DOCUMENTATION.md`; positive + negative
   tests added (12 passed).
4. This commit — handover, sprint evidence bullet, delivery-order amendment.

## Grep sweep (subtask 5 acceptance)

No guide claims qualified sync, cloud deployment, installable
discovered-unqualified apps, or a protected release. Sweep over
`docs/guides/` for `qualified.*True`, “cloud deployment is available”,
“installable discovered”, “protected release” (excluding the negated
statements) is clean; catalogue counts re-verified by script at closeout.

## Not claimed / deferred (recorded, not papered over)

- No clean-machine install smoke and no live disposable-Mac sync pilot was run
  in this round; both remain operator evidence. Manual follow-through
  (fresh disposable profile: QUICKSTART → `/setup` → RECOVERY; new guides in
  the offline Documentation reader) is recommended but not claimed here.
- Installer-script fixes (`install.sh` org/`reset --hard`, `bootstrap.sh`
  curl|bash trust, `vendor/sources.yaml`/`distribution_system` overhaul —
  A01/K07 precedent) are **not** made here; hazards are documented only.
- A02 executor (`22c21`) and A03 reading-pack/uninstall (`40b08`) docs: second
  K08 pass after they ship. A04 reviewed packs/hardware qualification, K09
  role wording, K11 seed-vault install wording (recheck after `fb070`): later
  passes. Linux live adapter (`55528`/`a7e78`), branch protection/signing
  policy, K5 closeout items (`98110` feed codec, S5 reader): owned elsewhere.
- `/setup` UI copy changes belong to F07 (`15a98`); none made.

## Verification (run in this round)

```bash
python3 scripts/check_documentation_guides.py            # exit 0
python3 scripts/check_app_catalogue.py                   # exit 0
python3 scripts/check_connection_capability_matrix.py --check   # exit 0
python3 scripts/check_home_path_policy.py                # exit 0
backend/.venv/bin/python scripts/check_backend_environment.py    # (see closeout)
backend/.venv/bin/python -m pytest -q backend/tests/test_documentation_guides.py   # 12 passed
bash scripts/validate_planning_governance.sh             # (see closeout)
git diff --check
```

`documentationNav.ts` was not touched (no hard-coded list), so the
frontend type-check gate was not triggered by this round.

## Re-verification addendum (`a59cfaa`, at `9bf77907`)

The card was re-run at pinned revision `9bf77907`, after K09–K15 had landed
on top of the original K08 commits (`8a441b4`…`4e00245`, all ancestors of
`main`). The four guides and the status legend were already in place, so
this pass re-verified them against current code instead of rewriting:

- **Catalogue drift corrected.** `config/app-catalogue.json` now holds
  **53 entries** (1 reviewed app, 9 `discovered-unqualified` apps, **43**
  reviewed skills, 0 `model` entries, 0 entries with an `execution` block),
  after the K10 curation-skill publications (`24294c8`). The offline guide
  still said 48 entries / 38 skills; counts are corrected in three places.
- **Executor/model wording confirmed, not changed.** A02 shipped the
  execution contract (994e3fb) but no reviewed entry declares one yet, so
  “No reviewed app declares one yet” stands; `reviewed_packs()` returns
  `[]` because there are no `type: model` entries, so “currently none”
  stands. Removal still answers 501 (A03 open).
- **Settings label corrected.** The System tab labelled `connections`
  renders as **Feeds** (`SystemSurface.vue` `SYSTEM_TABS`), and the panel's
  add controls are **Connect** / **Add Workspace** / **Add Gmail** under
  “Add a feed” (`ConnectionsPanel.vue`); “Settings → Connections”,
  “Settings → Apps” and “Add Google/Apple account” no longer exist in the
  UI. QUICKSTART, CONNECT, RECOVERY and the canonical index now say
  Settings → Feeds with the real button names. (The in-app
  `TasksPanel.vue` string “Settings → Connections” is a UI copy bug left
  for its owner — docs-only round.)
- **Drift guard extended.** `test_documentation_guides.py` (now 15 tests)
  derives total/skill/discovered counts, execution-block presence and
  model-entry presence from `config/app-catalogue.json` and asserts the
  offline guide agrees, and pins the Feeds label in the setup guides.
  Negative checks run in-round: reverting a count to 38 and reverting the
  label to Connections each fail the new tests as expected.

Verified at `9bf77907` + `a59cfaa`: documentation-guides, app-catalogue,
home-path and capability-matrix gates exit 0; `test_documentation_guides`
15 passed; `git diff --check` clean. Still deferred, unchanged: installer
script fixes, A03 reading-pack/uninstall wording, live sync pilot and
clean-machine smoke (operator evidence), Linux live adapter, and branch
protection/signing policy.

