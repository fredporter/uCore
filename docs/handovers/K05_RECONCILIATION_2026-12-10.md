# K05 / C09 — Contact/task/note reconciliation handover (2026-12-10)

Card: `ae2f0` K05 (import key `17ed94a226cf8c730347`). Scope: prove contact/task/note
reconciliation semantics — stable IDs and relink, three-way merge with conflict review,
duplicate suggestions with explicit merges, provider deletions and unsupported fields
never silently inferred, flags driving opted-in routines while source groups/lists
define sync scope. VIP/stars stay identifiable source semantics. This round is
verification-and-gap-closure over the existing `SyncEngine`/`CollectionStore`/
adapters; it adds no store, scheduler, provider, or merge engine.

Board position (delivery-order amendment 2026-12-10, K04 round): K05 sits in Wave 5
immediately after `6efca` K04, which it consumes (stable-ID/conflict semantics);
`1d243` K06 stays parallel-safe. The four execution-order prerequisites below were
taken in order `d3379` → `01915` → `3deba` → `cee97`.

## Decision gate (subtask 0, recorded 2026-12-10)

No operator answers were attached to this round, so the plan's recommended defaults
are recorded explicitly here (the K04 handover sets the precedent).

1. **Prerequisite disposition** — accept snapshot code+tests on `main` as landed
   evidence for `d3379`/`01915`/`3deba`/`cee97`; subtask 0 records the per-card
   evidence below and settles each card by evidence, not by re-implementation.
2. **Vanished remote, pull-only/unedited** — keep K04 semantics: retain the local
   record and its replica quietly, never recreate, never delete locally. A locally
   edited `both` record whose mapped remote vanished fails closed (existing engine
   behaviour, pinned by subtask 2). No new "missing at source" state.
3. **Title-only duplicates** — keep both surfaces as shipped: `SnackbarContactsPanel`
   refuses merge on weak (title-only) evidence, while `ConnectionsPanel` allows an
   explicit combine after side-by-side review. The human review is the safeguard;
   this round records the divergence rather than aligning it away.
4. **Flag routines** — the whole routine set for this pass is "create one linked
   task per flagged/starred/VIP source, opt-in per scope" (`flag_action=create-task`),
   once per source. No completion/update/delete side-effects when a flag is removed.
5. **Pilot scope** — fixture-only pass, mirroring K04 decisions 1–2. No live Mac or
   Google round trip in this round; the global `qualified` flag stays `False` and
   `capabilities.py` limitation text is unchanged.
6. **Schema latitude** — no new tables/columns (no deletion-marker table). If a
   subtask test exposes a schema need, it returns for operator approval first.

**Bulk delete is explicitly outside K05 acceptance.** It already exists
(`contacts_actions.bulk_delete`, Snackbar panel section) behind archive + sha256 +
`confirm`; subtask 0 records its disposition under `cee97` only. It requires its own
reviewed acceptance and this round neither expands nor re-accepts it.


## Prerequisite evidence disposition (subtask 0)

The four prerequisites appear in `docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md`
(Wave 1) as Review cards holding *no result recorded*. Against committed `main`
(`8d7af54`) each card's contract is already implemented with test evidence, so each
is dispositioned **evidenced-by-code+test**; no re-implementation. Genuine coverage
gaps found during disposition are carried as named subtasks 1–6 below.

