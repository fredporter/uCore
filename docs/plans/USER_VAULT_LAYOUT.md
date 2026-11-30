# User Vault layout

17 November 2026. Seed layout and migration record.

The User Vault is one personal Git repository. Binders share its history.
Shared and Public can each contain multiple separate vault repositories,
including the single global knowledge repository under Public. See the
[storage architecture](../ECOSYSTEM_STORAGE_ARCHITECTURE.md) for GitHub
archiving and publishing requirements.

## Root layout

| Entry | Purpose | Seed behavior |
| --- | --- | --- |
| `Memory/` | System-managed documents, captures, exports, and history | Create once as a collapsed section |
| `Sandbox/` | Permanent space for drafts, experiments, and unassigned work | Create once as an ordinary folder |
| `<Binder name>/` | User-created projects and their documents | Create at the Vault root when a user creates a Binder |

Root documents belong in a Binder, Sandbox, or a designated system folder.
Put starter orientation in Sandbox. Within Memory, use Intake, Activity,
Reference, Workflow, Personal, Files, and Exports for documents that need
a durable place outside a Binder. Keep capture accessible through the Inbox
action. Create Memory subfolders on first use.

A Binder is a root folder with a valid Binder record. A plain folder remains a
plain folder. Reserve the Sandbox name for the permanent folder. Use the
unassigned task view for work without a Binder. Draft imports without a Binder
may go into Sandbox without putting a Binder ID in their metadata. Show Sandbox
even when it is empty and keep it out of the Binder picker. Use existing uDOS
profile scoping for workflow records and the configured User Vault for files.

## Memory collections

| Collection | Contents |
| --- | --- |
| `Memory/Activity/` | Host activity journal in `Activity/`, dispatches and contribution bundles in `Transport/`, syndicated copies in `feeds/` |
| `Memory/Intake/` | Inbox captures and byte-preserved intake originals |
| `Memory/Reference/` | Personal knowledge overlays, research notes, and retained policy documents |
| `Memory/Workflow/` | Portable task and Mission documents, templates, scripts, recovery tombs, and historical Binders |
| `Memory/Personal/` | Daily notes, journals, people, and personal collections |
| `Memory/Files/` | Attachments and processed documents |
| `Memory/Exports/` | Jekyll and web exports, and DocLang exports |
| `Memory/Archive/` | Retired collections retained for reference |

Live task boards, Mission records, indexes, and service logs remain under
`UDOS_HOME`. The copies in Memory are user-visible documents and exports.
Raw Originals remain inspectable on disk and outside ordinary browsing.
The platform may also keep application-owned settings at the Vault root.

## Document history and provenance

Target contract for the follow-on to AV-02. uCore owns the document and
reference interfaces. uFlow owns scoped authorisation, runs and receipts.

| Surface | Durable record | Source and history behaviour |
| --- | --- | --- |
| Binder | Existing Binder record, working Markdown, `sources.json`, and accepted editions | Keep existing `[SRC-n]` labels and resolve them through the Binder source records. Pin source revisions and generated outputs at edition acceptance. |
| Notepad | Ordinary Markdown in the selected vault. Save Binder notes in its document folder and unassigned drafts in Sandbox. | Use readable Markdown links to related notes and a Sources section for citations. Keep the note editable and readable in a plain-text editor. |
| Research and planning notes | Markdown in the owning Binder, or the appropriate Vault collection for independent notes | Link evidence beside the claim, decision, or assumption it supports. Record source title, locator, and evidence date or revision. Keep durable decisions in the note and live task or run state in uFlow. |

### Links and revision history

- Use relative Markdown links for navigation within a vault. Resolve cross-vault
  links through the authorised catalogue using a vault identity and
  repository-relative path. Ordinary links can follow current content.
- Cite the exact evidence used. Resolve a committed Markdown citation using
  vault identity, full commit ID, and repository-relative path at that commit.
  Include a heading or locator where useful. Use existing preservation revision
  and content-hash pins for captured sources and retain the original URL and
  capture date for web evidence. Label an external link without a saved
  revision as a live reference. Keep historical citations resolvable after
  the current file is edited, renamed, or removed.
