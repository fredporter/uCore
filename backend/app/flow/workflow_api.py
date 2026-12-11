"""Workflows API.

Task management, board health, and markdown task operations.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aiohttp import web

from .task_store import (
    default_tasker_dir,
    is_development_task_file,
    normalize_priority,
    normalize_status,
    normalize_tags,
    render_task_markdown,
    scan_tasker_boards,
    slugify,
)

log = logging.getLogger("ucore.api.workflows")

# ─── In-memory import job tracking ──────────────────────────────────
_import_jobs: dict[str, dict[str, Any]] = {}

TRACKED_FIELDS = {"status", "progress", "message", "timestamp", "task_id"}

# Workflow manager singleton for persistent storage
_manager: Any = None

# Bounded overall budget for one run (Gate A step 3); checked between steps.
RUN_BUDGET_SECONDS = 300

#: Manual (HTTP) runs apply a single-flight guard per (owner, workflow):
#: one admitted ``running`` row at a time. Trusted timing/transition callers
#: keep their own deterministic admission and are exempt (Gate B semantics).
TRUSTED_SOURCES = {"timing", "transition", "inbox"}

#: Q8 key shape — the same bounded printable set the timing adapter accepts
#: for a Cronova correlation id, so Shortcuts/automation adapters can mint
#: keys without a second spelling.
IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

#: Q1 audited recipe for manual HTTP runs: ``ollama_health`` with exactly
#: ``{deep: false, persist: false}`` — a local-only probe with no Vault
#: writes and no confirmation gate (catalogue risk ``write`` arrives only
#: via ``persist``, which this shape forbids). Any other skill or shape on
#: the manual path is refused before any step executes with a persisted
#: ``recipe_not_allowlisted`` receipt. Trusted runs are exempt.
AUDITED_MANUAL_RECIPES: dict[str, dict[str, Any]] = {
    "ollama_health": {"deep": False, "persist": False},
}

#: Q4 (ac963): only the two Inbox skills join the manual allowlist, and
#: only with their declared parameter names carrying ``$ref``/string values
#: (opaque item refs, never paths). Everything else - including any other
#: shape of ``ollama_health`` - still refuses with a persisted receipt.
AUDITED_INBOX_SKILLS = frozenset({"inbox_validate", "inbox_preview"})
INBOX_SKILL_PARAMS = {"inbox_validate": frozenset({"item"}), "inbox_preview": frozenset({"item"})}

#: Background executions admitted by the manual HTTP handler, keyed by run
#: id. A server-side task (not the request coroutine) so tab closure cannot
#: stop a run; the row is durable before the task starts.
_background_runs: dict[str, asyncio.Task] = {}


def validate_idempotency_key(value: Any) -> str | None:
    """Return a well-formed idempotency key, or None (absent/junk)."""
    text = str(value or "").strip()
    if not text or not IDEMPOTENCY_KEY_PATTERN.match(text):
        return None
    return text


def _deterministic_run_id(owner: str, workflow_id: str, key: str) -> str:
    digest = hashlib.sha256(f"{owner}|{workflow_id}|{key}".encode("utf-8")).hexdigest()
    return f"run-{digest[:10]}"


def _inbox_step_allowed(skill_id: str, params: Any) -> bool:
    """Audited shape for the two Inbox skills: declared params only, $ref/str."""
    if skill_id not in AUDITED_INBOX_SKILLS or not isinstance(params, dict):
        return False
    if set(params) - INBOX_SKILL_PARAMS.get(skill_id, frozenset()):
        return False
    if not params:
        return False
    for value in params.values():
        if isinstance(value, dict):
            if set(value) != {"$ref"} or not isinstance(value.get("$ref"), str):
                return False
        elif not isinstance(value, str) or not value.strip():
            return False
    return True


def recipe_allowlist_violation(workflow: dict[str, Any]) -> str | None:
    """Return the first offending skill id, or None when every step is audited."""
    for step in workflow.get("steps") or []:
        skill_id = str(step.get("skill_id") or "")
        params = step.get("params") or {}
        if skill_id in AUDITED_INBOX_SKILLS:
            if not _inbox_step_allowed(skill_id, params):
                return skill_id or "<unknown>"
            continue
        allowed_params = AUDITED_MANUAL_RECIPES.get(skill_id)
        if allowed_params is None:
            return skill_id or "<unknown>"
        if params != allowed_params:
            return skill_id
    return None


def get_workflow_manager():
    global _manager
    if _manager is None:
        from app.services.workflow_manager import WorkflowManager

        _manager = WorkflowManager()
        recovered = _manager.recover_interrupted_runs()
        if recovered:
            log.warning("Marked %d interrupted workflow run(s) after restart", recovered)
    return _manager


def _active_owner() -> str:
    """Resolve workflow authority from uCore; never from caller parameters.

    Aligned onto ``execution_authority.active_profile`` (791b3 S2): the old
    local copy defaulted a missing ``authenticated`` flag to True, which
    silently treated a malformed identity as logged-in.
    """
    from app.services.execution_authority import active_identity, active_profile

    identity = active_identity()
    if not identity.get("authenticated", False):
        raise web.HTTPForbidden(text="Authenticate a local profile to use workflows")
    owner, _role = active_profile(identity)
    return owner


from app.services.execution_authority import DEVELOPER_ROLES  # K09: canonical scope
from app.services.execution_authority import scope_for_role as _scope_for_role


def _active_role() -> str:
    """Read the role of the server-resolved active profile."""
    from app.services.execution_authority import active_profile

    _owner, role = active_profile()
    return role


def _manual_access_still_valid(owner: str) -> bool:
    """Re-check manual-run authority before a step (revocation, Q7).

    A manual run continues only while the server-resolved active profile is
    still the admitted owner and authenticated. Profile switch/logout
    mid-run revokes the remaining steps. Trusted runs never call this.
    """
    try:
        return _active_owner() == owner
    except Exception:  # noqa: BLE001 - any identity failure revokes
        return False


def _execution_context(owner: str):
    """Build the run's execution context from the server identity only.

    The scope comes from the active profile's role, never from request input, so a
    workflow cannot claim developer authority by naming it in a body or a step.
    """
    from app.core.execution_context import ExecutionContext

    role = _active_role()
    scope = _scope_for_role(role)
    return ExecutionContext(
        task_id=f"workflow-run:{owner}",
        scope=scope,
        lane="workflow",
        network_policy="local_only",
        provider_eligibility=(
            ["ollama"] if scope == "user" else ["ollama", "openrouter", "apple_on_device"]
        ),
        metadata={"profile": owner, "role": role, "surface": "workflow-run"},
    )


def record_import_job(
    task_id: str,
    status: str = "queued",
    progress: int = 0,
    message: str = "",
) -> None:
    """Record or update an import job in the in-memory tracker."""
    _import_jobs[task_id] = {
        "id": task_id,
        "status": status,
        "progress": progress,
        "message": message,
        "timestamp": datetime.now(UTC).isoformat(),
    }
    # Keep only the last 50 jobs
    if len(_import_jobs) > 50:
        oldest = sorted(_import_jobs.keys())[:len(_import_jobs) - 50]
        for k in oldest:
            _import_jobs.pop(k, None)


# ─── Handlers ───────────────────────────────────────────────────────


async def handle_import_status(request: web.Request) -> web.Response:
    """GET /api/knowledge/import/status — return recent import job statuses.

    Returns:
      { "jobs": [{id, status, progress, message, timestamp}] }

    """
    jobs = list(_import_jobs.values())
    # Sort newest first
    jobs.sort(key=lambda j: j.get("timestamp", ""), reverse=True)
    return web.json_response({"jobs": jobs})


async def handle_index_coverage(request: web.Request) -> web.Response:
    """GET /api/knowledge/index/coverage — per-source coverage metrics.

    Returns:
      {
        "coverage": [{source, expected, indexed, coverage_percent}],
        "total_docs": int,
        "coverage_pct": float
      }

    """
    from app.af_manager.config import load_config
    from app.af_manager.sync import get_index_coverage

    config_path = request.query.get("config_path")
    config = load_config(config_path)
    summary = get_index_coverage(config)

    sources = summary.get("sources", [])
    coverage_list = [
        {
            "source": s.get("source", "unknown"),
            "expected": s.get("expected_count", 0),
            "indexed": s.get("indexed_count", 0),
            "coverage_percent": s.get("coverage_pct", 0),
        }
        for s in sources
    ]

    return web.json_response({
        "coverage": coverage_list,
        "total_docs": summary.get("indexed_total", 0),
        "coverage_pct": summary.get("coverage_pct", 0),
    })


# ─── Task operations (markdown-based) ───────────────────────────────


def _find_task_file(task_id: str) -> Path | None:
    """Search .tasker boards for a task by source_id or slugified filename."""
    tasker_dir = default_tasker_dir()
    if not tasker_dir.exists():
        return None

    for board_dir in tasker_dir.iterdir():
        if not board_dir.is_dir():
            continue
        for md_file in board_dir.glob("*.md"):
            if is_development_task_file(md_file):
                continue
            content = md_file.read_text(encoding="utf-8", errors="replace")
            # Check for source_id metadata line
            if f"source_id: {task_id}" in content:
                return md_file
            # Fallback: check filename slug
            if slugify(task_id) in md_file.stem:
                return md_file

    return None


def _parse_task_markdown(path: Path) -> dict[str, Any] | None:
    """Parse a .tasker markdown file into a TaskDetailData-like dict."""
    if not path or not path.exists():
        return None

    content = path.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()

    task: dict[str, Any] = {
        "id": path.stem,
        "title": "",
        "description": "",
        "status": "todo",
        "priority": "medium",
        "board": path.parent.name,
        "assignee": "",
        "dueDate": "",
        "tags": [],
        "metadata": {},
    }

    # Parse title from first heading
    in_summary = False
    summary_parts: list[str] = []
    body_parts: list[str] = []

    def _set_meta(key: str, value: str) -> None:
        cleaned = value.strip()
        if not cleaned:
            return

        aliases: dict[str, str] = {
            "state": "status",
            "task_status": "status",
            "prio": "priority",
            "urgency": "priority",
            "project": "mission",
            "objective": "mission",
            "work_item": "task",
            "todo": "task",
            "notebook": "binder",
            "collection": "binder",
            "label": "tags",
            "labels": "tags",
            "tag": "tags",
            "due": "dueDate",
        }
        canonical = aliases.get(key, key)

        if canonical == "status":
            task["status"] = normalize_status(cleaned)
        elif canonical == "priority":
            task["priority"] = normalize_priority(cleaned)
        elif canonical == "tags":
            tags = normalize_tags(task.get("tags") or [])
            tags.extend(normalize_tags(cleaned))
            task["tags"] = normalize_tags(tags)
        elif canonical == "source":
            task["source"] = cleaned
            tags = normalize_tags(task.get("tags") or [])
            tags.append(cleaned)
            task["tags"] = normalize_tags(tags)
        elif canonical in {"assignee", "dueDate", "source_id"}:
            if canonical == "source_id":
                task["id"] = cleaned
            else:
                task[canonical] = cleaned
        elif canonical == "synced_at":
            return
        else:
            task.setdefault("metadata", {})[canonical] = cleaned

    for line in lines:
        if line.startswith("# ") and not task["title"]:
            task["title"] = line[2:].strip()
        elif line.startswith("- ") and ":" in line:
            key, value = line[2:].split(":", 1)
            _set_meta(key.strip().lower(), value)
        elif line == "## Summary":
            in_summary = True
        elif in_summary and line.startswith("- "):
            summary_parts.append(line[2:].strip())
        elif in_summary and line.startswith("## "):
            in_summary = False
        elif (
            in_summary
            and not line.startswith("- ")
            and not line.startswith("## ")
            and line.strip()
        ):
            body_parts.append(line.strip())

    task["status"] = normalize_status(str(task.get("status") or "todo"))
    task["priority"] = normalize_priority(
        str(task.get("priority") or "medium"),
    )
    task["tags"] = normalize_tags(task.get("tags") or [])
    if summary_parts:
        task["description"] = "\n".join(summary_parts)
    elif body_parts:
        task["description"] = "\n".join(body_parts)
    else:
        task["description"] = ""

    return task


def _render_task_markdown(task: dict[str, Any]) -> str:
    """Render a task dict back into canonical .tasker markdown format."""
    tags = normalize_tags(task.get("tags") or [])
    source = str(task.get("source") or (tags[0] if tags else "workflow-api"))
    metadata = {
        "priority": normalize_priority(str(task.get("priority") or "medium")),
        "tags": tags,
    }
    if task.get("assignee"):
        metadata["assignee"] = str(task["assignee"])
    if task.get("dueDate"):
        metadata["due"] = str(task["dueDate"])

    return render_task_markdown(
        title=str(task.get("title") or "Untitled Task"),
        source=source,
        source_id=str(task.get("id") or "unknown"),
        status=normalize_status(str(task.get("status") or "todo")),
        body=str(task.get("description") or ""),
        metadata=metadata,
    )


async def handle_get_task(request: web.Request) -> web.Response:
    """GET /api/workflows/task/{task_id} — fetch task details.

    Returns the parsed task from .tasker markdown files.
    """
    task_id = request.match_info.get("task_id", "")
    if not task_id:
        return web.json_response({"error": "task_id is required"}, status=400)

    md_file = _find_task_file(task_id)
    if not md_file:
        # Try scanning all boards
        return web.json_response({"error": "Task not found"}, status=404)

    task = _parse_task_markdown(md_file)
    if not task:
        return web.json_response({"error": "Failed to parse task"}, status=500)

    return web.json_response(task)


async def handle_update_task(request: web.Request) -> web.Response:
    """PUT /api/workflows/task/{task_id} — update task metadata.

    Body: TaskDetailData-style payload.

    Supports id, title, status, priority, assignee, dueDate,
    description, and tags.
    Returns the updated task.
    """
    task_id = request.match_info.get("task_id", "")
    if not task_id:
        return web.json_response({"error": "task_id is required"}, status=400)

    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)

    md_file = _find_task_file(task_id)
    if not md_file:
        return web.json_response({"error": "Task not found"}, status=404)

    # Read existing task to merge with updates
    existing = _parse_task_markdown(md_file) or {}
    merged = {**existing, **body}
    merged["id"] = task_id

    # Write updated markdown
    new_content = _render_task_markdown(merged)
    md_file.write_text(new_content, encoding="utf-8")

    log.info("Task %s updated in %s", task_id, md_file)
    normalized = _parse_task_markdown(md_file)
    if normalized:
        return web.json_response(normalized)
    return web.json_response(merged)


async def handle_board_health(request: web.Request) -> web.Response:
    """GET /api/workflows/board/{board_id}/health — check board health.

    Returns:
      { status, issues, warning_count, task_count }

    """
    board_id = request.match_info.get("board_id", "")
    if not board_id:
        return web.json_response({"error": "board_id is required"}, status=400)

    tasker = scan_tasker_boards()
    board_data = None
    for board in tasker.get("boards", []):
        if board["name"] == board_id:
            board_data = board
            break

    if not board_data:
        return web.json_response(
            {"error": f"Board '{board_id}' not found"},
            status=404,
        )

    board_path = Path(board_data["path"])
    issues: list[str] = []

    # Scan board files for issues
    for item_file in sorted(board_path.glob("*.md")):
        if is_development_task_file(item_file):
            continue
        try:
            content = item_file.read_text(encoding="utf-8", errors="replace")
            # Check for blocked tasks
            if "- status: blocked" in content:
                title_line = next(
                    (
                        line
                        for line in content.splitlines()
                        if line.startswith("# ")
                    ),
                    item_file.stem,
                )
                issues.append(f"Blocked task: {title_line[2:]}")
            # Check for tasks without title
            if not content.startswith("# "):
                issues.append(f"Missing title in: {item_file.name}")
        except Exception:
            issues.append(f"Unreadable file: {item_file.name}")

    health = {
        "status": "healthy" if len(issues) == 0 else "needs-attention",
        "board_id": board_id,
        "task_count": board_data["count"],
        "issues": issues,
        "warning_count": len(issues),
    }

    return web.json_response(health)


def _new_workflow_id(name: str) -> str:
    base = slugify(name or "workflow")
    return f"wf-{base}-{uuid.uuid4().hex[:8]}"


def _normalize_step(step: Any) -> dict[str, Any] | None:
    if not isinstance(step, dict):
        return None

    step_type = str(step.get("type", "")).strip().lower()
    skill_id = str(step.get("skill_id") or step.get("target") or "").strip()
    if step_type != "skill" or not skill_id:
        return None

    params = step.get("params")
    if not isinstance(params, dict):
        params = {}

    return {
        "type": "skill",
        "skill_id": skill_id,
        "params": params,
    }


def _append_workflow_log(manager, workflow_id: str, event: dict[str, Any]) -> None:
    manager.record_log(
        workflow_id=workflow_id,
        event=event.get("event", ""),
        message=event.get("message", ""),
        level=event.get("level", "info"),
        run_id=event.get("run_id", ""),
        step_index=event.get("step_index", 0),
        skill_id=event.get("skill_id", ""),
    )


async def handle_compile_recipe(request: web.Request) -> web.Response:
    """POST /api/workflows/recipes/compile - validate recipe text (no writes)."""
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)
    recipe_text = str((body or {}).get("recipe_text") or "")
    if not recipe_text.strip():
        return web.json_response({"error": "recipe_text is required"}, status=400)
    from app.services.recipe_compiler import compile_recipe
    from app.skills.registry import get_skill

    def _lookup(skill_id: str):
        skill = get_skill(skill_id)
        return skill.meta if skill is not None else None

    compiled = compile_recipe(recipe_text, skill_lookup=_lookup)
    return web.json_response(compiled)


async def handle_create_workflow(request: web.Request) -> web.Response:
    """POST /api/workflows — create a persistent workflow definition."""
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)

    name = str(body.get("name", "")).strip()
    if not name:
        return web.json_response({"error": "name is required"}, status=400)

    from app.services.recipe_compiler import recipe_version_hash

    raw_steps = body.get("steps")
    if not (isinstance(raw_steps, list) and raw_steps) and not str(body.get("recipe_text") or "").strip():
        return web.json_response(
            {"error": "steps must be a non-empty list"},
            status=400,
        )

    steps: list[dict[str, Any]] = []
    for step in raw_steps or []:
        normalized = _normalize_step(step)
        if not normalized:
            return web.json_response(
                {
                    "error": (
                        "each step must be type=skill with skill_id/target"
                    ),
                },
                status=400,
            )
        steps.append(normalized)

    workflow_id = _new_workflow_id(name)
    manager = get_workflow_manager()
    recipe_text = str(body.get("recipe_text") or "")
    if recipe_text.strip():
        from app.services.recipe_compiler import compile_recipe
        from app.skills.registry import get_skill

        def _lookup(skill_id: str):
            skill = get_skill(skill_id)
            return skill.meta if skill is not None else None

        compiled = compile_recipe(recipe_text, skill_lookup=_lookup)
        if not compiled["ok"]:
            return web.json_response({"error": "Recipe did not compile", "diagnostics": compiled["diagnostics"]}, status=400)
        steps = [{"type": st["type"], "skill_id": st["skill_id"], "params": st["params"], "into": st.get("into")} for st in compiled["steps"]]
        if not name:
            name = compiled["name"] or "Recipe workflow"
    workflow = manager.create_workflow(
        workflow_id=workflow_id,
        name=name,
        steps=steps,
        description=str(body.get("description", "")).strip(),
        schedule=str(body.get("schedule", "manual")).strip() or "manual",
        owner=_active_owner(),
        recipe_text=recipe_text,
        recipe_version_hash=recipe_version_hash(recipe_text) if recipe_text.strip() else "",
        recipe_version=str(body.get("recipe_version") or ""),
    )
    _append_workflow_log(
        manager,
        workflow_id,
        {
            "level": "info",
            "event": "workflow-created",
            "message": f"Created workflow '{name}' with {len(steps)} steps",
        },
    )
    return web.json_response(workflow, status=201)


async def handle_list_workflows(request: web.Request) -> web.Response:
    """GET /api/workflows — list persistent workflow definitions."""
    manager = get_workflow_manager()
    workflows = manager.list_workflows(owner=_active_owner())
    return web.json_response({"workflows": workflows, "count": len(workflows)})


async def _execute_steps(
    *,
    manager,
    context,
    workflow: dict[str, Any],
    workflow_id: str,
    run_id: str,
    owner: str,
    start_index: int,
    deadline: float,
    source: str = "manual",
) -> tuple[list[dict[str, Any]], str, str | None]:
    """Run steps from start_index, checkpointing after each one.

    Before every step the durable cancel flag (791b3 S5) *or* the in-memory
    ``run_control`` flag stops the run, the overall budget expires it, and —
    for manual runs only — a revoked profile (switch/logout mid-run) stops
    it as ``cancelled`` with reason ``access_revoked``. Returns
    ``(rows, status, cancel_reason)``.
    """
    from app.services import run_control
    from app.skills.registry import SERVER_RUN_FIELDS, run_skill_by_id

    # ac963 $ env: recipes encode variable references as {"$ref": "NAME"};
    # the env is seeded from run input (FILE) and fed by earlier INTO outputs.
    # On resume the env is rebuilt from the checkpointed rows so chained
    # refs survive a restart. Scope is still enforced server-side inside
    # each skill (owner from context metadata).
    env: dict[str, Any] = {}
    run_row = manager.get_run(run_id, owner=owner) or {}
    run_input = (run_row.get("admission") or {}).get("input") or {}
    if isinstance(run_input, dict):
        env.update({str(k).upper(): v for k, v in run_input.items() if isinstance(k, str)})
    for done in run_row.get("steps") or []:
        into = (done.get("step") or {}).get("into") if isinstance(done.get("step"), dict) else None
        if into and isinstance(done.get("result"), dict):
            r = done["result"]
            env[str(into).upper()] = r.get("validated_ref") or r.get("preview_ref") or r
    rows: list[dict[str, Any]] = []
    for done in run_row.get("steps") or []:
        if isinstance(done, dict) and done.get("index"):
            rows.append(done)
    for idx, step in enumerate(workflow.get("steps", []), start=1):
        if idx <= start_index:
            continue
        if run_control.is_cancelled(run_id) or manager.is_cancel_requested(run_id=run_id, owner=owner):
            return rows, "cancelled", "user_cancelled"
        if time.monotonic() > deadline:
            return rows, "timed_out", None
        if source not in TRUSTED_SOURCES and not _manual_access_still_valid(owner):
            return rows, "cancelled", "access_revoked"
        skill_id = step.get("skill_id", "")
        raw_params = step.get("params") or {}
        params = {k: (env.get(v["$ref"].upper()) if isinstance(v, dict) and set(v) == {"$ref"} else v) for k, v in raw_params.items()} if isinstance(raw_params, dict) else raw_params
        if isinstance(params, dict) and any(isinstance(v, dict) and set(v) == {"$ref"} for v in params.values()):
            result = {"success": False, "error": "Unresolved $ref in workflow parameters", "reason": "unresolved_ref"}
            params = {}  # fall through to the invalid-params branch below
        step_started = datetime.now(UTC).isoformat()
        try:
            if not isinstance(params, dict) or SERVER_RUN_FIELDS.intersection(params):
                result = {"success": False, "error": "Invalid workflow skill parameters"}
            elif skill_id == "engineering_reconcile":
                # Maintained only by the daily scheduler's standing grant (or an
                # administrator's one-off run in Routines). A workflow step must
                # never spawn recovery unattended: refuse by name, spawn nothing.
                result = {
                    "success": False,
                    "error": (
                        "engineering_reconcile is maintenance-scheduled only; "
                        "use Routines approve & run once"
                    ),
                    "reason": "maintenance_scheduled_only",
                }
            else:
                step_context = replace(
                    context, metadata={**context.metadata, "workflow_id": workflow_id, "step_index": idx}
                )
                result = await run_skill_by_id(str(skill_id), context=step_context, **params)
            if isinstance(result, dict) and result.get("success") and step.get("into"):
                # $VAR binds the skill's primary opaque output when it declares
                # one (validated_ref / preview_ref), else the whole result.
                env[str(step["into"]).upper()] = result.get("validated_ref") or result.get("preview_ref") or result
            success = bool(result.get("success", True))
            rows.append(
                {
                    "index": idx,
                    "type": "skill",
                    "skill_id": skill_id,
                    "step": {"into": step.get("into"), "title": step.get("title", "")},
                    "started_at": step_started,
                    "finished_at": datetime.now(UTC).isoformat(),
                    "success": success,
                    "result": result,
                }
            )
            manager.checkpoint_run(run_id=run_id, steps=rows, owner=owner)
            _append_workflow_log(
                manager,
                workflow_id,
                {
                    "level": "info" if success else "error",
                    "event": "step-finished",
                    "run_id": run_id,
                    "step_index": idx,
                    "skill_id": skill_id,
                    "message": f"Step {idx} {'succeeded' if success else 'failed'}: {skill_id}",
                },
            )
            if not success:
                return rows, "failed", None
        except Exception as exc:
            rows.append(
                {
                    "index": idx,
                    "type": "skill",
                    "skill_id": skill_id,
                    "started_at": step_started,
                    "finished_at": datetime.now(UTC).isoformat(),
                    "success": False,
                    "error": str(exc),
                }
            )
            manager.checkpoint_run(run_id=run_id, steps=rows, owner=owner)
            _append_workflow_log(
                manager,
                workflow_id,
                {
                    "level": "error",
                    "event": "step-exception",
                    "run_id": run_id,
                    "step_index": idx,
                    "skill_id": skill_id,
                    "message": f"Step {idx} crashed: {exc}",
                },
            )
            return rows, "failed", None
    return rows, "completed", None


def _admission_snapshot(owner: str, *, source: str, run_input: dict[str, Any] | None = None) -> dict[str, Any]:
    """Snapshot of the server-derived authority at admission time (receipt)."""
    from app.services.execution_authority import active_profile

    profile_id, role = active_profile()
    return {
        "profile": owner,
        "active_profile": profile_id,
        "role": role,
        "scope": _scope_for_role(role),
        "source": source,
        "admitted_at": datetime.now(UTC).isoformat(),
        "input": run_input or {},
    }


async def _start_run(
    manager,
    workflow: dict[str, Any],
    workflow_id: str,
    owner: str,
    *,
    start_index: int = 0,
    resumed_from: str | None = None,
    run_id: str | None = None,
    mission_id: str | None = None,
    idempotency_key: str | None = None,
    source: str = "manual",
    correlation_id: str | None = None,
    run_input: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Admit a run, execute it with checkpoints, persist the outcome.

    Admission is single-winner: when the idempotency key (or a reused
    deterministic ``run_id``) already has a row, ``start_run`` reports
    ``created=False`` and this function returns that row **without
    executing any step** — replay produces one effect (G1).
    """
    from app.services import run_control

    is_trusted = source in TRUSTED_SOURCES
    if not is_trusted and idempotency_key:
        run_id = run_id or _deterministic_run_id(owner, workflow_id, idempotency_key)
    run_id = run_id or f"run-{uuid.uuid4().hex[:10]}"
    run_started = datetime.now(UTC).isoformat()
    admitted, created = manager.start_run(
        run_id=run_id,
        workflow_id=workflow_id,
        workflow_name=workflow.get("name", ""),
        started_at=run_started,
        owner=owner,
        mission_id=mission_id,
        idempotency_key=idempotency_key,
        source=source,
        correlation_id=correlation_id,
        resumed_from=resumed_from,
        admission=_admission_snapshot(owner, source=source, run_input=run_input),
    )
    if not created:
        return admitted, False
    run_id = admitted["run_id"]
    detail = f", resumed from {resumed_from} at step {start_index}" if resumed_from else ""
    _append_workflow_log(
        manager,
        workflow_id,
        {
            "level": "info",
            "event": "workflow-run-started",
            "run_id": run_id,
            "message": f"Run started ({len(workflow.get('steps', []))} steps){detail}",
        },
    )

    context = _execution_context(owner)
    rows, status, cancel_reason = await _execute_steps(
        manager=manager,
        context=context,
        workflow=workflow,
        workflow_id=workflow_id,
        run_id=run_id,
        owner=owner,
        start_index=start_index,
        deadline=time.monotonic() + RUN_BUDGET_SECONDS,
        source=source,
    )
    run_result = manager.save_run(
        run_id=run_id,
        workflow_id=workflow_id,
        workflow_name=workflow.get("name", ""),
        started_at=run_started,
        finished_at=datetime.now(UTC).isoformat(),
        status=status,
        steps=rows,
        owner=owner,
        mission_id=mission_id,
        cancel_reason=cancel_reason,
    )
    run_control.clear(run_id)
    _append_workflow_log(
        manager,
        workflow_id,
        {
            "level": "info" if status == "completed" else "error",
            "event": "workflow-run-finished",
            "run_id": run_id,
            "message": f"Run finished with status={status}",
        },
    )
    if cancel_reason == "access_revoked":
        _append_workflow_log(
            manager,
            workflow_id,
            {
                "level": "error",
                "event": "workflow-run-revoked",
                "run_id": run_id,
                "message": "Run cancelled: access revoked (profile switched or logged out mid-run)",
            },
        )
    return run_result, True


