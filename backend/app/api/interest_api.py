"""Interest Digest API — opt-in personal interest preferences (K01/C13).

GET  /api/profile/interests            — load validated prefs + live plan
PUT  /api/profile/interests            — validate + persist prefs
POST /api/profile/interests/pause      — {"paused": true|false} (pause all)
POST /api/profile/interests/run        — plan + enqueue bounded ResearchQueue jobs
GET  /api/binder/{binder_id}/interests — same prefs projected for one Binder

Profile gate is the shared connections ``profile()`` helper (signed-in
profile, local Origin on writes) — no new identity path. The run route
re-plans server-side from stored prefs, refuses paused/disabled/empty,
checks the optional Binder exists server-side, and enqueues through
ResearchQueue (K02 intake owns dedupe/citations/layers). No crawling,
no scheduler: a run is a user press, bounded by stored budgets.
"""
from __future__ import annotations

import logging

from aiohttp import web

from app.api.connections_api import profile
from app.services import interest_profile

log = logging.getLogger("ucore.interest_api")

def register(app: web.Application) -> None:
    app.router.add_get("/api/profile/interests", handle_get)
    app.router.add_put("/api/profile/interests", handle_put)
    app.router.add_post("/api/profile/interests/pause", handle_pause)
    app.router.add_post("/api/profile/interests/run", handle_run)
    app.router.add_get("/api/binder/{binder_id}/interests", handle_binder_interests)

def _owner(request) -> str:
    return profile(request)

def _plan(prefs: dict) -> dict:
    return interest_profile.plan_digest(prefs)

async def handle_get(request: web.Request) -> web.Response:
    prefs = interest_profile.load_preferences(_owner(request))
    return web.json_response({"preferences": prefs, "plan": _plan(prefs), "limits": _limits()})

def _limits() -> dict:
    return {
        "cadences": list(interest_profile.CADENCES),
        "max_sources": interest_profile.MAX_SOURCES,
        "max_keywords": interest_profile.MAX_KEYWORDS,
        "budgets": {
            "max_items_per_run": interest_profile.MAX_ITEMS_PER_RUN,
            "max_time_seconds_per_run": interest_profile.MAX_TIME_SECONDS_PER_RUN,
            "max_storage_bytes": interest_profile.MAX_STORAGE_BYTES,
            "max_network_bytes_per_run": interest_profile.MAX_NETWORK_BYTES_PER_RUN,
        },
    }

async def _read_prefs_body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text="Expected JSON") from None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="Expected an object")
    return body.get("preferences", body) if isinstance(body.get("preferences", body), dict) else body

async def handle_put(request: web.Request) -> web.Response:
    owner = _owner(request)
    body = await _read_prefs_body(request)
    try:
        saved = interest_profile.save_preferences(owner, body)
    except interest_profile.PreferenceError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    return web.json_response({"preferences": saved, "plan": _plan(saved)})

async def handle_pause(request: web.Request) -> web.Response:
    owner = _owner(request)
    try:
        body = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text="Expected JSON") from None
    if not isinstance(body, dict) or not isinstance(body.get("paused"), bool):
        raise web.HTTPBadRequest(text="Expected {\"paused\": true|false}")
    saved = interest_profile.set_paused(owner, body["paused"])
    return web.json_response({"preferences": saved, "plan": _plan(saved)})

def _binder_exists(binder_id: str) -> bool:
    try:
        from app.flow import binder_engine
        binder_engine._existing_binder_dir(binder_id)
        return True
    except Exception:
        return False

async def handle_run(request: web.Request) -> web.Response:
    owner = _owner(request)
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        raise web.HTTPBadRequest(text="Expected JSON") from None
    if body is None:
        body = {}
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="Expected an object")
    prefs = interest_profile.load_preferences(owner)
    plan = _plan(prefs)
    if plan["state"] == "paused":
        raise web.HTTPConflict(text="Interest digest is paused. Resume it before running.")
    if plan["state"] == "disabled":
        raise web.HTTPConflict(text="Interest digest is off. Turn it on in Settings first.")
    if plan["state"] == "empty":
        raise web.HTTPConflict(text="Nothing to fetch: no enabled sources meet the relevance threshold within the budgets.")
    binder = (prefs.get("binder") or "").strip() or None
    from app.core.canon_guard import CanonWriteDenied
    if binder and not _binder_exists(binder):
        raise web.HTTPBadRequest(text=f"Binder '{binder}' was not found. Choose an existing Binder or clear the field.")
    from app.api.research_api import get_queue
    queue = get_queue()
    job_ids: list[str] = []
    try:
        for item in plan["items"]:
            job_id = await queue.enqueue(url=item["url"], binder=binder, tags=item.get("tags") or [], mode="summarise", vault_layer=prefs.get("vault_layer", "user"))
            job_ids.append(job_id)
    except CanonWriteDenied as exc:
        raise web.HTTPForbidden(text=str(exc)) from None
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    if not job_ids:
        raise web.HTTPConflict(text="Nothing was enqueued.")
    saved = interest_profile.record_run(owner, job_ids)
    return web.json_response({"enqueued": job_ids, "plan": plan, "preferences": saved}, status=202)

async def handle_binder_interests(request: web.Request) -> web.Response:
    owner = _owner(request)
    binder_id = request.match_info["binder_id"]
    prefs = interest_profile.load_preferences(owner)
    projection = {
        "binder": binder_id,
        "is_digest_binder": (prefs.get("binder") or "") == binder_id,
        "enabled": prefs["enabled"],
        "paused": prefs["paused"],
        "cadence": prefs["cadence"],
        "keywords": prefs["keywords"],
        "vault_layer": prefs["vault_layer"],
        "source_count": len(prefs["sources"]),
        "last_run_at": prefs["last_run_at"],
    }
    return web.json_response({"interests": projection, "plan": _plan(prefs)})
