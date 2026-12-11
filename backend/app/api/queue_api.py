"""GET /api/queue — read-only unified background-job receipts (A07/C07).

Projects workflow, research, model-download, app-install and sync records
through ``app.services.unified_queue``. The endpoint performs zero writes and
exposes no cancel/retry actions; each source's own panel keeps those.

Per-source authority is reused, not replaced (D5):
* workflow runs are confined to the server-resolved workflow owner;
* model-download receipts require the ``local_models`` assistant capability;
* connection sync receipts are confined to the caller's profile;
* research keeps its current local-trust behaviour (no owner column exists);
* app receipts are failed attempts only, read without payload hashing.
"""
from __future__ import annotations

import logging
import uuid

from aiohttp import web

from app.services.unified_queue import BUCKETS, KINDS, UnifiedQueue, default_providers

log = logging.getLogger("ucore.api.queue")


def _invalid(message: str) -> web.Response:
    return web.json_response({"error": message}, status=400)


async def handle_queue(request: web.Request) -> web.Response:
    """GET /api/queue?mission_id=&kind=&bucket=&active=1&limit="""
    mission_id = (request.query.get("mission_id") or "").strip() or None
    if mission_id is not None:
        try:
            uuid.UUID(mission_id)
        except ValueError:
            return _invalid("Invalid mission ID")
    kind = (request.query.get("kind") or "").strip() or None
    if kind is not None and kind not in KINDS:
        return _invalid(f"kind: '{kind}' is not one of {', '.join(KINDS)}")
    bucket = (request.query.get("bucket") or "").strip() or None
    if bucket is not None and bucket not in BUCKETS:
        return _invalid(f"bucket: '{bucket}' is not one of {', '.join(BUCKETS)}")
    try:
        limit = max(1, min(int(request.query.get("limit", "50")), 500))
    except ValueError:
        return _invalid("limit must be an integer")
    active_only = request.query.get("active") in ("1", "true")

    # Per-source guards (D5): workflow owner + connection profile are
    # server-resolved; model receipts need the local-models capability.
    from app.api import local_assistant_api
    from app.api.connections_api import profile as _connection_profile
    from app.flow.workflow_api import _active_owner

    owner = _active_owner()
    connection_profile = _connection_profile(request)
    try:
        local_assistant_api.active_assistant_profile(request, "local_models")
        model_queue = request.app.get("model_download_queue") if hasattr(request.app, "get") else None
    except Exception:  # noqa: BLE001 - capability denied: drop model receipts
        model_queue = _denied_model_queue()
        roundtable_queue = _denied_model_queue()
        app_run_queue = _denied_model_queue()
        curation_queue = _denied_model_queue()
    else:
        roundtable_queue = (
            request.app.get("roundtable_queue") if hasattr(request.app, "get") else None
        )
        app_run_queue = (
            request.app.get("app_run_queue") if hasattr(request.app, "get") else None
        )
        curation_queue = (
            request.app.get("curation_queue") if hasattr(request.app, "get") else None
        )

    queue = request.app.get("unified_queue") if hasattr(request.app, "get") else None
    if queue is None:
        queue = UnifiedQueue(providers=default_providers(
            owner=owner, profile=connection_profile, model_queue=model_queue,
            roundtable_queue=roundtable_queue, app_run_queue=app_run_queue,
            curation_queue=curation_queue,
        ))
    receipts = await queue.collect(
        mission_id=mission_id, kind=kind, bucket=bucket,
        active_only=active_only, limit=limit,
    )
    return web.json_response({
        "jobs": receipts,
        "count": len(receipts),
        "filters": {
            "mission_id": mission_id, "kind": kind, "bucket": bucket,
            "active": active_only, "limit": limit,
        },
    })


class _DeniedModelQueue:
    """Capability-denied stand-in: contributes no model-download receipts."""

    def list_jobs(self, *, active_only: bool = False, limit: int = 50,
                  mission_id: str | None = None) -> list:
        return []


def _denied_model_queue() -> _DeniedModelQueue:
    return _DeniedModelQueue()


def register_queue_routes(app: web.Application) -> None:
    """Register the unified Queue endpoint (read-only)."""
    app.router.add_get("/api/queue", handle_queue)
    log.info("Registered unified Queue API route")
