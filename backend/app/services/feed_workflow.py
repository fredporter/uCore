"""Canonical bridge from Feed activities to markdown-backed user workflow tasks."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.services.tasker_bridge import render_task_markdown, slugify
from app.services.workflow_status import default_tasker_dir


def promote_activity_to_task(
    activity: dict[str, Any],
    *,
    title: str | None = None,
    board: str = "inbox",
    priority: str = "medium",
    binder: str = "Sandbox",
    rule_id: str | None = None,
    project: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    activity_id = int(activity["id"])
    task_title = str(title or activity.get("title") or "Feed item").strip()
    source = str(activity.get("source") or "feed")
    source_id = f"feed-{activity_id}"
    target_dir = default_tasker_dir() / slugify(board or "inbox")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"todo-{slugify(task_title)}-{source_id}.md"
    task_tags = ["user", "feed", source, *(tags or [])]
    if rule_id:
        task_tags.append(f"rule-{slugify(rule_id)}")
    target.write_text(
        render_task_markdown(
            title=task_title,
            source=f"feed:{source}",
            source_id=str(activity_id),
            status="todo",
            body=str(activity.get("content") or ""),
            metadata={"priority": priority, "binder": binder, "project": project or "", "tags": task_tags},
        ),
        encoding="utf-8",
    )
    return {"task_id": target.stem, "path": str(target)}


def record_task_execution(
    task_id: str | None, *, execution_id: str, kind: str,
    executable_id: str, status: str,
) -> str | None:
    """Append an auditable progress event to uFlow-owned task Markdown."""
    if not task_id:
        return None
    task_file = next(default_tasker_dir().rglob(f"{task_id}.md"), None)
    if not task_file:
        return None
    content = task_file.read_text(encoding="utf-8")
    heading = "## Execution history"
    prefix = "\n\n" if not content.endswith("\n") else "\n"
    entry = (
        f"- {datetime.now(UTC).isoformat()} · {kind}:{executable_id} · "
        f"{status} · `{execution_id}`\n"
    )
    if heading in content:
        content = f"{content.rstrip()}\n{entry}"
    else:
        content = f"{content.rstrip()}{prefix}{heading}\n{entry}"
    task_file.write_text(content, encoding="utf-8")
    return str(task_file)


async def project_execution_result(
    feed: Any, *, kind: str, executable_id: str, status: str,
    result: dict[str, Any], task_id: str | None = None,
    project_id: str | None = None, activity_id: int | None = None,
    execution_id: str | None = None,
) -> dict[str, Any]:
    """Persist a result to Feed, then project it to Spool and task history."""
    execution_id = execution_id or f"{kind}-{uuid4().hex}"
    title = f"{kind.title()} finished: {executable_id}"
    metadata = {
        "kind": kind, "executable_id": executable_id, "status": status,
        "result": result, "task_id": task_id, "project_id": project_id,
        "activity_id": activity_id,
    }
    feed_result = await feed.ingest_activity(
        source="workflow", external_id=execution_id, type="execution-result",
        title=title, content=f"{executable_id} {status}", importance=0.6,
        metadata=metadata,
    )
    try:
        from app.services.feed_consumer import FeedConsumer
        FeedConsumer().consume_activity({
            "id": feed_result["id"], "source": "workflow", "type": "execution-result",
            "title": title, "content": f"{executable_id} {status}", "metadata": metadata,
        })
    except Exception:
        pass
    task_path = record_task_execution(
        task_id, execution_id=execution_id, kind=kind,
        executable_id=executable_id, status=status,
    )
    return {"execution_id": execution_id, "feed_id": feed_result["id"], "task_path": task_path}


async def execute_rule_action(
    feed: Any, proposal: dict[str, Any], activity: dict[str, Any]
) -> dict[str, Any]:
    """Execute one explicitly accepted proposal through canonical owners."""
    action = str(proposal["action_type"])
    payload = dict(proposal.get("action_payload") or {})
    if action in {"propose-task", "create-task"}:
        result = promote_activity_to_task(
            activity,
            title=payload.get("title") or activity.get("title"),
            board=str(payload.get("board") or "inbox"),
            priority=str(payload.get("priority") or "medium"),
            binder=str(payload.get("binder") or "Sandbox"),
            rule_id=str(proposal["rule_id"]),
            project=payload.get("project"),
            tags=list(payload.get("tags") or []),
        )
        await feed.link_task_to_activity(
            task_id=result["task_id"], activity_id=int(activity["id"]), link_type="rule"
        )
    elif action in {"assign-binder", "tag", "schedule"}:
        metadata = activity.get("metadata") or {}
        if isinstance(metadata, str):
            import json
            metadata = json.loads(metadata or "{}")
        metadata.update({key: payload[key] for key in ("binder", "tags", "schedule") if payload.get(key)})
        await feed.ingest_activity(
            source=str(activity["source"]), external_id=activity.get("external_id"),
            type=str(activity["type"]), title=str(activity.get("title") or ""),
            content=str(activity.get("content") or ""), url=str(activity.get("url") or ""),
            importance=float(activity.get("importance") or 0.5), metadata=metadata,
        )
        result = {"activity_id": activity["id"], "metadata": metadata}
    elif action == "invoke-skill":
        from app.skills.registry import run_skill_by_id
        executable_id = str(payload.get("executable_id") or "")
        if not executable_id:
            raise ValueError("executable_id is required")
        result = await run_skill_by_id(
            executable_id, execution_authorized=True, **dict(payload.get("inputs") or {})
        )
        if not result.get("success", False):
            raise RuntimeError(str(result.get("error") or result.get("errors") or "Skill failed"))
    elif action == "enqueue-snack":
        from app.models.snack import SnackPriority, SnackType
        from app.services.snackbar_orchestrator import SnackbarOrchestrator
        snack = SnackbarOrchestrator().queue_snack(
            type=SnackType.TASK,
            content={"executable_id": payload.get("executable_id"), "inputs": payload.get("inputs") or {}},
            priority=SnackPriority.NORMAL, source="feed-rule", target=payload.get("project"),
        )
        result = {"snack_id": snack.id, "status": "queued"}
    else:
        raise ValueError(f"Unsupported rule action: {action}")

    projection = await project_execution_result(
        feed, kind="rule", executable_id=str(proposal["rule_id"]), status="completed",
        result=result, task_id=payload.get("task_id"), project_id=payload.get("project"),
        activity_id=int(activity["id"]),
    )
    return {**projection, **result}
