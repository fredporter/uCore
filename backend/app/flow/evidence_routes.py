"""Read-only HTTP views over uFlow task evidence."""

from __future__ import annotations

import logging

from aiohttp import web

from .task_evidence import MAX_IDS, EvidenceError, read, summarise

log = logging.getLogger("uflow.evidence.api")


async def handle_task_evidence(request: web.Request) -> web.Response:
    """GET /api/workflow/tasks/{task_id}/evidence — one task's trail, oldest first."""
    task_id = request.match_info.get("task_id", "")
    try:
        limit = int(request.query.get("limit", "100"))
    except (TypeError, ValueError):
        return web.json_response({"error": "limit must be a number"}, status=400)
    try:
        records = read(task_id, limit)
    except EvidenceError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(
        {"task_id": task_id, "count": len(records), "records": records}
    )


async def handle_evidence_summary(request: web.Request) -> web.Response:
    """GET /api/workflow/tasks/evidence-summary?ids=a,b — newest line per task."""
    raw = request.query.get("ids", "")
    ids = [item for item in raw.split(",") if item.strip()]
    if not ids:
        return web.json_response({"error": "ids is required"}, status=400)
    if len(ids) > MAX_IDS:
        return web.json_response(
            {"error": f"ids is limited to {MAX_IDS} tasks"}, status=400
        )
    try:
        summaries = summarise(ids)
    except EvidenceError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"count": len(summaries), "summaries": summaries})
