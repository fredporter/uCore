"""Read-only context bundle view for one uFlow task."""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import web

from .task_context import build_context, resolve_binder, resolve_mission

log = logging.getLogger("uflow.context.api")


def _resolve_task(task_id: str) -> dict[str, Any] | None:
    from app.api.tasker_api import _find_task_file, _parse_markdown_task
    from app.services.workflow_status import default_tasker_dir

    base = default_tasker_dir()
    if not base.exists():
        return None
    path = _find_task_file(base, task_id)
    return _parse_markdown_task(path) if path else None


async def handle_task_context(request: web.Request) -> web.Response:
    """GET /api/workflow/tasks/{task_id}/context — bounded, deterministic bundle."""
    task_id = request.match_info.get("task_id", "").strip()
    if not task_id:
        return web.json_response({"error": "task_id is required"}, status=400)
    try:
        task = _resolve_task(task_id)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    if not task:
        return web.json_response({"error": "Task not found"}, status=404)

    bundle = build_context(
        task,
        mission=resolve_mission(task),
        binder=resolve_binder(task),
        workspace_id=request.query.get("workspace_id") or None,
    )
    return web.json_response(bundle)
