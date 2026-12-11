# ac963 — uFlow Inbox & recipe authoring: handover

**Card** `ac963` (uEngineering round). **Manual dispatch hold note:** card text
requests the operator confirm uCode `5dd99` Library closeout = Done on the
*cross-board* uCode board (Q1) before dispatch; this repo snapshot cannot
verify that board state. Implementation proceeded in this checkout per the
round instruction ("Implement the plan from this session"), on primary
`main`, no branch/worktree, no push. Q2 storage, Q3 skill ids, Q4 audited
allowlist scope, Q5 recipe versioning, Q6 trigger trust and Q8 draft-deferral
already carry the plan's recommended defaults in code (below); the operator
confirms Q1 on the uCode board before closing the card.

## Requirement → evidence

| # | Requirement (sprint exit check) | Evidence |
|---|---|---|
| EC1 | Open full assistant + Skills from bubble; prior Workflow links retain context | `OverlayLayer` actions slot: *Open full assistant* (`/workflow?tab=ai`), *Browse skills* (`?tab=skills`), *Settings* (`/system?tab=skills`); `/workflow?tab=skills` deep links preserved (`SkillsSettingsPanel workflowOnly`, untouched) |
| EC2 | Drop two files, reload → persist; preview one, attach to Binder, other remains | `backend/tests/test_inbox_store.py` (persist across reopen; attach provenance + sibling untouched); `SnackbarInboxPanel.test.ts` (batch partial failure, attach-only-after-preview) |
| EC3 | Validate/review starter recipe, run manually, enable On file arrival; Queue shows trigger run | `test_workflow_inbox_recipe.py` (202 run, `$VALIDATED` chained); `test_inbox_trigger.py::test_automatic_run_after_manual_proof` (source=inbox, correlation_id=item) |
| EC4 | Replay incl. restart → single run + preview; interrupt → resume no duplicate; pause blocks admission | `test_inbox_trigger.py` replay (one run, `preview_writes == 1`); Gate A `test_tab_closure_background_completes_and_restart_resume` green; paused → `suppressed/disabled` |
| EC5 | Invalid/oversized, partial batch, outage, cross-profile, forbidden overrides; keyboard + narrow | `test_inbox_store.py` (oversize/unsupported/empty per-file; cross-profile 404); `test_inbox_skills.py` (guest refused); `test_recipe_compiler.py` (`forbidden_param`, interpolation refused); panel test (outage vs empty); picker is a real `<input type=file>` (keyboard path); fluid layout, no fixed widths |
| EC6 | Record results + gaps; home-path policy before path commits | This handover; `python3 scripts/check_home_path_policy.py` run at closeout |

## Decisions recorded (Q2–Q8)

- **Q2 storage:** `$UDOS_HOME/data/inbox/<owner>/<item_id>/` via settings; types
  `.md/.txt/.html/.htm/.csv/.json`; 10 MiB per file; 200k-char preview cap;
  retain until Binder-attach or manual discard (no auto-delete v1).
- **Q3 ids:** registry `inbox_validate` / `inbox_preview` (snake_case files).
- **Q4 allowlist:** exact-shape `ollama_health` unchanged; the two inbox skills
  admit only declared params (`item`) as `$ref`/string; everything else still
  refuses with persisted `recipe_not_allowlisted` receipt.
- **Q5 versioning:** recipe text + version hash on the workflow definition
  (additive columns); reviewed hash immutable (`set_recipe` guard); edit = new draft workflow.
- **Q6 trigger trust:** reviewed `$UDOS_HOME/config/inbox-triggers.json`,
  default-deny; `source="inbox"` trusted (Gate-B semantics: binding-owner
  authority, deterministic `inbox:{item}:{version}` key); event data carries
  item_id only — never recipe/permissions/Binder.
- **Q7 preview:** bounded normalized Markdown via `convert_content_to_markdown`;
  original preserved on failure (`needs_attention`).
- **Q8 drafts:** assistant generation deferred; v1 is paste/edit + Validate;
  draft text arrives as data, never authority.

## Deferred (explicitly not this pass)

Recurring/scheduled sweeps → AV-04 `a7e78`; platform connectors → AV-03
`55528`; branching/visual builder/arbitrary code; rich preview rendering;
editing a reviewed recipe version in place; cross-profile sharing; guest
mutation; `UCodeSurface.vue` (untouched).

## Commits

C1 `f68cb08` store+API · C2 `6263b98` skills · C3 `a300ea6` compiler+allowlist+`$`
C4 `3057eed` UI · C5 `38ae310` trigger · C6 this handover.