async def start_workflow_run(
    manager,
    workflow: dict[str, Any],
    workflow_id: str,
    owner: str,
    *,
    run_id: str | None = None,
    start_index: int = 0,
    resumed_from: str | None = None,
    mission_id: str | None = None,
    idempotency_key: str | None = None,
    source: str = "manual",
    correlation_id: str | None = None,
    run_input: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Trusted-service entry point for starting one run (Gate B admission).

    Timing/transition callers pass a deterministic ``run_id`` plus
    ``source``/``correlation_id``; replay of a finished receipt returns the
    existing row and executes nothing.
    """
    result, _created = await _start_run(
        manager,
        workflow,
        workflow_id,
        owner,
        start_index=start_index,
        resumed_from=resumed_from,
        run_id=run_id,
        mission_id=mission_id,
        idempotency_key=idempotency_key,
        source=source,
        correlation_id=correlation_id,
        run_input=run_input,
    )
    return result


def _schedule_background(coro, *, run_id: str) -> asyncio.Task:
    """Run *coro* as a server-side task tracked in ``_background_runs`` by run id."""
    task = asyncio.create_task(coro, name=f"workflow-run:{run_id}")
    _background_runs[run_id] = task

    def _cleanup(_done: asyncio.Task, _run_id: str = run_id) -> None:
        _background_runs.pop(_run_id, None)

    task.add_done_callback(_cleanup)
    return task


def _persist_failed_receipt(
    manager,
    workflow: dict[str, Any],
    workflow_id: str,
    owner: str,
    *,
    reason: str,
    message: str,
    idempotency_key: str | None,
    mission_id: str | None,
) -> dict[str, Any]:
    """Admit then immediately fail a row, so a refusal leaves a durable receipt."""
    run_id = (
        _deterministic_run_id(owner, workflow_id, idempotency_key)
        if idempotency_key
        else f"run-{uuid.uuid4().hex[:10]}"
    )
    now = datetime.now(UTC).isoformat()
    admitted, created = manager.start_run(
        run_id=run_id,
        workflow_id=workflow_id,
        workflow_name=workflow.get("name", ""),
        started_at=now,
        owner=owner,
        mission_id=mission_id,
        idempotency_key=idempotency_key,
        source="manual",
        admission=_admission_snapshot(owner, source="manual"),
    )
    if not created:
        return admitted
    result = manager.save_run(
        run_id=run_id,
        workflow_id=workflow_id,
        workflow_name=workflow.get("name", ""),
        started_at=now,
        finished_at=datetime.now(UTC).isoformat(),
        status="failed",
        steps=[{
            "index": 0,
            "type": "skill",
            "skill_id": "",
            "success": False,
            "result": {"success": False, "reason": reason, "error": message},
        }],
        owner=owner,
        mission_id=mission_id,
    )
    _append_workflow_log(
        manager,
        workflow_id,
        {
            "level": "error",
            "event": "workflow-run-refused",
            "run_id": run_id,
            "message": f"Run refused ({reason}): {message}",
        },
    )
    return result


def _request_header(request: Any, name: str) -> str:
    try:
        headers = getattr(request, "headers", None) or {}
        value = headers.get(name) or headers.get(name.lower())
        return str(value or "").strip()
    except Exception:  # noqa: BLE001 - odd request doubles must not break admission
        return ""


async def _execute_admitted(
    manager,
    workflow: dict[str, Any],
    workflow_id: str,
    owner: str,
    *,
    run_id: str,
    mission_id: str | None,
    start_index: int = 0,
    resumed_from: str | None = None,
) -> None:
    """Execute an already-admitted run to completion (background task body)."""
    from app.services import run_control

    _append_workflow_log(
        manager,
        workflow_id,
        {
            "level": "info",
            "event": "workflow-run-started",
            "run_id": run_id,
            "message": (
                f"Run started ({len(workflow.get('steps', []))} steps)"
                + (f", resumed from {resumed_from} at step {start_index}" if resumed_from else "")
            ),
        },
    )
    context = _execution_context(owner)
    rows, status, cancel_reason = await _execute_steps(
        manager=manager,
        context=context,
        workflow=workflow,
        workflow_id=workflow_id,
        run_id=run_id,
        owner=owner,
        start_index=start_index,
        deadline=time.monotonic() + RUN_BUDGET_SECONDS,
        source="manual",
    )
    admitted = manager.get_run(run_id, owner=owner) or {}
    manager.save_run(
        run_id=run_id,
        workflow_id=workflow_id,
        workflow_name=workflow.get("name", ""),
        started_at=admitted.get("started_at") or datetime.now(UTC).isoformat(),
        finished_at=datetime.now(UTC).isoformat(),
        status=status,
        steps=rows,
        owner=owner,
        mission_id=mission_id,
        cancel_reason=cancel_reason,
    )
    run_control.clear(run_id)
    _append_workflow_log(
        manager,
        workflow_id,
        {
            "level": "info" if status == "completed" else "error",
            "event": "workflow-run-finished",
            "run_id": run_id,
            "message": f"Run finished with status={status}",
        },
    )
    if cancel_reason == "access_revoked":
        _append_workflow_log(
            manager,
            workflow_id,
            {
                "level": "error",
                "event": "workflow-run-revoked",
                "run_id": run_id,
                "message": "Run cancelled: access revoked (profile switched or logged out mid-run)",
            },
        )


async def handle_run_workflow(request: web.Request) -> web.Response:
    """POST /api/workflows/{id}/run — admit one audited manual run (202).

    Gate A contract (791b3): admit a durable row and return it immediately;
    execution continues as a server-side task so tab closure cannot stop
    it. Same ``Idempotency-Key`` (header wins over body) replays the same
    row with ``deduplicated: true`` and executes nothing. A second
    concurrent run is refused 409 naming the running ``run_id``.
    Non-allowlisted recipes are refused before any step, with a persisted
    ``recipe_not_allowlisted`` receipt.
    """
    workflow_id = request.match_info.get("workflow_id", "")
    manager = get_workflow_manager()
    owner = _active_owner()
    workflow = manager.get_workflow(workflow_id, owner=owner)
    if not workflow:
        return web.json_response({"error": "Workflow not found"}, status=404)
    mission_id = ""
    body: Any = None
    try:
        body = await request.json() if callable(getattr(request, "json", None)) else None
    except Exception:
        body = None
    run_input: dict[str, Any] = {}
    if isinstance(body, dict):
        mission_id = str(body.get("mission_id") or "").strip()
        raw_input = body.get("input")
        if isinstance(raw_input, dict):
            run_input = {str(k).upper(): v for k, v in raw_input.items() if isinstance(k, str) and isinstance(v, (str, int, float, bool))}
    if not mission_id:
        try:
            mission_id = str(request.query.get("mission_id") or "").strip()
        except Exception:
            mission_id = ""
    if mission_id:
        try:
            uuid.UUID(mission_id)
        except ValueError:
            return web.json_response({"error": "Invalid mission ID"}, status=400)

    raw_key = _request_header(request, "Idempotency-Key")
    if not raw_key and isinstance(body, dict):
        raw_key = str(body.get("idempotency_key") or "")
    idempotency_key = validate_idempotency_key(raw_key)
    if raw_key.strip() and idempotency_key is None:
        return web.json_response({"error": "Invalid Idempotency-Key"}, status=400)

    if idempotency_key:
        existing = manager.get_run_by_idempotency_key(
            owner=owner, workflow_id=workflow_id, idempotency_key=idempotency_key
        )
        if existing is not None:
            payload = dict(existing)
            payload["deduplicated"] = True
            return web.json_response(payload, status=200)

    running = manager.get_running_run(owner=owner, workflow_id=workflow_id)
    if running is not None:
        return web.json_response(
            {"error": "Workflow run already in progress", "status": "running", "run_id": running["run_id"]},
            status=409,
        )

    violation = recipe_allowlist_violation(workflow)
    if violation is not None:
        receipt = _persist_failed_receipt(
            manager, workflow, workflow_id, owner,
            reason="recipe_not_allowlisted",
            message=f"Manual runs only admit audited recipes; step skill '{violation}' is not allowlisted",
            idempotency_key=idempotency_key,
            mission_id=mission_id or None,
        )
        return web.json_response(receipt, status=200)

    run_id = (
        _deterministic_run_id(owner, workflow_id, idempotency_key)
        if idempotency_key
        else f"run-{uuid.uuid4().hex[:10]}"
    )
    admitted, created = manager.start_run(
        run_id=run_id,
        workflow_id=workflow_id,
        workflow_name=workflow.get("name", ""),
        started_at=datetime.now(UTC).isoformat(),
        owner=owner,
        mission_id=mission_id or None,
        idempotency_key=idempotency_key,
        source="manual",
        admission=_admission_snapshot(owner, source="manual", run_input=run_input),
    )
    if not created:
        payload = dict(admitted)
        payload["deduplicated"] = True
        return web.json_response(payload, status=200)
    _schedule_background(
        _execute_admitted(
            manager, workflow, workflow_id, owner,
            run_id=admitted["run_id"], mission_id=mission_id or None,
        ),
        run_id=admitted["run_id"],
    )
    return web.json_response(admitted, status=202)



async def handle_resume_run(request: web.Request) -> web.Response:
    """POST /api/workflows/runs/{run_id}/resume — continue after the last checkpoint."""
    manager = get_workflow_manager()
    owner = _active_owner()
    run_id = request.match_info.get("run_id", "")
    previous = manager.get_run(run_id, owner=owner)
    if previous is None:
        return web.json_response({"error": "Run not found"}, status=404)
    if previous["status"] == "running":
        return web.json_response(
            {"error": "Run is still running", "status": "running"},
            status=409,
        )
    workflow = manager.get_workflow(previous["workflow_id"], owner=owner)
    if workflow is None:
        return web.json_response({"error": "Workflow not found"}, status=404)
    completed = len(previous.get("steps") or [])
    if completed >= len(workflow.get("steps") or []):
        return web.json_response(
            {"error": "Run has no remaining steps", "status": previous["status"]},
            status=409,
        )
    running = manager.get_running_run(owner=owner, workflow_id=previous["workflow_id"])
    if running is not None:
        return web.json_response(
            {"error": "Workflow run already in progress", "status": "running", "run_id": running["run_id"]},
            status=409,
        )
    violation = recipe_allowlist_violation(workflow)
    if violation is not None:
        receipt = _persist_failed_receipt(
            manager, workflow, previous["workflow_id"], owner,
            reason="recipe_not_allowlisted",
            message=f"Manual runs only admit audited recipes; step skill '{violation}' is not allowlisted",
            idempotency_key=None,
            mission_id=previous.get("mission_id"),
        )
        return web.json_response(receipt, status=200)
    resumed = manager.start_run(
        run_id=f"run-{uuid.uuid4().hex[:10]}",
        workflow_id=previous["workflow_id"],
        workflow_name=workflow.get("name", ""),
        started_at=datetime.now(UTC).isoformat(),
        owner=owner,
        mission_id=previous.get("mission_id"),
        source="manual",
        resumed_from=run_id,
        admission=_admission_snapshot(owner, source="manual"),
    )[0]
    _schedule_background(
        _execute_admitted(
            manager, workflow, previous["workflow_id"], owner,
            run_id=resumed["run_id"], mission_id=previous.get("mission_id"),
            start_index=completed, resumed_from=run_id,
        ),
        run_id=resumed["run_id"],
    )
    return web.json_response(resumed, status=202)


async def handle_cancel_run(request: web.Request) -> web.Response:
    """POST /api/workflows/runs/{run_id}/cancel — request cooperative cancellation."""
    from app.services import run_control

    manager = get_workflow_manager()
    owner = _active_owner()
    run_id = request.match_info.get("run_id", "")
    run = manager.get_run(run_id, owner=owner)
    if run is None:
        return web.json_response({"error": "Run not found"}, status=404)
    if run["status"] != "running":
        return web.json_response(
            {"error": "Run is not running", "status": run["status"]},
            status=409,
        )
    run_control.request_cancel(run_id)
    # Durable twin of the in-memory flag: a restart must not lose a pending
    # cancel (791b3 S5). ``run_control`` stays for connection syncs.
    manager.request_cancel(run_id=run_id, owner=owner, reason="user_cancelled")
    return web.json_response({"status": "cancelling", "run_id": run_id}, status=202)


async def handle_workflow_logs(request: web.Request) -> web.Response:
    """GET /api/workflows/{id}/logs — persistent logs and run history."""
    workflow_id = request.match_info.get("workflow_id", "")
    manager = get_workflow_manager()
    owner = _active_owner()
    workflow = manager.get_workflow(workflow_id, owner=owner)
    if not workflow:
        return web.json_response({"error": "Workflow not found"}, status=404)

    try:
        limit = max(1, min(int(request.query.get("limit", "100")), 500))
    except ValueError:
        limit = 100

    logs = manager.get_logs(workflow_id, limit=limit)
    runs = manager.get_run_history(workflow_id, limit=limit, owner=owner)
    return web.json_response(
        {
            "workflow_id": workflow_id,
            "logs": logs,
            "run_history": runs,
            "log_count": len(logs),
            "run_count": len(runs),
        },
    )


async def handle_workflow_runs(request: web.Request) -> web.Response:
    """GET /api/workflows/runs.

    Fetch recent workflow runs across all workflows.
    """
    manager = get_workflow_manager()

    try:
        limit = max(1, min(int(request.query.get("limit", "100")), 500))
    except ValueError:
        limit = 100

    runs = manager.get_all_runs(limit=limit, owner=_active_owner())
    return web.json_response(
        {
            "runs": runs,
            "count": len(runs),
        },
    )


async def handle_user_missions(request):
    """Profile-scoped objectives use the existing uFlow database, not task projections."""
    from app.flow import binder_engine
    from app.services.identity import get_full_identity
    from app.services.workflow_manager import WorkflowManager
    owner = get_full_identity().get("active_profile_id") or "default"
    manager = WorkflowManager()
    if request.method == "GET":
        return web.json_response({"missions": manager.list_missions(owner)})
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Expected an object")
        if "binder" in body and not isinstance(body["binder"], str):
            raise ValueError("Binder must be text")
        if body.get("binder"):
            binder_engine.get_binder_documents_dir(body['binder'])
        if request.method == "POST":
            intake_id = body.get("intake_id")
            if intake_id is not None and not isinstance(intake_id, str):
                raise ValueError("Mission intake ID must be text")
            mission = manager.create_mission(owner, body.get('title'), body.get('binder') or '', intake_id=intake_id)
        else:
            mission = manager.update_mission(owner, request.match_info['mission_id'], body)
        return web.json_response({"mission": mission}, status=201 if request.method == 'POST' else 200)
    except (KeyError, FileNotFoundError):
        return web.json_response({"error": "Mission or Binder not found"}, status=404)
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