| Card | Contract (as K05 consumes it) | Landed evidence on `main` | Disposition |
| --- | --- | --- | --- |
| `d3379` Identity and relink | Stable local IDs; link/relink a local record to an existing remote after an uncertain export; merges redirect replicas onto the survivor | `store.replicas/replica/acknowledge`, `engine.link()` (refuses already-linked remote; uncertain export → `review_required` + conflict), `engine.merge()` replica/conflict redirect, `pending_exports` gate in `store.begin_export` | Evidenced. Tests: `test_connection_collection.py::test_uncertain_create_is_not_retried_as_another_creation`, `test_merge_keeps_replicas_and_alternative_values`, `test_disconnect_retains_records_replicas_and_pending_exports`. Gap → subtask 1 pins `link()` directly (no test called it). |
| `01915` Timeline and rebuildable index | Contact timeline/index with id-first attribution; merged identities keep one history | `contact_taxonomy.timeline/rebuild_index` (id-first, ambiguous-name refusal, hashed summary, no Vault bodies in index) | Evidenced. Tests: `test_contact_taxonomy.py` (5 tests: id-then-name attribution, ambiguous refusal, linked tasks/binders, rebuild receipt, unknown refusal). No K05 gap. |
| `3deba` Provider-owned flags and groups | Flag routines opt-in per scope; source groups/lists define sync scope; VIP/stars kept as distinct source semantics | `store.configure` validates `flag_action`/`filter`/`vip_group`; `selected()` scope precedes `flag_task()` routine (once per source via `flag-rule:<cid>` replica); Apple `vip` = explicit `vip_group` membership only; Google `starred` = `contactGroups/starred` | Evidenced. Tests: `test_filters_do_not_equate_vip_flags_and_stars`, `test_explicit_flag_rule_creates_one_linked_task_per_source`, `test_selected_scope_isolation_and_idempotent_pull` (K04). Gaps → subtask 5 pins opt-out, notes-kind routine, and unselected-scope non-firing. |
| `cee97` Contacts UI | Snackbar contacts surface: search, duplicate proposals, explicit merge, link, index, bulk delete | `SnackbarContactsPanel.vue` + `stores/snackbarOps.ts` + `/api/connections/contacts/*` routes; title-only merge refused in UI | Evidenced. Tests: `SnackbarContactsPanel.test.ts` (strong-evidence merge, title-only refusal), `test_contacts_actions.py` (duplicates, merge receipt, link, index, bulk delete behind confirm+archive). Bulk delete disposition recorded here only; own reviewed acceptance still required. |

Also evidenced and consumed by K05 (K04 round): three-way reconciliation and conflict
review (`reconcile.merge_fields/combine_records`, `engine._sync/resolve`;
`test_independent_edits_merge_but_competing_edits_are_reviewed`,
`test_competing_edit_produces_reviewable_conflict`); unsupported fields never silently
dropped (`capabilities.WRITABLE` single write map, both adapters'
`representation()` filter through it; `test_native_workflow_status_remains_local_detail`,
`test_capability_matrix_matches_adapter_declarations`); provider deletions never
inferred (all capabilities `delete: False`; `test_missing_mapped_remote_is_an_error_not_a_recreate`,
`test_vanished_unedited_remote_stays_quiet` — tasks only, extended by subtask 2).

## Subtask results

### Subtask 1 — stable-ID / relink pinning

`test_connection_collection.py`: `test_link_after_uncertain_export_requires_review_then_relinks_without_duplicate` (uncertain create → pending export → `link()` → `review_required` + conflict → combine → repeat pulls keep one record/one replica, no second create), `test_link_refuses_remote_already_linked_to_another_record`, `test_relinked_task_pulls_without_duplicate`. No production change; `test_uncertain_create_is_not_retried_as_another_creation` stays green.

### Subtask 2 — deletion non-inference across kinds

