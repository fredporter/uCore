"""Tasker API — expose .tasker markdown boards as structured data.

Provides:
- GET /api/developer/tasker/boards — list all boards with task counts
- GET /api/developer/tasker/board/{board_name} — list all tasks in a board
- GET /api/developer/tasker/tasks — all tasks across boards (for Kanban)
- GET /api/developer/tasker/summary — aggregate stats by status
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

from aiohttp import web

from app.flow.task_store import DEVELOPMENT_BOARDS, is_development_task
from app.services.tasker_bridge import (
    normalize_priority,
    normalize_status,
    normalize_tags,
    render_task_markdown,
    slugify,
)
from app.services.workflow_status import default_tasker_dir, scan_tasker_boards

log = logging.getLogger("ucore.api.tasker")

USER_EXCLUDED_BOARDS = {
    "active",
    "archive",
    "backlog",
    "dev",
    "developer",
    "engineering",
    "feature",
    "repo",
    "review",
    "sprints",
}

USER_SOURCE_HINTS = (
    "seed-user-workflow",
    "user",
    "vault",
)


def _is_user_workflow_task(task: dict[str, Any]) -> bool:
    """Keep user-workflow tasks and hide obvious dev planning lanes."""
    if is_development_task(task):
        return False
    board = str(task.get("board") or "").strip().lower()
    source = str(task.get("source") or "").strip().lower()
    tags = [str(t).strip().lower() for t in task.get("tags") or []]

    has_user_metadata = bool(
        str(task.get("mission") or "").strip()
        or str(task.get("binder") or "").strip()
        or str(task.get("task") or "").strip(),
    )
    source_signals_user = any(hint in source for hint in USER_SOURCE_HINTS)
    tag_signals_user = any(tag in {"user", "personal", "seed"} for tag in tags)

    if has_user_metadata or source_signals_user or tag_signals_user:
        return True

    if board in USER_EXCLUDED_BOARDS:
        return False

    return True


def _parse_markdown_task(path: Path) -> dict[str, Any]:
    """Parse a single .tasker markdown file into a structured dict.

    Supports both Obsidian-style YAML frontmatter (Properties) and the legacy
    `- key: value` metadata lines, so tasker notes work in Obsidian and in uCore.
    Frontmatter takes precedence over legacy metadata lines.
    """
    content = path.read_text(encoding="utf-8", errors="replace")
    frontmatter, body_content = _parse_frontmatter(content)
    lines = body_content.splitlines()

    task: dict[str, Any] = {
        "id": path.stem,
        "title": "",
        "description": "",
        "status": "todo",
        "priority": "medium",
        "board": path.parent.name,
        "source": "manual",
        "source_id": "",
        "tags": [],
        "file": str(path),
        "body": "",
    }

    in_summary = False
    summary_parts: list[str] = []
    body_parts: list[str] = []

    def _set_meta(key: str, value: str) -> None:
        cleaned = value.strip()
        if not cleaned:
            return

        canonical = _META_ALIASES.get(key, key)

        if canonical == "status":
            task["status"] = normalize_status(cleaned)
        elif canonical == "priority":
            task["priority"] = normalize_priority(cleaned)
        elif canonical == "tags":
            task["tags"] = normalize_tags(cleaned)
        elif canonical in {"mission", "task", "binder"}:
            task[canonical] = cleaned
        else:
            task[canonical] = cleaned

    # ── Legacy `- key: value` metadata lines + body ──────────────
    for line in lines:
        if line.startswith("# ") and not task["title"]:
            task["title"] = line[2:].strip()
        elif line.startswith("- ") and ":" in line:
            key, value = line[2:].split(":", 1)
            _set_meta(key.strip().lower(), value)
            if key.strip().lower() == "source":
                src = value.strip()
                if src and src not in task["tags"]:
                    task["tags"].append(src)
        elif line == "## Summary":
            in_summary = True
        elif in_summary and line.startswith("- "):
            summary_parts.append(line[2:].strip())
        elif in_summary and line.startswith("## "):
            in_summary = False
        elif (
            not line.startswith("#")
            and not line.startswith("-")
            and line.strip()
        ):
            body_parts.append(line.strip())

    # ── Obsidian frontmatter (Properties) — takes precedence ─────
    for key, value in frontmatter.items():
        canonical = _META_ALIASES.get(str(key).strip().lower(), str(key).strip().lower())
        if canonical == "tags":
            task["tags"] = normalize_tags(value)
        elif canonical == "status":
            task["status"] = normalize_status(str(value))
        elif canonical == "priority":
            task["priority"] = normalize_priority(str(value))
        elif canonical in {"mission", "task", "binder", "board"}:
            task[canonical] = str(value).strip()
        elif value is not None:
            task[canonical] = value

    task["description"] = (
        "\n".join(summary_parts)
        if summary_parts
        else "\n".join(body_parts)
    )
    task["body"] = "\n".join(body_parts) if body_parts else task["description"]

    # Derive status from filename prefix (fallback only)
    name_lower = path.stem.lower()
    if not task["status"] or task["status"] == "unknown":
        if name_lower.startswith("done-"):
            task["status"] = "completed"
        elif name_lower.startswith("in-progress-"):
            task["status"] = "in-progress"
        elif name_lower.startswith("todo-"):
            task["status"] = "todo"
        elif name_lower.startswith("wip-"):
            task["status"] = "in-progress"
        elif name_lower.startswith("blocked-"):
            task["status"] = "blocked"

    task["status"] = normalize_status(str(task.get("status") or "todo"))
    task["priority"] = normalize_priority(
        str(task.get("priority") or "medium"),
    )
    task["tags"] = normalize_tags(task.get("tags") or [])

    return task


_META_ALIASES: dict[str, str] = {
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
    "action": "action_type",
    "approval": "approval_status",
    "deadline": "due",
}


def _json_metadata(value: Any) -> Any:
    """YAML timestamps must remain serializable in task API responses."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_metadata(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_metadata(item) for item in value]
    return value


