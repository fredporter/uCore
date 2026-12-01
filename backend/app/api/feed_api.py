"""Feed API — REST endpoints for the Feed System (Pod/Nugget/Seed/Slate/Spool).

GET  /api/feed/query     — query activities by source, timeframe, importance
POST /api/feed/ingest    — ingest a user activity event
GET  /api/feed/suggest   — generate binder suggestions from feed activity
POST /api/feed/link      — link a .tasker task to a feed activity
"""
from __future__ import annotations

import logging

from aiohttp import web

log = logging.getLogger("ucore.api.feed")

# Lazy singleton
_feed_server = None


def _get_feed_server():
    global _feed_server
    if _feed_server is None:
        from app.services.feed_store import FeedServer
        _feed_server = FeedServer()
    return _feed_server


async def handle_feed_ingest(request: web.Request) -> web.Response:
    """POST /api/feed/ingest — ingest an activity event."""
    try:
        body = await request.json()
    except Exception:
        return web.json_response(
            {"error": "Invalid JSON body"}, status=400,
        )

    source = body.get("source", "")
    activity_type = body.get("type", "")
    if not source or not activity_type:
        return web.json_response(
            {"error": "source and type are required"}, status=400,
        )

    server = _get_feed_server()
    result = await server.ingest_activity(
        source=source,
        type=activity_type,
        title=body.get("title", ""),
        content=body.get("content", ""),
        url=body.get("url", ""),
        contact_name=body.get("contact_name", ""),
        importance=float(body.get("importance", 0.5)),
        metadata=body.get("metadata"),
        external_id=body.get("external_id"),
    )

    # Bridge to Spool
    try:
        from app.services.feed_consumer import FeedConsumer
        consumer = FeedConsumer()
        consumer.consume_activity(body)
    except ImportError:
        log.debug("FeedConsumer not available, skipping spool bridge")

    return web.json_response(result)


async def handle_feed_query(request: web.Request) -> web.Response:
    """GET /api/feed/query — query activities."""
    source = request.query.get("source")
    since = request.query.get("since")
    limit = int(request.query.get("limit", "50"))
    importance_min = float(request.query.get("importance_min", "0"))

    server = _get_feed_server()
    activities = await server.query_feed(
        source=source,
        since=since,
        limit=limit,
        importance_min=importance_min,
    )
    return web.json_response({"activities": activities, "count": len(activities)})


async def handle_feed_suggest(request: web.Request) -> web.Response:
    """GET /api/feed/suggest — generate binder suggestions."""
    min_confidence = float(request.query.get("min_confidence", "0.5"))

    server = _get_feed_server()
    suggestions = await server.suggest_binders(
        min_confidence=min_confidence,
    )
    return web.json_response(
        {"suggestions": suggestions, "count": len(suggestions)},
    )


async def handle_feed_link(request: web.Request) -> web.Response:
    """POST /api/feed/link — link a task to an activity."""
    try:
        body = await request.json()
    except Exception:
        return web.json_response(
            {"error": "Invalid JSON body"}, status=400,
        )

    task_id = body.get("task_id", "")
    activity_id = body.get("activity_id")
    if not task_id or activity_id is None:
        return web.json_response(
            {"error": "task_id and activity_id are required"}, status=400,
        )

    server = _get_feed_server()
    result = await server.link_task_to_activity(
        task_id=task_id,
        activity_id=int(activity_id),
        link_type=body.get("link_type", "source"),
    )
    return web.json_response(result)


async def handle_feed_promote(request: web.Request) -> web.Response:
    """Promote one feed item into the canonical markdown Tasker inbox."""
    try:
        body = await request.json()
        activity_id = int(body.get("activity_id"))
    except Exception:
        return web.json_response({"error": "activity_id is required"}, status=400)

    server = _get_feed_server()
    rows = await server.query_feed(limit=500)
    activity = next((row for row in rows if int(row["id"]) == activity_id), None)
    if not activity:
        return web.json_response({"error": "Activity not found"}, status=404)

    from app.services.feed_workflow import promote_activity_to_task

    promoted = promote_activity_to_task(
        activity,
        title=body.get("title"),
        board=str(body.get("board") or "inbox"),
        priority=str(body.get("priority") or "medium"),
        binder=str(body.get("binder") or "Sandbox"),
    )
    await server.link_task_to_activity(task_id=promoted["task_id"], activity_id=activity_id)
    return web.json_response({"ok": True, **promoted})


async def handle_feed_rules(request: web.Request) -> web.Response:
    """Preview enabled rules against unprocessed Feed items."""
    from app.services.feed_rules import evaluate_feed_rules, load_feed_rules

    rules, config = load_feed_rules()
    server = _get_feed_server()
    rows = await server.query_feed(limit=200)
    pending = [row for row in rows if not row.get("processed")]
    evaluated = evaluate_feed_rules(pending, rules)
    for proposal in evaluated:
        server.upsert_rule_proposal(proposal)
    proposals = server.list_rule_proposals(request.query.get("status", "pending"))
    return web.json_response(
        {
            "rules": [{"id": rule.id, "enabled": rule.enabled, "action": rule.action} for rule in rules],
            "proposals": proposals,
            "count": len(proposals),
            "config": config,
        }
    )


