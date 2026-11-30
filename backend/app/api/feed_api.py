"""Feed API — REST endpoints for the Feed System (Pod/Nugget/Seed/Slate/Spool).

GET  /api/feed/query     — query activities by source, timeframe, importance
POST /api/feed/ingest    — ingest a user activity event
GET  /api/feed/suggest   — generate binder suggestions from feed activity
POST /api/feed/link      — link a .tasker task to a feed activity
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from uuid import uuid4

from aiohttp import web

log = logging.getLogger("ucore.api.feed")


def _record_feed_event(module: str, message: str, tags: list[str]) -> str | None:
    from app.services.spool_writer import write_spool

    receipt = f"feed-receipt-{uuid4().hex}"
    try:
        write_spool(level="INFO", module=module, message=message, tags=[*tags, receipt])
    except (OSError, UnicodeError):
        log.warning("Could not record feed event in Spool", exc_info=True)
        return None
    return receipt

# Lazy singleton
_feed_server = None
_profile_feed_servers = {}


def _get_feed_server(profile=None):
    global _feed_server
    from app.services.identity import get_full_identity
    profile = profile or get_full_identity().get('active_profile_id') or 'signed-out'
    if profile != 'default':
        from app.services.feed_store import FeedServer, profile_feed_path
        if profile not in _profile_feed_servers:
            _profile_feed_servers[profile] = FeedServer(str(profile_feed_path(profile)))
        return _profile_feed_servers[profile]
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

    try:
        importance = float(body.get("importance", 0.5))
    except (TypeError, ValueError):
        return web.json_response({"error": "importance must be a number"}, status=400)
    if not 0 <= importance <= 1:
        return web.json_response({"error": "importance must be between 0 and 1"}, status=400)

    server = _get_feed_server()
    result = await server.ingest_activity(
        source=source,
        type=activity_type,
        title=body.get("title", ""),
        content=body.get("content", ""),
        url=body.get("url", ""),
        contact_name=body.get("contact_name", ""),
        importance=importance,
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
    try:
        limit = max(1, min(int(request.query.get("limit", "50")), 500))
        importance_min = float(request.query.get("importance_min", "0"))
    except (TypeError, ValueError):
        return web.json_response(
            {"error": "limit and importance_min must be numeric"}, status=400
        )
    processed_value = request.query.get("processed")
    if processed_value is None:
        processed = None
    elif processed_value.lower() in {"true", "1"}:
        processed = True
    elif processed_value.lower() in {"false", "0"}:
        processed = False
    else:
        return web.json_response({"error": "processed must be true or false"}, status=400)

    server = _get_feed_server()
    activities = await server.query_feed(
        source=source,
        since=since,
        limit=limit,
        importance_min=importance_min,
        processed=processed,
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


async def handle_feed_send_to_binder(request: web.Request) -> web.Response:
    """Capture a stored activity as a document in an existing User Vault Binder."""
    from app.api.connections_api import profile
    from app.api.user_workflow import _import_markdown

    owner = profile(request)
    try:
        body = await request.json()
        activity_id = body["activity_id"]
        binder = body["binder"]
        if type(activity_id) is not int or activity_id < 1:
            raise ValueError("Invalid activity ID")
        if not isinstance(binder, str) or not binder.strip():
            raise ValueError("Choose an existing Binder")
    except (KeyError, TypeError, ValueError):
        return web.json_response({"error": "An activity ID and Binder are required"}, status=400)

    activity = _get_feed_server(owner).get_activity(activity_id)
    if activity is None:
        return web.json_response({"error": "Activity not found"}, status=404)

    source = activity["source"]
    origin_id = activity.get("external_id") or str(activity_id)
    uid = hashlib.sha256(json.dumps([owner, source, origin_id]).encode("utf-8")).hexdigest()
    snapshot = {
        key: activity.get(key) for key in ("title", "content", "url", "timestamp", "type")
    }
    payload = json.dumps(snapshot, sort_keys=True, ensure_ascii=False)
    revision = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    title = snapshot["title"] or "Feed activity"
    return await asyncio.to_thread(
        _import_markdown,
        {
            "binder": binder,
            "require_existing_binder": True,
            "content": snapshot["content"] or title,
            "source_format": "text",
            "title": title,
            "filename": f"activity-{uid[:24]}-{revision[:24]}.md",
        },
        feed_entry=({
            "uid": f"feed:{uid}",
            "feed_entry_id": origin_id,
            "source_url": snapshot["url"],
            "published": snapshot["timestamp"],
            "source_revision": revision,
        }, source, payload),
    )


async def handle_feed_promote(request: web.Request) -> web.Response:
    """Promote one feed item into the canonical markdown Tasker inbox."""
    try:
        body = await request.json()
        activity_id = int(body.get("activity_id"))
    except Exception:
        return web.json_response({"error": "activity_id is required"}, status=400)

    server = _get_feed_server()
    activity = server.get_activity(activity_id)
    if not activity:
        return web.json_response({"error": "Activity not found"}, status=404)

    from app.services.feed_workflow import promote_activity_to_task

    binder = str(body.get("binder") or "")
    mission = body.get("mission")
    if mission:
        from app.services.identity import get_full_identity
        from app.services.workflow_manager import WorkflowManager

        profile = get_full_identity().get("active_profile_id") or "default"
        selected = next(
            (item for item in WorkflowManager().list_missions(profile) if item["id"] == mission),
            None,
        )
        if not selected or selected["binder"] != binder:
            return web.json_response({"error": "Mission does not belong to this Binder"}, status=400)

    promoted = promote_activity_to_task(
        activity,
        title=body.get("title"),
        board=str(body.get("board") or "inbox"),
        priority=str(body.get("priority") or "medium"),
        binder=binder,
        mission=mission,
        due_date=body.get("due_date") or body.get("due"),
        sync_apple_reminders=bool(body.get("sync_apple_reminders", False)),
        archive_source_mail=bool(body.get("archive_source_mail", False)),
    )
    await server.link_task_to_activity(task_id=promoted["task_id"], activity_id=activity_id)
    action = "Opened existing task" if promoted.get("existing") else "Promoted feed item"
    receipt = _record_feed_event(
        "uflow", f"{action} for activity {activity_id}", [f"activity-{activity_id}"]
    )
    return web.json_response({"ok": True, **promoted, "spool_receipt": receipt})


async def handle_feed_rules(request: web.Request) -> web.Response:
    """Preview enabled rules against unprocessed Feed items."""
    from app.services.feed_rules import evaluate_feed_rules, load_feed_rules

    rules, config = load_feed_rules()
    rows = await _get_feed_server().query_feed(limit=200)
    pending = [row for row in rows if not row.get("processed")]
    proposals = evaluate_feed_rules(pending, rules)
    return web.json_response(
        {
            "rules": [{"id": rule.id, "enabled": rule.enabled, "action": rule.action} for rule in rules],
            "proposals": proposals,
            "count": len(proposals),
            "config": config,
        }
    )


async def handle_feed_rules_apply(request: web.Request) -> web.Response:
    """Explicitly apply task proposals; never called by status/query operations."""
    from app.services.feed_rules import evaluate_feed_rules, load_feed_rules
    from app.services.feed_workflow import promote_activity_to_task

    server = _get_feed_server()
    rules, config = load_feed_rules()
    rows = await server.query_feed(limit=200)
    by_id = {int(row["id"]): row for row in rows if not row.get("processed")}
    proposals = evaluate_feed_rules(list(by_id.values()), rules)
    created = []
    handled: set[int] = set()
    for proposal in proposals:
        if proposal["activity_id"] in handled:
            continue

        if proposal["action"] in {"auto-archive", "resolve"}:
            server.resolve_activity(
                proposal["activity_id"], note=f"Auto-resolved by rule {proposal['rule_id']}"
            )
            if proposal.get("archive_mail") and by_id[proposal["activity_id"]].get("source") == "mail":
                ext_id = by_id[proposal["activity_id"]].get("external_id")
                if ext_id:
                    try:
                        from app.services.apple_feed_sync import AppleFeedSync

                        AppleFeedSync().archive_email(ext_id)
                    except Exception:
                        pass
            created.append({**proposal, "resolved": True})
            handled.add(proposal["activity_id"])
            continue

        if proposal["action"] not in {"propose-task", "create-task", "sync-apple-reminders"}:
            continue

        activity = by_id[proposal["activity_id"]]
        sync_rem = proposal["action"] == "sync-apple-reminders" or bool(proposal.get("sync_reminders", False))
        promoted = promote_activity_to_task(
            activity,
            title=proposal["title"],
            board=proposal["board"],
            priority=proposal["priority"],
            binder=proposal["binder"],
            rule_id=proposal["rule_id"],
            sync_apple_reminders=sync_rem,
            archive_source_mail=bool(proposal.get("archive_mail", False)),
        )
        await server.link_task_to_activity(
            task_id=promoted["task_id"], activity_id=proposal["activity_id"], link_type="rule"
        )
        created.append({**proposal, **promoted})
        handled.add(proposal["activity_id"])
    return web.json_response({"ok": True, "created": created, "count": len(created), "config": config})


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


async def handle_feed_resolve(request: web.Request) -> web.Response:
    """POST /api/feed/resolve/{id} — Resolve/archive a feed activity."""
    activity_id_str = request.match_info.get("id", "").strip()
    try:
        activity_id = int(activity_id_str)
    except ValueError:
        return web.json_response({"error": "id must be an integer"}, status=400)

    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        body = {}

    note = str(body.get("note") or "")
    archived = bool(body.get("archived", True))
    archive_mail = bool(body.get("archive_mail", False))

    server = _get_feed_server()
    res = server.resolve_activity(activity_id=activity_id, note=note, archived=archived)
    if not res.get("ok"):
        return web.json_response(res, status=404)

    if archive_mail:
        rows = await server.query_feed(limit=100)
        item = next((r for r in rows if int(r["id"]) == activity_id), None)
        if item and item.get("source") == "mail" and item.get("external_id"):
            try:
                from app.services.apple_feed_sync import AppleFeedSync

                AppleFeedSync().archive_email(item["external_id"])
            except Exception:
                pass

    return web.json_response(res)


async def handle_feed_bulk_resolve(request: web.Request) -> web.Response:
    """POST /api/feed/bulk-resolve — Bulk resolve multiple activities."""
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)

    activity_ids = body.get("activity_ids") or []
    note = str(body.get("note") or "")
    if not isinstance(activity_ids, list):
        return web.json_response({"error": "activity_ids must be a list"}, status=400)

    server = _get_feed_server()
    res = server.bulk_resolve(activity_ids=[int(aid) for aid in activity_ids], note=note)
    return web.json_response(res)


async def handle_feed_export_reminders(request: web.Request) -> web.Response:
    """POST /api/feed/export/reminders — Export an item or activity to Apple Reminders."""
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)

    title = body.get("title", "").strip()
    if not title:
        return web.json_response({"error": "title is required"}, status=400)

    notes = body.get("notes", "")
    list_name = body.get("list_name") or body.get("binder") or "uDos"
    due_date = body.get("due_date") or body.get("due")

    from app.services.apple_feed_sync import AppleFeedSync

    sync_svc = AppleFeedSync(_get_feed_server())
    res = sync_svc.export_reminder(title=title, notes=notes, list_name=list_name, due_date=due_date)
    return web.json_response(res, status=200 if res.get("ok") else 500)


async def handle_feed_export_notes(request: web.Request) -> web.Response:
    """POST /api/feed/export/notes — Export an item to Apple Notes."""
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)

    title = body.get("title", "").strip()
    if not title:
        return web.json_response({"error": "title is required"}, status=400)

    body_text = body.get("body", "")
    folder = body.get("folder") or "uDos"

    from app.services.apple_feed_sync import AppleFeedSync

    sync_svc = AppleFeedSync(_get_feed_server())
    res = sync_svc.export_note(title=title, body_markdown=body_text, folder=folder)
    return web.json_response(res, status=200 if res.get("ok") else 500)


async def handle_feed_rss(request: web.Request) -> web.Response:
    """POST /api/feed/rss — Accept an RSS item JSON payload and ingest via feed_store.ingest_activity_sync."""
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)

    if not isinstance(body, dict):
        return web.json_response({"error": "RSS item must be a JSON object"}, status=400)

    # Validate required RSS item fields or map from payload
    # Expected RSS item format can have guid, title, summary/content, url, topic, provenance, etc.
    guid = body.get("guid") or body.get("external_id")
    title = body.get("title", "")
    content = body.get("summary") or body.get("content", "")
    url = body.get("url", "")
    topic = body.get("topic", "rss")

    if body.get("review_only") is True and (
        not isinstance(guid, str) or not guid.strip()
        or not all(isinstance(field, str) for field in (title, content, url, topic))
    ):
        return web.json_response({"error": "RSS item must have a GUID and text fields"}, status=400)
    if not title and not content:
        return web.json_response({"error": "title or summary/content is required"}, status=400)

    # Respect generic fixture / fixture integration if guid matches or source is provided
    metadata = body.get("metadata", {})
    if not isinstance(metadata, dict):
        return web.json_response({"error": "RSS metadata must be a JSON object"}, status=400)
    if "provenance" in body:
        metadata["provenance"] = body["provenance"]
    if "waypoint_ref" in body:
        metadata["waypoint_ref"] = body["waypoint_ref"]
    if topic:
        metadata["topic"] = topic

    try:
        importance = float(body.get("importance", 0.6))
    except (TypeError, ValueError):
        importance = 0.6

    server = _get_feed_server()

    # Check if this RSS item triggers feed workflow and creates proposal / spool entry
    result = server.ingest_activity_sync(
        source="rss",
        type="rss_item",
        title=title,
        content=content,
        url=url,
        importance=importance,
        metadata=metadata,
        external_id=guid,
    )

    activity_id = result["id"]

    if body.get("review_only") is True:
        activity = server.get_activity(activity_id)
        processed = bool(activity and activity.get("processed"))
        action = "Already reviewed RSS item updated" if processed else "RSS item available for review"
        receipt = _record_feed_event(
            "feed", f"{action} (activity {activity_id})", ["rss", f"activity-{activity_id}"]
        )
        return web.json_response({
            "ok": True,
            "activity_id": activity_id,
            "processed": processed,
            "spool_receipt": receipt,
        })

    # Run feed workflow rules and promote / spool if rules match or auto-execute / requested
    from app.services.feed_rules import evaluate_feed_rules, load_feed_rules
    from app.services.feed_workflow import promote_activity_to_task
    from app.services.spool_writer import write_spool

    rules, config = load_feed_rules()
    activity = server.get_activity(activity_id)
    proposals = evaluate_feed_rules([activity] if activity else [], rules)

    promoted_task = None
    applied_rules = []

    for proposal in proposals:
        # Write spool entry for rule / proposal event
        write_spool(
            level="INFO",
            module="feed",
            message=f"RSS item ingested and proposal created for activity {activity_id} via rule {proposal['rule_id']}",
            tags=["rss", "uflow", proposal["rule_id"], f"activity-{activity_id}"]
        )

        # If auto_execute or requested or standard uFlow pipeline promotion
        if config.get("auto_execute") or proposal.get("action") in {"propose-task", "create-task"}:
            promoted = promote_activity_to_task(
                activity,
                title=proposal["title"],
                board=proposal["board"],
                priority=proposal["priority"],
                binder=proposal["binder"],
                rule_id=proposal["rule_id"],
                sync_apple_reminders=proposal.get("sync_reminders", False),
                archive_source_mail=proposal.get("archive_mail", False),
            )
            await server.link_task_to_activity(task_id=promoted["task_id"], activity_id=activity_id, link_type="rule")
            promoted_task = promoted
            applied_rules.append(proposal["rule_id"])

            write_spool(
                level="INFO",
                module="uflow",
                message=f"Promoted RSS activity {activity_id} to uFlow task {promoted['task_id']}",
                tags=["uflow", "task", promoted["task_id"]]
            )

    if not proposals:
        write_spool(
            level="INFO",
            module="feed",
            message=f"RSS item ingested (activity {activity_id}), no matching feed rules",
            tags=["rss", f"activity-{activity_id}"]
        )

    return web.json_response({
        "ok": True,
        "activity_id": activity_id,
        "proposals": proposals,
        "promoted_task": promoted_task,
        "applied_rules": applied_rules,
    })


def register_feed_routes(app: web.Application) -> None:
    """Register Feed API routes."""
    app.router.add_post("/api/feed/rss", handle_feed_rss)
    app.router.add_post("/api/feed/ingest", handle_feed_ingest)
    app.router.add_get("/api/feed/query", handle_feed_query)
    app.router.add_get("/api/feed/suggest", handle_feed_suggest)
    app.router.add_post("/api/feed/link", handle_feed_link)
    app.router.add_post("/api/feed/promote", handle_feed_promote)
    app.router.add_post("/api/feed/send-to-binder", handle_feed_send_to_binder)
    app.router.add_get("/api/feed/rules", handle_feed_rules)
    app.router.add_post("/api/feed/rules/apply", handle_feed_rules_apply)
    app.router.add_get("/api/feed/runtime", handle_feed_runtime)
    app.router.add_get("/api/feed/sources", handle_feed_sources)
    app.router.add_post("/api/feed/sources/{source}/sync", handle_feed_source_sync)
    app.router.add_post("/api/feed/resolve/{id}", handle_feed_resolve)
    app.router.add_post("/api/feed/bulk-resolve", handle_feed_bulk_resolve)
    app.router.add_post("/api/feed/export/reminders", handle_feed_export_reminders)
    app.router.add_post("/api/feed/export/notes", handle_feed_export_notes)
    log.info("Feed API routes registered: ingest, query, suggest, link, promote, rules, resolve, export")


async def handle_feed_sources(request: web.Request) -> web.Response:
    """Describe source availability without prompting for macOS permissions."""
    from app.services.apple_feed_sync import AppleFeedSync

    sources = [
        source for source in AppleFeedSync(_get_feed_server()).source_status()
        if source["id"] not in {"reminders", "contacts-notes-rules", "notes"}
    ]
    from app.services.connections.store import CollectionStore
    from app.services.identity import get_full_identity

    owner = get_full_identity().get("active_profile_id")
    connections = CollectionStore().connections(owner) if owner else []
    for source in sources:
        if source["id"] in {"calendar", "mail"}:
            source["label"] = {"calendar": "Calendars", "mail": "Email"}[source["id"]]
            source["available"] = any(
                source["id"] in row["config"]["collections"]
                for row in connections
            )
            source["state"] = "available" if source["available"] else "setup"
    sources.append({
        "id": "bookmarks", "label": "Bookmarks & favourites", "state": "available",
        "available": bool(owner), "bidirectional": False,
    })
    sources.append({
        "id": "ollama-library", "label": "Ollama Library", "app": "Ollama",
        "state": "available", "available": True, "requires_user_permission": False,
        "bidirectional": False, "note": "Imports links to official model listings.",
    })
    return web.json_response({"sources": sources})


async def handle_feed_source_sync(request: web.Request) -> web.Response:
    """Run one explicit, user-initiated source import into Feeds."""
    from app.services.apple_feed_sync import AppleFeedSync

    source = request.match_info["source"]
    if source == "ollama-library":
        import httpx

        from app.api.connections_api import profile
        from app.services.ollama_library_feed import sync_library

        owner = profile(request)
        try:
            return web.json_response(await sync_library(_get_feed_server(owner)))
        except (httpx.HTTPError, ValueError):
            return web.json_response({"error": "The Ollama library could not be imported."}, status=503)
    if source == "bookmarks":
        import asyncio

        from app.api.connections_api import profile
        from app.services.connections.engine import SyncEngine

        owner = profile(request)
        await asyncio.to_thread(SyncEngine().project_feed, owner)
        return web.json_response({"ok": True})
    # Apple/Google connections share one intake and reconciliation path.
    kind = {'mail':'mail', 'calendar':'calendar', 'notes':'notes', 'reminders':'tasks', 'contacts-notes-rules':'contacts'}.get(source)
    if kind:
        from app.api.connections_api import profile
        from app.services.connections.engine import SyncEngine
        engine = SyncEngine()
        owner = profile(request)
        matches = [c for c in engine.store.connections(owner) if (source in {'mail', 'calendar'} or c['provider'] == 'apple') and kind in c['config']['collections']]
        if not matches:
            return web.json_response({'ok':False, 'error':'Choose sources and lists in System → Connections first.'}, status=409)
        results = [await engine.sync(owner, c['id'], manual=True) for c in matches]
        return web.json_response({'ok':all(r['state'] == 'connected' for r in results), 'results':results})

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