def _parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """Parse an Obsidian-style YAML frontmatter block.

    Returns (meta_dict, remaining_content). If the file has no leading `---`
    block, returns ({}, original_content).
    """
    if not content.startswith("---"):
        return {}, content
    lines = content.splitlines()
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, content
    fm_block = "\n".join(lines[1:end])
    rest = "\n".join(lines[end + 1:])
    try:
        import yaml
        data = yaml.safe_load(fm_block) or {}
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    return _json_metadata(data), rest


async def handle_list_boards(request: web.Request) -> web.Response:
    """GET /api/developer/tasker/boards — list all tasker boards."""
    tasker = scan_tasker_boards()
    return web.json_response(tasker)


async def handle_list_board_tasks(request: web.Request) -> web.Response:
    """GET /api/developer/tasker/board/{board_name}.

    List all tasks in a single board.
    """
    board_name = request.match_info.get("board_name", "")
    if not board_name:
        return web.json_response({"error": "board_name required"}, status=400)

    base = default_tasker_dir()
    board_path = base / board_name
    if board_name.casefold() in DEVELOPMENT_BOARDS or not board_path.is_dir():
        return web.json_response(
            {"error": f"Board '{board_name}' not found"},
            status=404,
        )

    tasks: list[dict[str, Any]] = []
    for md_file in sorted(board_path.glob("*.md")):
        task = _parse_markdown_task(md_file)
        if not is_development_task(task):
            tasks.append(task)

    return web.json_response({
        "board": board_name,
        "path": str(board_path),
        "count": len(tasks),
        "tasks": tasks,
    })