- Give each saved Markdown note a History view resolved from its vault's Git
  history, with the commit, date, change summary and access to the revision or
  diff. Use Git for revision detail. When a change explains a research finding
  or planning decision, write a short Markdown decision note or entry with a
  link to the relevant earlier revision and sources. Avoid copying commit logs
  or full diffs into each note.

### Tool read and write contract

1. Resolve the destination and source links through the authorised index.
   Open the current Markdown and the cited source revisions needed for the
   task. Carry the destination vault, path and current content hash into the
   proposal. For a new note, require that the proposed path is still free.
2. Research registers retrieved sources through the existing source intake
   and Binder citation flow where applicable. Enhance and writing produce a
   reviewable Markdown patch and cite retrieved evidence. Preserve existing
   links, front matter and citation labels. Surface unsupported claims or
   unresolved references for review. Treat generated suggestions as drafts.
3. Apply the accepted change through the owning document save operation.
   Recheck write scope and the expected content hash at save time. Stop on
   a conflict and show the current version and proposed change. Use the
   authorised uFlow run to checkpoint the changed Markdown and any associated
   source metadata together in the target vault. Scope the checkpoint to those
   paths so unrelated working changes stay outside it. Record the resulting
   commit and changed paths in the receipt. A retry must reconcile any
   pending checkpoint before writing again. Report a local save awaiting
   checkpoint as pending history.
4. Refresh index entries for the changed paths. Keep independent vault
   permissions when reading, writing and resolving references. Local saves,
   remote archiving, and public edition publication retain their existing
   authorization boundaries.

### Index and local footprint

Use the index as the common discovery and resolution interface for uCore,
skills and agents. Git and verified archive manifests provide authoritative
content and revision evidence. Index searchable text and the metadata needed
to open a result, including vault scope, path, revision or working state, and
archive locator where applicable. Keep the runtime projection rebuildable
under `UDOS_HOME`. Open source bytes on demand from the checkout or verified
archive and reuse existing pins and captures. Avoid materialising duplicate
source trees, per-agent copies, or full historical snapshots in the index.
Display known but unavailable revisions with their availability state.

Acceptance should cover an indexed Notepad and Binder note saved by the editor
and by an authorised tool run, including conflict handling and a retry. Edit
and rename a source, rebuild the index, and resolve the earlier citation from
both a research note and an accepted Binder edition. Verify vault isolation
and report checkout, index and cache bytes separately before claiming a
footprint reduction.

## Migration record

The workstation migration on 17 November 2026 moved the two active Binders
to the root and the two loose documents into Sandbox and Memory. The follow-up
moved the legacy collections under Memory, preserved the old Binder tree under
`Memory/Workflow/Legacy Binders/`, and moved the retired Sandbox Binder's
working documents to `Sandbox/Legacy Binder Docs/`. Fourteen tasks and one
Mission retain their existing IDs and now have no Binder assignment.

The follow-up archive groups the legacy Binder records, their working
documents, and the `m` and `my-binder` folders under
`Memory/Archive/Archived Binders/`. Transport records and contribution
bundles live under `Memory/Activity/Transport/`.

The migration verified destinations before moving files. Retain the move
ledger, prior task files, and Mission database snapshot under the runtime home
for rollback. Rebuild the local library index after any further manual moves.

## Read-only migration preview

From the uCore checkout, run:

```sh
PYTHONPATH=backend backend/.venv/bin/python scripts/preview_user_vault_migration.py
```

The report lists proposed moves, collisions, legacy entries for review,
loose documents, proposed Memory destinations, Sandbox assignments, and
candidate Markdown link locations. Memory candidates require owner review
to distinguish durable documents from generated service state.
It uses the configured Vault and workflow storage and does not apply moves.
Link candidates cover explicit legacy paths and Sandbox wiki links. External
bookmarks and unresolved relative links need a separate check.