async def handle_feed_rule_review(request: web.Request) -> web.Response:
    """Accept/edit/reject exactly one durable proposal after explicit review."""
    try:
        proposal_id = int(request.match_info["proposal_id"])
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Valid proposal and JSON body required"}, status=400)
    decision = str(body.get("decision") or "")
    if decision not in {"accept", "reject"}:
        return web.json_response({"error": "decision must be accept or reject"}, status=400)
    server = _get_feed_server()
    proposal = next((row for row in server.list_rule_proposals() if row["id"] == proposal_id), None)
    if not proposal:
        return web.json_response({"error": "Proposal not found"}, status=404)
    if proposal["status"] != "pending":
        return web.json_response({"error": "Proposal has already been reviewed"}, status=409)
    payload = dict(proposal.get("action_payload") or {})
    if isinstance(body.get("payload"), dict):
        payload.update(body["payload"])
    if decision == "reject":
        reviewed = server.review_rule_proposal(proposal_id, "rejected", payload=payload)
        return web.json_response({"ok": True, "proposal": reviewed})
    accepted = server.review_rule_proposal(proposal_id, "accepted", payload=payload)
    activity = server.get_activity(int(proposal["activity_id"]))
    if not activity:
        failed = server.review_rule_proposal(proposal_id, "failed", error="Activity not found")
        return web.json_response({"ok": False, "proposal": failed}, status=404)
    try:
        from app.services.feed_workflow import execute_rule_action
        result = await execute_rule_action(server, accepted, activity)
        executed = server.review_rule_proposal(proposal_id, "executed", result=result)
        return web.json_response({"ok": True, "proposal": executed, "result": result})
    except Exception as exc:
        log.exception("Rule proposal execution failed")
        failed = server.review_rule_proposal(proposal_id, "failed", error=str(exc))
        return web.json_response({"ok": False, "proposal": failed, "error": str(exc)}, status=422)


async def handle_workflow_context_get(request: web.Request) -> web.Response:
    return web.json_response({"context": _get_feed_server().get_context()})


async def handle_workflow_context_patch(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        context = _get_feed_server().update_context(body)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"ok": True, "context": context})


async def handle_feed_runtime(request: web.Request) -> web.Response:
    """User-facing status for the Feed/Snackmachine workflow conduit."""
    from app.services.apple_feed_sync import AppleFeedSync
    from app.services.feed_rules import load_feed_rules
    from app.services.maintenance_scheduler import get_maintenance_scheduler

    rules, config = load_feed_rules()
    scheduler = get_maintenance_scheduler()
    server = _get_feed_server()
    return web.json_response(
        {
            "status": "ready",
            "runtime": "snackmachine",
            "feed_pod": str(server.pod_path),
            "sources": AppleFeedSync(server).source_status(),
            "rules": {
                "enabled": sum(1 for rule in rules if rule.enabled),
                "total": len(rules),
                "auto_execute": config["auto_execute"],
                "path": config["path"],
            },
            "scheduler": scheduler.status() if scheduler else {"status": "stopped"},
        }
    )


def register_feed_routes(app: web.Application) -> None:
    """Register Feed API routes."""
    app.router.add_post("/api/feed/ingest", handle_feed_ingest)
    app.router.add_get("/api/feed/query", handle_feed_query)
    app.router.add_get("/api/feed/suggest", handle_feed_suggest)
    app.router.add_post("/api/feed/link", handle_feed_link)
    app.router.add_post("/api/feed/promote", handle_feed_promote)
    app.router.add_get("/api/feed/rules", handle_feed_rules)
    app.router.add_post("/api/feed/rules/{proposal_id}/review", handle_feed_rule_review)
    app.router.add_get("/api/workflow/context", handle_workflow_context_get)
    app.router.add_patch("/api/workflow/context", handle_workflow_context_patch)
    app.router.add_get("/api/feed/runtime", handle_feed_runtime)
    app.router.add_get("/api/feed/sources", handle_feed_sources)
    app.router.add_post("/api/feed/sources/{source}/sync", handle_feed_source_sync)
    app.router.add_patch("/api/feed/sources/{source}/runtime", handle_feed_source_runtime)
    log.info("Feed API routes registered: ingest, query, suggest, link")


async def handle_feed_sources(request: web.Request) -> web.Response:
    """Describe source availability without prompting for macOS permissions."""
    from app.services.apple_feed_sync import AppleFeedSync

    return web.json_response({"sources": AppleFeedSync().source_status()})


async def handle_feed_source_sync(request: web.Request) -> web.Response:
    """Run one explicit, user-initiated source import into Feeds."""
    from app.services.apple_feed_sync import AppleFeedSync

    source = request.match_info["source"]
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        result = await AppleFeedSync(_get_feed_server()).sync(
            source,
            limit=max(1, min(int(body.get("limit", 50)), 200)),
        )
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(result, status=200 if result.get("ok") else 503)


async def handle_feed_source_runtime(request: web.Request) -> web.Response:
    """Configure interval/pause state. Resume is an explicit authorization gesture."""
    from app.services.apple_feed_sync import AppleFeedSync

    try:
        body = await request.json()
        paused = body.get("paused") if "paused" in body else None
        result = AppleFeedSync(_get_feed_server()).configure(
            request.match_info["source"],
            interval_seconds=body.get("interval_seconds"),
            paused=paused,
            automation_authorized=(not bool(paused)) if paused is not None else None,
        )
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"ok": True, "runtime": result})