async def handle_all_tasks(request: web.Request) -> web.Response:
    """GET /api/developer/tasker/tasks.

    Return all tasks across all boards for kanban views.
    """
    base = default_tasker_dir()
    tasks: list[dict[str, Any]] = []

    if base.exists():
        for board_dir in sorted(p for p in base.iterdir() if p.is_dir()):
            for md_file in sorted(board_dir.glob("*.md")):
                if md_file.name == "README.md":
                    continue
                task = _parse_markdown_task(md_file)
                if board_dir.name.casefold() not in DEVELOPMENT_BOARDS and not is_development_task(task):
                    tasks.append(task)

    return web.json_response({
        "tasker_dir": str(base),
        "count": len(tasks),
        "tasks": tasks,
    })


async def handle_workflow_tasks(request: web.Request) -> web.Response:
    """GET /api/workflow/tasks.

    Return tasks filtered by board/tag for the workflow surface.

        Query params:
      - board: filter by board name (substring match)
      - tag: filter by tag (exact match)
      - scope: user|all (default: user)
    """
    from app.services.identity import get_full_identity
    active_profile = get_full_identity().get("active_profile_id") or "default"
    base = default_tasker_dir()
    board_filter = request.query.get("board", "").lower()
    tag_filter = request.query.get("tag", "").lower()
    scope = request.query.get("scope", "user").strip().lower() or "user"
    tasks: list[dict[str, Any]] = []

    if base.exists():
        for board_dir in sorted(p for p in base.iterdir() if p.is_dir()):
            if board_filter and board_filter not in board_dir.name.lower():
                continue
            for md_file in sorted(board_dir.glob("*.md")):
                if md_file.name == "README.md":
                    continue
                task = _parse_markdown_task(md_file)
                if is_development_task(task) or board_dir.name.casefold() in DEVELOPMENT_BOARDS or task.get("merged_into"):
                    continue
                if task.get("profile") and task["profile"] != active_profile:
                    continue
                tags = [t.lower() for t in task.get("tags", [])]
                if tag_filter and tag_filter not in tags:
                    continue
                if scope == "user" and not _is_user_workflow_task(task):
                    continue
                tasks.append(task)

    return web.json_response({
        "tasker_dir": str(base),
        "count": len(tasks),
        "scope": scope,
        "board_filter": board_filter or None,
        "tag_filter": tag_filter or None,
        "tasks": tasks,
    })


async def handle_tasker_summary(request: web.Request) -> web.Response:
    """GET /api/developer/tasker/summary — aggregate stats by status."""
    base = default_tasker_dir()
    status_counts: dict[str, int] = {}
    board_counts: dict[str, int] = {}
    total = 0

    if base.exists():
        for board_dir in sorted(p for p in base.iterdir() if p.is_dir()):
            count = 0
            for md_file in board_dir.glob("*.md"):
                if md_file.name == "README.md":
                    continue
                task = _parse_markdown_task(md_file)
                if board_dir.name.casefold() in DEVELOPMENT_BOARDS or is_development_task(task):
                    continue
                status = task.get("status", "todo") or "todo"
                status_counts[status] = status_counts.get(status, 0) + 1
                total += 1
                count += 1
            if count > 0:
                board_counts[board_dir.name] = count

    return web.json_response({
        "tasker_dir": str(base),
        "total": total,
        "by_status": status_counts,
        "by_board": board_counts,
        "status_keys": sorted(status_counts.keys()),
        "board_keys": sorted(board_counts.keys()),
    })


def _find_task_file(base: Path, task_id: str) -> Path | None:
    if not task_id or task_id in {".", ".."} or any(char in task_id for char in "/\\"):
        raise ValueError("Invalid task ID")
    matches = []
    for board_dir in sorted(p for p in base.iterdir() if p.is_dir() and p.name.casefold() not in DEVELOPMENT_BOARDS):
        for candidate in board_dir.glob("*.md"):
            if not candidate.resolve().is_relative_to(base.resolve()):
                continue
            # API records may expose a frontmatter ID rather than the filename.
            # Resolve that stable identity after title/status filename changes.
            task = _parse_markdown_task(candidate)
            if not is_development_task(task) and (candidate.stem == task_id or str(task.get("id")) == task_id):
                matches.append(candidate)
    if len(matches) > 1:
        raise ValueError("Task ID is ambiguous across boards")
    return matches[0] if matches else None


