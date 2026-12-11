# uFlow Inbox and recipe authoring sprint

**Status** Ready for Cline after the current uCode sprint closes. Use the [uCode sprint brief](../../../uCode/docs/UCODE_UNIFIED_SURFACE_SPRINTS.md) to confirm the handoff. Start from the reviewed uCore and SnackMachine revisions and preserve existing working changes.

## Outcome

A user drops a document into Snackbar Inbox. A reviewed uFlow recipe validates it and generates a local preview. The user can open the run receipt in Workflow Queue, choose a Binder, and attach the original through existing Binder intake. The same recipe is the first editable example in Workflow → Automation.

Build on the [existing execution contract](OK_ASSISTANCE_AND_LOCAL_RUNS.md), including registered Skills, server-derived authority, checkpoints, cancellation, resume, and reviewed trigger bindings. uCore owns the host UI and intake services. uFlow owns recipe versions, trigger bindings, runs, and receipts. SnackMachine owns its packaged actions. Record the owner, retention limit, storage budget, and removal procedure for new Inbox state before implementation. Resolve mutable storage through the owning settings under UDOS_HOME. Route any dependency acquisition through Sonic Depot.

## 1. Place setup and execution in their approved surfaces

- Move Assistant and Skills configuration to System Settings. Preserve Workflow deep links and their selected skill or prefilled intent. Keep operational actions in their owning surfaces, including feed import from Inbox, Feeds, or the destination Binder as appropriate.
- Keep the global chat bubble and its shortcut. Add Open full assistant, Browse skills, and a Settings link. Preserve the active conversation when expanding. Assistant can draft recipe text for review.
- Add Workflow → Automation for recipe text, validation, review, Run once, and trigger controls. Keep Workflow → Queue for progress, approvals, recovery, and receipts.
- Use Snackbar → Inbox for file intake. Feeds remains the monitored-source inbox, Snacks the launcher, and Routines the maintenance view. Distinguish backend outages from empty results.

## 2. Build durable Snackbar Inbox intake

Offer drag-and-drop and a keyboard-accessible file picker. Reuse Binder intake's validation and provenance logic. Stage originals independently of a Binder and record an opaque item ID, owning profile, filename, source, checksum, and lifecycle state. Bound upload size, accepted types, and preview resources. Keep the original inspectable and preserve it when preview generation fails.

Show a result for each file in a batch. Expose processing, ready for review, needs attention, and failed states with a reason and retry where applicable. Keep entries available after reload. Route to a chosen Binder after review and preserve provenance. Review with OK Assistant should open the selected item in context under the active profile's existing permissions.

## 3. Build the first long-form recipe

Use a uCode-inspired plain-text editor. Compile recipes into the existing uFlow definition and execution path. Resolve typed dollar-prefixed variable references as values, including outputs from earlier steps. Keep file references opaque and validate their scope on the server. Use registered Skills and typed parameter schemas. Resolve exact Skill IDs against the existing registry during implementation.

Illustrative syntax:

```text
RECIPE "Preview incoming document"
VERSION 1
INPUT $FILE AS inbox.item
OUTPUT $PREVIEW AS inbox.preview

STEP "Validate the original"
  USE inbox.validate
  WITH item = $FILE
  INTO $VALIDATED

STEP "Generate a local preview"
  USE inbox.preview
  WITH item = $VALIDATED
  INTO $PREVIEW
```

Provide Validate, Review, and Run once in that order. Show diagnostics with line locations, the resolved inputs, step order, allowed effects, and output destination. Validate undeclared variables, incompatible types, forward references and unknown Skills. A reviewed version is immutable once used for a run or binding. Editing makes a new draft. File contents and filenames are data throughout. General branching, arbitrary code execution and a visual builder are outside this sprint.

## 4. Enable the first reviewed trigger

Prove the recipe with Run once first. Then expose On file arrival for an exact reviewed recipe version, with enable and pause controls. Derive the profile and allowed effects on the server. Enforce ownership for recipe edits, trigger changes, run inspection and recovery. Prevent incoming event data from selecting a recipe, expanding its permissions, or specifying a destination Binder. Disabling a trigger stops future admission.

Use stable intake and admission identifiers and idempotent preview writes. Reconcile interrupted work through existing uFlow recovery. Link the Inbox item to Queue and show the trigger, recipe version, current step, outcome, and any recovery action. Ask for Binder selection explicitly after preview.

## Exit checks

1. A user can open the full assistant and Skills from the bubble. Prior Workflow links open the correct destination and retain their context.
2. Drop two supported files and reload. Both persist. Preview one, attach it to a chosen Binder, and verify the other remains in Inbox.
3. Validate and review the editable starter recipe, run it manually, then enable On file arrival. Queue shows the trigger, steps and receipt for the automatic run.
4. Replay the same event, including after a restart, and verify a single admitted run and preview. Interrupt a run and verify recovery without duplicate output. Pausing prevents new admission.
5. Verify invalid and oversized inputs, partial batch failure, backend outage, unauthorized cross-profile access, and forbidden effect or destination overrides. Check keyboard access and narrow layout.
6. Record test results and remaining gaps on the Cline card. Follow the existing review gates and run the uCore home-path policy check before committing path-related changes.

## Cline kickoff

Confirm the current uCode sprint has closed, read workspace and repository instructions, and create the follow-on card through the native board. Inventory the live intake, recipe, trigger and Queue APIs before editing. Record the first reviewed slice, its repository owner and verification commands. Work through the four milestones in order and use the exit checks as the release gate.

## Delivered (ac963, 2026-12-11)

Milestones 1–4 implemented on primary `main` (commits f68cb08, 6263b98,
a300ea6, 3057eed, 38ae310): durable Inbox store/API, `inbox_validate`/
`inbox_preview` skills, recipe compiler + `$` execution, Snackbar Inbox
panel, Workflow → Automation authoring, reviewed On-file-arrival trigger.
Evidence + Q2–Q8 records: `docs/handovers/AC963_UFLOW_INBOX_RECIPES_2026-12-11.md`.
Cross-board prerequisite `5dd99` = Done remains an operator confirmation.