`test_k04_snackbar_sync_proof.py` extended: `FakeNativeApps` gained a Notes
folder store (`_pull_notes`/`_push_note`, faithful to the adapter's JXA) and a
`notes_pilot` fixture. New tests: `test_vanished_unedited_contact_stays_quiet_and_is_retained` (pull-only contact: record + replica retained, never recreated, sync stays `connected`),
`test_vanished_note_retained_quiet_unedited_and_fails_closed_when_edited` (notes
folder `both`: unedited vanished → quiet retention; locally edited → engine fails
closed with `Remote notes record missing`, edit kept, replica retained, nothing
recreated). K04's task cases unchanged. No production change; `qualified` stays
`False` everywhere.

### Subtask 3 — unsupported-field retention

New `backend/tests/test_k05_reconciliation.py` (5 tests): Apple contacts
`representation()` exports only `{title, body, emails, phones}` locally
(`company/firstname/lastname/groups/flags` local-only; `vip` appears only with an
explicit `vip_group` scope); Google contacts exports its declared
`{title, body, emails, phones, starred}`. In both cases the local record keeps
every field — only the payload is filtered. `merge_fields` retains local-only
fields and independent local edits across a remote echo
(`test_unsupported_fields_survive_merge_fields_local_only`). A rich Apple Notes
push (attachments/styled HTML) is refused by the adapter's guard and propagates
as an error rather than a silent drop; a plain note under the same guard is
accepted (`NotesFake` applies the same rich-note rule to the script payload).
No production change; `capabilities.py` matrix untouched.

### Subtask 4 — duplicate suggestions for tasks/notes + explicit merge follow-through

`test_k05_reconciliation.py` (4 tests): `duplicate_candidates` is kind-isolated
(no task↔contact or note↔contact pairs even with identical emails/titles);
same-kind strong evidence (tasks sharing an email) is suggested, same-kind
title-only notes stay weak suggestions, and title-only tasks remain
suggestion-only with both records live (no automatic merge anywhere).
`engine.merge()` on a task redirects replicas and conflicts onto the survivor
and stamps `merged_into`; on a note it hides the loser from user-facing
projections without deleting its Vault file. Note: `store.records()` itself
returns merged-away rows flagged (audit trail); the API layer filters
`merged_into` for display (`connections_api.py:532`) — the tests pin the
flagged-row + filtered-projection behaviour rather than a store-level filter.
UI alignment: none required — `SnackbarContactsPanel` refuses title-only merges
while `ConnectionsPanel` allows explicit combine after side-by-side review;
decision 3 keeps both and records the divergence here.

### Subtask 5 — flag-routine opt-in scope

`test_k05_reconciliation.py` (`flag_world`, 3 tests): `flag_action` unset creates
no tasks; `create-task` fires once per flagged/starred/VIP contact and per
flagged note (4 sources, unflagged sources create nothing), with the
`flag-rule:<cid>` replica guarding each source so a second poll creates zero;
and record-level scope selection precedes the routine (only the selected,
unflagged contact is pulled, so unselected flagged sources never fire). The
existing contact case in `test_connection_collection.py`
(`test_explicit_flag_rule_creates_one_linked_task_per_source`) stays green and
was extended rather than duplicated. The routine destination
(`flag_task_list`, default `inbox`) is unchanged.

### Subtask 6 — conflict review for editor-during-sync (tasks)

`test_connection_collection.py::test_task_projection_preserves_competing_editor_changes`
(the task-file analogue of `test_note_projection_preserves_competing_editor_changes`):
a uFlow task file edited while its record diverges raises `ValueError`
(“Task was edited during sync”), the file is left exactly as the user edited
it, and the store keeps the editor version — no last-write-wins introduced.
No production change; `engine.project()` needed no fix.

## Subtask results — acceptance map (subtask 7)

Every K05 clause mapped to its fixture evidence; `qualified` stays `False`
throughout and `capabilities.py` limitation text is unchanged (no adapter or
capability code changed, so the matrix check is run but not regenerated):

| K05 clause | Evidence |
| --- | --- |
| Stable IDs / relink | `test_connection_collection.py::test_link_after_uncertain_export_requires_review_then_relinks_without_duplicate`, `::test_link_refuses_remote_already_linked_to_another_record`, `::test_relinked_task_pulls_without_duplicate`, `::test_uncertain_create_is_not_retried_as_another_creation` |
| Three-way reconciliation + conflict review | `::test_independent_edits_merge_but_competing_edits_are_reviewed`, `test_k04_snackbar_sync_proof.py::test_competing_edit_produces_reviewable_conflict` |
| Duplicate suggestions, explicit merges (contacts/tasks/notes) | `test_k05_reconciliation.py::test_duplicate_suggestions_never_cross_kinds`, `::test_title_only_tasks_stay_suggestion_only_without_merge`, `::test_merge_task_redirects_replicas_and_hides_loser`, `::test_merge_note_hides_loser_without_deleting_its_vault_file`; `test_contacts_actions.py`, `SnackbarContactsPanel.test.ts` |
| Flags drive opted-in routines; groups/lists define scope | `test_k05_reconciliation.py::test_flag_action_unset_creates_no_tasks`, `::test_flag_routine_fires_once_per_flagged_starred_vip_source`, `::test_unselected_records_never_fire_the_flag_routine`; `::test_filters_do_not_equate_vip_flags_and_stars`, `::test_explicit_flag_rule_creates_one_linked_task_per_source` |
| VIP/stars stay identifiable source semantics | `test_connection_collection.py::test_filters_do_not_equate_vip_flags_and_stars` (Apple `vip` = explicit `vip_group` membership; Google `starred` = `contactGroups/starred`) |
| Provider deletions not inferred | `test_k04_snackbar_sync_proof.py::test_vanished_unedited_remote_stays_quiet`, `::test_vanished_unedited_contact_stays_quiet_and_is_retained`, `::test_vanished_note_retained_quiet_unedited_and_fails_closed_when_edited`, `::test_missing_mapped_remote_is_an_error_not_a_recreate` |
| Unsupported fields not silently dropped | `test_k05_reconciliation.py::test_apple_contact_representation_drops_local_only_fields`, `::test_google_contact_representation_uses_its_writable_set`, `::test_unsupported_fields_survive_merge_fields_local_only`, `::test_rich_apple_note_push_is_refused_not_silently_dropped`, `::test_plain_apple_note_push_is_accepted_by_the_same_guard` |
| Timeline / rebuildable index (`01915`) | `test_contact_taxonomy.py` |
| Contacts UI (`cee97`) | `SnackbarContactsPanel.test.ts`, `test_contacts_actions.py` |
| Conflict review for editor-during-sync (tasks + notes) | `test_connection_collection.py::test_task_projection_preserves_competing_editor_changes`, `::test_note_projection_preserves_competing_editor_changes` |

Limitations: fixture-only pass; live disposable-Mac pilot and any live Google
round trip remain operator-assisted follow-ons (coordinate with `55528`
AV-03); per-collection qualification unchanged (`qualified` stays `False`).

## Follow-ons (not this card)

- Live disposable-Mac pilot and any live Google round trip (operator-assisted,
  coordinate with `55528` AV-03); global `qualified` stays `False`.
- Cross-provider fan-out (Apple↔Google bridging), provider delete propagation,
  auto-complete/update of flag-created tasks when a flag is removed, native Apple
  Contacts dedupe execution (`contacts_dedupe` stays snapshot-gated tooling).
- Bulk delete reviewed acceptance (its own card/decision, per above).
- Rollback for this round: disconnect the connection (local records retained); all
  test additions are additive. No new store, scheduler, provider or schema.

## Re-verification addendum (2026-12-11, pinned `032fc96b`)

This round re-ran the plan's verification-and-gap-closure subtasks S1–S6 against
`032fc96bfa5590a9297777462492313b95c2cab1` without re-implementing landed code.
All named clauses were already pinned, so no production or test change was
required:

- S1 stable-ID/relink, S2 deletion non-inference, S3 unsupported-field
  retention, S4 duplicate suggestions/explicit merges, S5 flag-routine scope,
  and S6 editor-during-sync conflict review: the backend acceptance set
  (`test_k05_reconciliation.py`, `test_connection_collection.py`,
  `test_k04_snackbar_sync_proof.py`, `test_contact_taxonomy.py`,
  `test_contacts_actions.py`) passed locally (67 passed);
  `scripts/check_connection_capability_matrix.py --check` exited 0 and both
  global `qualified` flags in `capabilities.py` remain `False`.
- Contacts UI: `vue-tsc` exited 0 and the full frontend suite passed
  (103 files / 427 tests), including `SnackbarContactsPanel.test.ts` and
  `snackbarOps.test.ts`.

Board disposition is unchanged from the 2026-12-10 amendment in the delivery
order: `ae2f0`
keeps its physical row, sits after `6efca` K04 in Wave 5, `1d243` K06 remains
parallel-safe, bulk delete stays outside K05 acceptance pending its own
reviewed acceptance, the title-only divergence stays as shipped, and the live
disposable-Mac/Google pilot remains an operator-assisted follow-on coordinated
with `55528` AV-03. No schema, capability-matrix, provider, scheduler, or merge
engine change was made.