def _build_task_filename(
    status: str,
    title: str,
    source_id: str,
    task_id: str,
) -> str:
    safe_source = slugify(source_id or task_id)
    return f"{normalize_status(status)}-{slugify(title)}-{safe_source}.md"


def _task_metadata_from_record(task: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "id": task.get("id"),
        "board": task.get("board") or "inbox",
        "group": task.get("group") or "",
        "priority": task.get("priority") or "medium",
        "mission": task.get("mission") or "",
        "task": task.get("task") or "",
        "binder": task.get("binder") or "",
        "tags": task.get("tags") or [],
    }
    for k in ("action_type", "action_payload", "approval_status", "due", "rejection_reason", "profile", "collection_id", "merged_into"):
        if k in task and task[k] not in (None, ""):
            metadata[k] = task[k]
    return metadata


def _record_task_evidence(
    before: dict[str, Any],
    after: dict[str, Any],
    patch: dict[str, Any],
) -> None:
    """Append a status transition to uFlow evidence without touching the task file.

    The import is local on purpose: ``app.flow`` re-exports its route module,
    which imports this one, so a module-level import would close the cycle.
    """
    try:
        from app.flow.task_evidence import record_status_change

        record_status_change(before, after, patch)
    except Exception:  # an audit trail must never block a task write
        log.debug("Task evidence append skipped", exc_info=True)


