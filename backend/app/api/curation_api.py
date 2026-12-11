"""Curation API -- bounded dry-run review pipeline surface (K10, S3).

``POST /api/curation`` (202 + job_id) enqueues a dry-run job over explicit
server-resolved refs; list/status/diff are reads; cancel/retry are the only
other writes. Every handler requires an authenticated non-guest profile
(D4, today's predicates only -- K09 owns the closure permission matrix).
``dry_run: false`` is refused in pass 1. ``mission_id`` is explicit-UUID only.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from aiohttp import web

from app.services.curation_pipeline import CurationQueue, CurationRefused, get_curation_queue

log = logging.getLogger("ucore.api.curation")

FORBIDDEN = "Your active profile does not have this capability."


def _queue(request: web.Request) -> CurationQueue:
    try:
        queue = request.app.get("curation_queue")
    except Exception:  # noqa: BLE001 - mocked requests in tests
        queue = None
    return queue or get_curation_queue()


def _require_authenticated(request: web.Request) -> None:
    """Authenticated non-guest gate reusing today's predicates (D4).

    Refuses unauthenticated, empty-profile and guest-role identities.
    Wizard/canon authority is deliberately NOT required or claimed in
    pass 1; closure permission qualification waits on K09 (``a46e5``).
    """
    from app.services.identity import get_full_identity

    identity = get_full_identity()
    profile = identity.get("active_profile") or {}
    role = str(profile.get("role") or "").strip().casefold()
    if (not identity.get("authenticated")
            or not str(identity.get("active_profile_id") or "").strip()
            or role in ("", "guest")):
        raise web.HTTPForbidden(text=FORBIDDEN)


def _validated_mission(value: Any) -> str | None:
    raw = value.get("mission_id") if isinstance(value, dict) else None
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise web.HTTPBadRequest(text="Invalid mission ID")
    mission_id = raw.strip()
    try:
        uuid.UUID(mission_id)
    except ValueError:
        raise web.HTTPBadRequest(text="Invalid mission ID") from None
    return mission_id


async def _json_body(request: web.Request) -> dict[str, Any]:
    try:
        value = await request.json()
    except Exception:  # noqa: BLE001 - bodyless posts remain possible where allowed
        return {}
    return value if isinstance(value, dict) else {}


async def handle_create_job(request: web.Request) -> web.Response:
    """POST /api/curation -- 202 + job, or 400/403 when refused."""
    _require_authenticated(request)
    value = await _json_body(request)
    refs = value.get("refs")
    if not isinstance(refs, list) or not refs:
        raise web.HTTPBadRequest(text="refs must be a non-empty list of {root, path} items")
    if value.get("dry_run", True) is not True:
        raise web.HTTPBadRequest(
            text="Curation pass 1 is dry-run only; refusing a non-dry-run request")
    mission_id = _validated_mission(value)
    title = value.get("title") if isinstance(value.get("title"), str) else ""
    try:
        job = await _queue(request).enqueue(refs, mission_id=mission_id, dry_run=True, title=title)
    except CurationRefused as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    return web.json_response({**job, "job_id": job["id"]}, status=202)


async def handle_list_jobs(request: web.Request) -> web.Response:
    _require_authenticated(request)
    active = request.query.get("active") in ("1", "true")
    mission_id = (request.query.get("mission_id") or "").strip() or None
    if mission_id is not None:
        try:
            uuid.UUID(mission_id)
        except ValueError:
            return web.json_response({"error": "Invalid mission ID"}, status=400)
    try:
        limit = max(1, min(int(request.query.get("limit", "50")), 500))
    except ValueError:
        return web.json_response({"error": "limit must be an integer"}, status=400)
    jobs = _queue(request).list_jobs(active_only=active, mission_id=mission_id, limit=limit)
    return web.json_response({"jobs": jobs, "count": len(jobs)})


async def handle_get_job(request: web.Request) -> web.Response:
    _require_authenticated(request)
    job = _queue(request).get(request.match_info["job_id"])
    if job is None:
        raise web.HTTPNotFound(text="Curation job not found")
    return web.json_response(job)


async def handle_get_diff(request: web.Request) -> web.Response:
    _require_authenticated(request)
    job = _queue(request).get(request.match_info["job_id"])
    if job is None:
        raise web.HTTPNotFound(text="Curation job not found")
    return web.json_response({
        "job_id": job["id"], "state": job["state"], "dry_run": job["dry_run"],
        "diff": job["diff"],
        "report_digest": (job["report"] or {}).get("digest"),
    })


async def handle_cancel_job(request: web.Request) -> web.Response:
    _require_authenticated(request)
    try:
        job = await _queue(request).cancel(request.match_info["job_id"])
    except KeyError:
        raise web.HTTPNotFound(text="Curation job not found") from None
    return web.json_response(job)


async def handle_retry_job(request: web.Request) -> web.Response:
    _require_authenticated(request)
    try:
        job = await _queue(request).retry(request.match_info["job_id"])
    except KeyError:
        raise web.HTTPNotFound(text="Curation job not found") from None
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    return web.json_response(job)


def register_curation_routes(app: web.Application) -> None:
    """Register the bounded curation endpoints (K10 pass 1, dry-run only)."""
    app.router.add_post("/api/curation", handle_create_job)
    app.router.add_get("/api/curation", handle_list_jobs)
    app.router.add_get("/api/curation/{job_id}", handle_get_job)
    app.router.add_get("/api/curation/{job_id}/diff", handle_get_diff)
    app.router.add_post("/api/curation/{job_id}/cancel", handle_cancel_job)
    app.router.add_post("/api/curation/{job_id}/retry", handle_retry_job)
    log.info("Registered curation API routes")
