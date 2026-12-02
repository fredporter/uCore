# Task desk and task evidence (uFlow)

Status: active. Owner: uFlow. Written 2026-12-02.

## What this is

The workflow surface's `editor` tab is now a **task desk**: a collapsed task
rail, the existing Markdown draft editor (or a readable evidence document), and
an optional task-scoped delegator thread. It is a *mode inside the existing
surface*, not a new surface, tab or route.

The engine gained one genuinely new primitive: **per-task, append-only
execution evidence**. Before this, a task owned state (frontmatter plus
`steps[]`) and an `approval_status`, but nothing recorded what was retrieved or
produced over time.

## Why evidence is a sidecar, not frontmatter

`_update_task_file` (`backend/app/api/tasker_api.py`) re-renders the task
Markdown and renames the file when status or title changes. Writing history
into the task file would rewrite user prose on every entry and orphan the trail
on rename. Evidence therefore lives in its own file keyed by the **stable task
id** (frontmatter `id`), not the filename.

Note: `_render_task_markdown` in `backend/app/flow/workflow_api.py` keeps only a
whitelist of frontmatter (`priority`, `tags`, `assignee`, `due`), so optional
ordering keys such as `order:` / `depends_on:` cannot survive that path yet.
Rail ordering stays derived (status rank, then title).

## Storage

```
$UDOS_HOME/flow/evidence/tasks/<task-id>.jsonl     # one JSON object per line
$UDOS_HOME/flow/tasks/<board>/<status>-<slug>.md   # unchanged task state
```

Records: `ts`, `kind` (`status|note|user|delegator|synthesis|run|artifact`),
`actor`, `title`, optional `detail` (8 000 char cap), `refs`, `capabilities`,
`model`, `cost`. Reads are tail-bounded (last 200 records, 1 MiB window) and task
ids are validated before path construction.

## HTTP contracts (read-only unless stated)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/workflow/tasks/{id}/evidence?limit=` | One task's trail, oldest first |
| GET | `/api/workflow/tasks/evidence-summary?ids=a,b` | Newest line per task (≤200 ids) for the rail |
| GET | `/api/workflow/tasks/{id}/context` | Bounded context bundle + provenance |
| POST | `/api/workflow/tasks/{id}/delegate` | One explicit delegator run |

Status and approval transitions append evidence automatically from
`_update_task_file`; a failure to write evidence never blocks the task write.

## Delegation is fail-closed

`backend/app/flow/task_delegator.py` adds **no** new capability registry. It
calls the existing evaluator (`extensions_api._evaluate_capability`) against
`config/capability_requirements.json`, then routes provider/model through
`FlowLLMRouter`. Unknown or unready capabilities are refused with the repair
payload the `CapabilityRepairPanel` already renders, and the refusal is written
to the trail. One run per task, 120 s bounded, no tools, no background work.

## Budget, lifecycle, removal

- Budget: one local chat completion per dispatched run plus one bounded lexical
  search per context build. Nothing runs on a timer.
- Lifecycle: evidence files live as long as the task id does. They are plain
  text and safe to inspect, move or delete.
- Removal procedure: delete the four flow modules (`task_evidence`,
  `evidence_routes`, `task_context`/`context_routes`, `task_delegator`/
  `delegate_routes`), drop their registrations in `backend/app/flow/routes.py`,
  remove the evidence hook from `_update_task_file`, and delete
  `$UDOS_HOME/flow/evidence/tasks/`. The surface falls back to the editor alone.

## Verification

```
./.venv/bin/python -m pytest -q backend/tests/flow
./.venv/bin/ruff check backend/app/flow
cd frontend-vue && npm run type-check && npm run test
```

## Non-goals

No Kanban restructuring (list and kanban already exist in `TasksPanel`), no
branches or worktrees, no coding-agent CLIs, no general-purpose chat, no
autonomous runs from the desk, no new top-level surface.
