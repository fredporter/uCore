"""Task delegation HTTP view: one explicit, user-dispatched run."""

from __future__ import annotations

import logging

from aiohttp import web

from .task_delegator import DelegationError, DelegationRefused, delegate

log = logging.getLogger("uflow.delegator.api")


async def handle_task_delegate(request: web.Request) -> web.Response:
    """POST /api/workflow/tasks/{task_id}/delegate — dispatch one bounded run."""
    task_id = request.match_info.get("task_id", "").strip()
    if not task_id:
        return web.json_response({"error": "task_id is required"}, status=400)

    try:
        body = await request.json() if request.can_read_body else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)
    if not isinstance(body, dict):
        return web.json_response({"error": "Expected an object"}, status=400)

    instruction = str(body.get("instruction") or "").strip()
    capabilities = body.get("capabilities")
    if capabilities is not None and not isinstance(capabilities, list):
        return web.json_response({"error": "capabilities must be a list"}, status=400)
    model = body.get("model")
    if model is not None and not isinstance(model, str):
        return web.json_response({"error": "model must be text"}, status=400)

    try:
        result = await delegate(
            task_id,
            instruction,
            capabilities=[str(item) for item in capabilities] if capabilities else None,
            model=model or None,
        )
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except FileNotFoundError:
        return web.json_response({"error": "Task not found"}, status=404)
    except DelegationRefused as exc:
        return web.json_response(
            {"error": str(exc), "refused": True, "capabilities": exc.gaps},
            status=409,
        )
    except DelegationError as exc:
        return web.json_response({"error": str(exc), "status": "failed"}, status=502)

    return web.json_response({"status": "ok", **result})