def _update_task_file(
    *,
    base: Path,
    task_id: str,
    patch: dict[str, Any],
) -> dict[str, Any]:
    source_path = _find_task_file(base, task_id)
    if not source_path:
        raise FileNotFoundError(task_id)

    current = _parse_markdown_task(source_path)

    new_status = normalize_status(
        str(patch.get("status") or current.get("status") or "todo"),
    )
    new_priority = normalize_priority(
        str(patch.get("priority") or current.get("priority") or "medium"),
    )
    new_board = str(
        patch.get("board") or current.get("board") or source_path.parent.name,
    ).strip() or source_path.parent.name
    new_title = (
        str(patch.get("title") or current.get("title") or "Untitled").strip()
        or "Untitled"
    )
    new_tags = normalize_tags(
        patch.get("tags") if "tags" in patch else current.get("tags") or [],
    )
    if is_development_task({"board": new_board, "title": new_title, "tags": new_tags}):
        raise ValueError("Development work belongs in uEngineering")
    new_body = str(
        patch["body"] if "body" in patch else (
            current.get("body") or current.get("description") or ""
        ),
    ).strip()
    source = str(current.get("source") or "manual")
    source_id = str(current.get("source_id") or task_id)

    original_metadata, original_body = _parse_frontmatter(source_path.read_text(encoding="utf-8"))
    metadata = {**original_metadata, **_task_metadata_from_record(current)}
    metadata["priority"] = new_priority
    metadata["tags"] = new_tags
    metadata["board"] = new_board
    for key in ("binder", "group", "mission"):
        if key in patch:
            if not isinstance(patch[key], str):
                raise ValueError(f"{key} must be text")
            metadata[key] = patch[key].strip()
            if key == "binder":
                metadata.pop("notebook", None)
                metadata.pop("collection", None)
    for k in ("action_type", "action_payload", "approval_status", "due", "rejection_reason", "profile", "collection_id", "merged_into"):
        if k in patch:
            metadata[k] = patch[k]

    if new_board in {".", ".."} or any(char in new_board for char in "/\\"):
        raise ValueError("Invalid board")
    target_dir = base / new_board
    if not target_dir.resolve().is_relative_to(base.resolve()):
        raise ValueError("Board must remain inside the task workspace")
    target_dir.mkdir(parents=True, exist_ok=True)

    filename = _build_task_filename(new_status, new_title, source_id, task_id)
    target_path = target_dir / filename

    content = render_task_markdown(
        title=new_title,
        source=source,
        source_id=source_id,
        status=new_status,
        body=new_body,
        metadata=metadata,
    )
    # Membership/status edits must not flatten Markdown headings, lists or links.
    if original_metadata and "body" not in patch and "title" not in patch:
        header = content.split("\n---\n", 1)[0]
        content = header + "\n---\n" + original_body + "\n"
    if target_path.exists() and source_path.resolve() != target_path.resolve():
        raise ValueError("A different task already uses that filename")
    temporary = target_path.with_suffix(".md.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(target_path)

    if source_path.resolve() != target_path.resolve() and source_path.exists():
        source_path.unlink(missing_ok=True)

    updated = _parse_markdown_task(target_path)
    _record_task_evidence(current, updated, patch)
    return {
        "updated": updated,
        "path": str(target_path),
        "source_path": str(source_path),
    }


async def handle_update_task(request: web.Request) -> web.Response:
    """PATCH /api/developer/tasker/tasks/{task_id}.

    Update Tasker-backed markdown task state for kanban/list transitions.
    """
    task_id = request.match_info.get("task_id", "").strip()
    if not task_id:
        return web.json_response({"error": "task_id required"}, status=400)

    try:
        patch = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON payload"}, status=400)

    if not isinstance(patch, dict):
        return web.json_response(
            {"error": "Invalid patch payload"},
            status=400,
        )

    base = default_tasker_dir()
    if not base.exists():
        return web.json_response(
            {"error": "Tasker directory not found"},
            status=404,
        )

    try:
        result = _update_task_file(base=base, task_id=task_id, patch=patch)
    except FileNotFoundError:
        return web.json_response(
            {"error": f"Task '{task_id}' not found"},
            status=404,
        )
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        log.exception("Task update failed")
        return web.json_response(
            {"error": f"task_update_failed: {exc}"},
            status=500,
        )

    return web.json_response({
        "status": "ok",
        "task_id": task_id,
        **result,
    })


def _create_workflow_task(base: Path, body: dict[str, Any], *, github_run: str | None = None) -> dict[str, Any]:
    """Create user work through uFlow's canonical Markdown storage."""
    from app.services.identity import get_full_identity
    from app.services.tasker_ops import write_task_markdown
    profile = get_full_identity().get("active_profile_id") or "default"

    title = str(body.get("title") or "").strip()
    if not title:
        raise ValueError("Task title is required")
    board = str(body.get("board") or "inbox").strip()
    if is_development_task({**body, "board": board, "title": title}):
        raise ValueError("Development work belongs in uEngineering")
    due = date.fromisoformat(body["due"]).isoformat() if body.get("due") else ""
    task_id = str(uuid.uuid4())
    if "intake_position" in body:
        position = body["intake_position"]
        mission_id = str(uuid.UUID(body.get("mission") or ""))
        if type(position) is not int or position < 0:
            raise ValueError("Invalid mission task position")
        task_id = str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(["mission-intake", profile, mission_id, position])))
    if github_run:
        task_id = str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps([profile, github_run.lower()])))
    if github_run or "intake_position" in body:
        existing_path = _find_task_file(base, task_id)
        if existing_path:
            existing = _parse_markdown_task(existing_path)
            if existing.get("profile", "default") != profile:
                raise ValueError("Follow-up belongs to another profile")
            return {"updated": existing, "existing": True}
    result = write_task_markdown(
        title=title, board=board, status="todo", body=str(body.get("body") or ""),
        source="user", source_id=task_id, tasker_dir=str(base),
        metadata={"id": task_id, "board": board, "profile": profile,
                  "binder": str(body.get("binder") or "").strip(),
                  "mission": str(body.get("mission") or "").strip(),
                  **({"due": due} if due else {}),
                  "group": str(body.get("group") or "").strip(),
                  "priority": normalize_priority(str(body.get("priority") or "medium")),
                  "tags": normalize_tags(body.get("tags") or [])},
    )
    return {"updated": _parse_markdown_task(Path(result["path"]))}


