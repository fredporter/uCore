# User Workflow implementation sprint — 2026-08-30

## Completed contracts

- The Activity Pod remains authoritative for Feed items and now also owns the
  single persisted active Workflow context, reviewed rule proposals, Apple
  source runtime, and execution audit records.
- BrowserUI is organized around search/capture, review, and save. Advanced
  scoring, grouping, and batch controls are disclosed on demand. Captures use
  canonical Markdown with URL, title, capture time, tags, summary, citations,
  and source metadata. Send-to-project and create-task keep research in place.
- Feed rules are previewed into durable proposals. Each proposal can be edited,
  accepted, or rejected. Only an accepted proposal executes. Supported action
  contracts cover task creation, binder assignment, tagging, scheduling, skill
  invocation, and snack enqueueing with permission and confirmation metadata.
- Apple Mail, Calendar, Messages, Contacts directives, and Notes directives
  share deduplicated external IDs and persisted runtime state. Each source has
  its own interval, last/next run, cursor, imported/failure counts, error, and
  pause state. Background execution requires an explicit per-source Resume.
- Skills and system snacks now expose the common user-facing fields: identity,
  inputs, outputs, permissions, confirmation policy, lane/category, and
  supported Workflow actions. Developer-only skills are filtered when Dev mode
  is off.
- Rule execution results are inserted back into Feed and projected to Spool.
  A supplied task ID also receives a Markdown execution-history entry.

## Migrations and safety

`activity.schema.sql` uses additive `CREATE TABLE IF NOT EXISTS` migrations.
`FeedServer` explicitly upgrades older Activity Pods with `external_id` and
`automation_authorized` columns and preserves current data.

Status and probe operations never call Apple apps. Manual Sync is the only path
that may trigger the first macOS Automation prompt. Scheduled sync is paused and
unauthorized by default. Rules never mutate from preview/status calls, and the
current `auto_execute` setting is reported but deliberately not honored without
the reviewed execution path. Autonomous project advancement remains disabled.

WhatsApp remains truthfully planned. The supported boundary is export,
share-sheet, or MCP; UI scraping is excluded.

## Validation

- Focused backend tests: 9 passed.
- Ruff on touched backend and focused tests: passed.
- `git diff --check`: passed.
- Frontend type check: Workflow/Feed/Browser/chat changes add no reported
  errors, but the repository-wide gate is blocked by pre-existing/supplied
  GridCore work: unresolved `@udos/gridcore/*` modules and implicit-any errors
  in GridCore/uCode files.
- Vitest: the independent glyph-atlas suite passes (3 tests); layer-map and
  render-seed suites cannot collect because the supplied GridCore alias points
  at the absent `@udos/gridcore/characters` owner.
- Full backend collection is blocked by the absent external `uflow` package
  (and one root `scripts` import when running from the backend project). Focused
  tests ran in an isolated uv environment; the backend project environment was
  also created successfully before collection reached those missing owners.
- Duplicate-route audit: 195 unique routes, zero duplicates. Extension manifest
  validation passed.

## Genuinely deferred

- A supported WhatsApp adapter requires an export/share-sheet/MCP provider.
- Live macOS permission and source integration testing requires a user gesture
  and access to the user's local Apple data; automated tests use injected
  adapters and never prompt.
- Full production build and repository-wide UI tests remain blocked until the
  supplied GridCore package/type state is made resolvable. Those unrelated
  changes were intentionally preserved.