async def handle_workflow_lists(request: web.Request) -> web.Response:
    from app.services.identity import get_full_identity
    owner = get_full_identity().get("active_profile_id") or "default"
    base = default_tasker_dir()
    data = scan_tasker_boards(base)
    visible = []
    for board in data["boards"]:
        directory = base / board["name"]
        if not directory.resolve().is_relative_to(base.resolve()):
            continue
        marker = directory / "list.json"
        explicit_user = False
        if marker.is_file():
            try:
                marker_data = json.loads(marker.read_text())
                explicit_user = marker_data.get("scope") == "user" and marker_data.get("profile", "default") == owner
            except (ValueError, AttributeError):
                pass
        user_tasks = [_parse_markdown_task(path) for path in directory.glob("*.md") if path.name != "README.md"]
        user_tasks = [task for task in user_tasks if _is_user_workflow_task(task) and not task.get("merged_into") and task.get("profile", "default") == owner]
        if explicit_user or user_tasks or (owner == "default" and board["name"].lower() not in USER_EXCLUDED_BOARDS and not board["name"].startswith("user-")):
            visible.append({**board, "count": len(user_tasks)})
    return web.json_response({"boards": visible})


async def handle_create_workflow_list(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        name = str(body.get("name") or "").strip()
        if not name or name in {".", ".."} or any(char in name for char in "/\\"):
            raise ValueError("Choose a list name without path separators")
        if name.casefold() in DEVELOPMENT_BOARDS:
            raise ValueError("Development lists belong in uEngineering")
        base = default_tasker_dir().resolve()
        destination = (base / name).resolve()
        if not destination.is_relative_to(base):
            raise ValueError("List must remain in the task workspace")
        destination.mkdir(parents=True, exist_ok=False)
        from app.services.identity import get_full_identity
        owner = get_full_identity().get("active_profile_id") or "default"
        (destination / "list.json").write_text(json.dumps({"scope": "user", "title": name, "profile": owner}), encoding="utf-8")
        return web.json_response({"name": name}, status=201)
    except FileExistsError:
        return web.json_response({"error": "A list with this name already exists"}, status=409)
    except (ValueError, TypeError, AttributeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def handle_create_workflow_task(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Expected a task object")
        return web.json_response(_create_workflow_task(default_tasker_dir(), body), status=201)
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def handle_github_follow_up(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("Expected a GitHub run object")
        url = str(data.get("url") or "")
        match = re.fullmatch(
            r"https://github\.com/([A-Za-z0-9_-]+/[A-Za-z0-9_.-]+)/actions/runs/([1-9][0-9]*)",
            url,
        )
        branch = str(data.get("branch") or "")
        commit = str(data.get("commit") or "")
        if not match or not branch or len(branch) > 255 or any(ord(c) < 32 for c in branch):
            raise ValueError("A GitHub Actions run URL and branch are required")
        if not re.fullmatch(r"[0-9a-fA-F]{40}", commit):
            raise ValueError("A full commit SHA is required")
        repo = match[1]
        result = _create_workflow_task(default_tasker_dir(), {
            "title": f"Investigate failed GitHub Actions run {match[2]}",
            "body": f"Repository: {repo}\nBranch: {branch}\nCommit: {commit}\nRun: <{url}>",
            "tags": ["github-actions"],
        }, github_run=url)
        return web.json_response(result, status=200 if result.get("existing") else 201)
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def handle_duplicate_workflow_task(request: web.Request) -> web.Response:
    try:
        base = default_tasker_dir()
        path = _find_task_file(base, request.match_info["task_id"])
        if path is None:
            return web.json_response({"error": "Task not found"}, status=404)
        body = await request.json() if request.body_exists else {}
        if not isinstance(body, dict):
            raise ValueError("Expected an object")
        task = _parse_markdown_task(path)
        # Copies are new user tasks; never duplicate execution approvals/actions.
        copy = {key: task.get(key) for key in ("board", "binder", "mission", "group", "priority", "tags", "body")}
        copy.update({key: body[key] for key in ("board", "binder", "mission", "group") if key in body})
        copy["title"] = task["title"] + " (copy)"
        return web.json_response(_create_workflow_task(base, copy), status=201)
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def handle_execute_task_action(request: web.Request) -> web.Response:
    """POST /api/workflow/tasks/{task_id}/execute-action — Execute approved automation."""
    task_id = request.match_info.get("task_id", "").strip()
    if not task_id:
        return web.json_response({"error": "task_id required"}, status=400)

    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)

    action_type = body.get("action_type", "shortcut")
    payload = body.get("payload") or body

    from app.services.task_action_bridge import TaskActionBridge

    bridge = TaskActionBridge()
    result = bridge.execute_action(task_id=task_id, action_type=action_type, payload=payload)
    return web.json_response(result, status=200 if result.get("ok") else 500)


async def handle_sync_task_reminders(request: web.Request) -> web.Response:
    """POST /api/workflow/tasks/{task_id}/sync-reminders — Push task to Apple Reminders."""
    task_id = request.match_info.get("task_id", "").strip()
    if not task_id:
        return web.json_response({"error": "task_id required"}, status=400)

    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        body = {}

    from app.services.task_action_bridge import TaskActionBridge

    bridge = TaskActionBridge()
    result = bridge.execute_action(task_id=task_id, action_type="apple_reminders", payload=body)
    return web.json_response(result, status=200 if result.get("ok") else 500)


async def handle_action_to_task(request: web.Request) -> web.Response:
    """POST /api/workflow/tasks/action-to-task — Ingest an activity/event into a .tasker task."""
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)

    activity = body.get("activity") or body
    board = str(body.get("board") or "inbox")
    suggested_action = body.get("suggested_action")

    from app.services.task_action_bridge import TaskActionBridge

    bridge = TaskActionBridge()
    result = bridge.action_to_task(activity_event=activity, board=board, suggested_action=suggested_action)
    return web.json_response(result, status=200 if result.get("ok") else 500)


async def handle_link_task_action(request: web.Request) -> web.Response:
    """POST /api/workflow/tasks/{task_id}/actions — Link an automation action to a task."""
    task_id = request.match_info.get("task_id", "").strip()
    if not task_id:
        return web.json_response({"error": "task_id required"}, status=400)

    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)

    action_type = str(body.get("action_type") or "").strip()
    if not action_type:
        return web.json_response({"error": "action_type required"}, status=400)

    payload = body.get("payload") or {}
    requires_approval = bool(body.get("requires_approval", True))

    from app.services.task_action_bridge import TaskActionBridge

    bridge = TaskActionBridge()
    result = bridge.link_action_to_task(
        task_id=task_id,
        action_type=action_type,
        payload=payload,
        requires_approval=requires_approval,
    )
    return web.json_response(result, status=200 if result.get("ok") else 404)


async def handle_approve_task_action(request: web.Request) -> web.Response:
    """POST /api/workflow/tasks/{task_id}/approve — Approve and optionally execute a task action."""
    task_id = request.match_info.get("task_id", "").strip()
    if not task_id:
        return web.json_response({"error": "task_id required"}, status=400)

    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        body = {}

    execute_now = bool(body.get("execute_now", True))

    from app.services.task_action_bridge import TaskActionBridge

    bridge = TaskActionBridge()
    result = bridge.approve_task_action(task_id=task_id, execute_now=execute_now)
    return web.json_response(result, status=200 if result.get("ok") else 500)


async def handle_reject_task_action(request: web.Request) -> web.Response:
    """POST /api/workflow/tasks/{task_id}/reject — Reject a pending task action."""
    task_id = request.match_info.get("task_id", "").strip()
    if not task_id:
        return web.json_response({"error": "task_id required"}, status=400)

    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        body = {}

    reason = str(body.get("reason", ""))

    from app.services.task_action_bridge import TaskActionBridge

    bridge = TaskActionBridge()
    result = bridge.reject_task_action(task_id=task_id, reason=reason)
    return web.json_response(result, status=200 if result.get("ok") else 404)


async def handle_sync_reminders_inbound(request: web.Request) -> web.Response:
    """POST /api/workflow/sync/apple-reminders/inbound — Inbound sync from Apple Reminders into Tasker."""
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        body = {}

    list_name = body.get("list_name")
    limit = int(body.get("limit", 50))
    default_board = str(body.get("board") or "inbox")

    from app.services.task_action_bridge import TaskActionBridge

    bridge = TaskActionBridge()
    result = bridge.sync_inbound_reminders(list_name=list_name, limit=limit, default_board=default_board)
    return web.json_response(result, status=200 if result.get("ok") else 500)


async def handle_sync_reminders_outbound(request: web.Request) -> web.Response:
    """POST /api/workflow/sync/apple-reminders/outbound — Outbound sync from Tasker binder to Apple Reminders."""
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        body = {}

    binder = str(body.get("binder") or "uDos")
    list_name = body.get("list_name")

    from app.services.task_action_bridge import TaskActionBridge

    bridge = TaskActionBridge()
    result = bridge.sync_outbound_binder(binder=binder, list_name=list_name)
    return web.json_response(result, status=200 if result.get("ok") else 500)


def register_tasker_routes(app: web.Application) -> None:
    """Register tasker API routes under /api/developer/tasker/ and /api/workflow/."""
    app.router.add_get("/api/developer/tasker/boards", handle_list_boards)
    app.router.add_get(
        "/api/developer/tasker/board/{board_name}",
        handle_list_board_tasks,
    )
    app.router.add_get("/api/developer/tasker/tasks", handle_all_tasks)
    app.router.add_patch(
        "/api/developer/tasker/tasks/{task_id}",
        handle_update_task,
    )
    app.router.add_get("/api/developer/tasker/summary", handle_tasker_summary)
    app.router.add_get("/api/workflow/lists", handle_workflow_lists)
    app.router.add_post("/api/workflow/lists", handle_create_workflow_list)
    app.router.add_post("/api/workflow/tasks", handle_create_workflow_task)
    app.router.add_post("/api/workflow/tasks/github-follow-up", handle_github_follow_up)
    app.router.add_post("/api/workflow/tasks/{task_id}/duplicate", handle_duplicate_workflow_task)
    app.router.add_patch("/api/workflow/tasks/{task_id}", handle_update_task)
    app.router.add_post("/api/workflow/tasks/action-to-task", handle_action_to_task)
    app.router.add_post("/api/workflow/tasks/{task_id}/actions", handle_link_task_action)
    app.router.add_post("/api/workflow/tasks/{task_id}/approve", handle_approve_task_action)
    app.router.add_post("/api/workflow/tasks/{task_id}/reject", handle_reject_task_action)
    app.router.add_post("/api/workflow/tasks/{task_id}/execute-action", handle_execute_task_action)
    app.router.add_post("/api/workflow/tasks/{task_id}/sync-reminders", handle_sync_task_reminders)
    app.router.add_post("/api/workflow/sync/apple-reminders/inbound", handle_sync_reminders_inbound)
    app.router.add_post("/api/workflow/sync/apple-reminders/outbound", handle_sync_reminders_outbound)

