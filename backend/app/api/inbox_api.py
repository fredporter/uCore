"""Inbox API (ac963 S1).

POST /api/inbox/items (multipart, batch-aware per-file results),
GET /api/inbox/items, GET /api/inbox/items/{id} (+preview),
POST .../{id}/attach {binder_id} delegating to the existing Binder intake
(``intake_binder_source`` + ``attach_source_to_binder``). The profile is
server-derived; cross-profile reads are 404.
"""
from __future__ import annotations

import logging
from typing import Any

from aiohttp import web

from app.services.inbox_store import InboxStore, public_item

log = logging.getLogger("ucore.inbox_api")

_store: InboxStore | None = None


def get_store() -> InboxStore:
    global _store
    if _store is None:
        _store = InboxStore()
    return _store


def _active_owner() -> str:
    from app.services.execution_authority import active_identity, active_profile

    identity = active_identity()
    if not identity.get("authenticated", False):
        raise web.HTTPForbidden(text="Authenticate a local profile to use the Inbox")
    owner, _role = active_profile(identity)
    return owner


def _public_result(result: dict[str, Any]) -> dict[str, Any]:
    if result.get("status") == "staged":
        return {"file_name": result["file_name"], "status": "staged", "item": public_item(result["item"])}
    return {k: result.get(k) for k in ("file_name", "status", "reason", "error")}


async def handle_create_items(request: web.Request) -> web.Response:
    """POST /api/inbox/items - stage one or more files (multipart ``files``)."""
    owner = _active_owner()
    files: list[tuple[str, bytes]] = []
    if request.content_type.startswith("multipart/"):
        reader = await request.multipart()
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name in ("files", "file"):
                files.append((part.filename or "document.bin", await part.read()))
    else:
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "Multipart file upload required"}, status=400)
        if not isinstance(body, dict) or not isinstance(body.get("file_name"), str) or not isinstance(body.get("content"), str):
            return web.json_response({"error": "JSON fallback needs file_name and content"}, status=400)
        files.append((body["file_name"], body["content"].encode("utf-8")))
    if not files:
        return web.json_response({"error": "No files provided"}, status=400)
    results = get_store().add_files(owner, files, source="snackbar")
    return web.json_response({"results": [_public_result(r) for r in results], "count": len(results)})


async def handle_list_items(request: web.Request) -> web.Response:
    """GET /api/inbox/items - this profile's staged items."""
    items = [public_item(r) for r in get_store().list_items(_active_owner())]
    return web.json_response({"items": items, "count": len(items)})


async def handle_get_item(request: web.Request) -> web.Response:
    """GET /api/inbox/items/{id} - one item plus its preview text when ready."""
    owner = _active_owner()
    store = get_store()
    record = store.get_item(owner, request.match_info.get("item_id", ""))
    if record is None:
        return web.json_response({"error": "Inbox item not found"}, status=404)
    payload = public_item(record)
    payload["preview"] = store.read_preview(record)
    return web.json_response(payload)


async def handle_attach_item(request: web.Request) -> web.Response:
    """POST /api/inbox/items/{id}/attach {binder_id} - explicit, post-preview."""
    owner = _active_owner()
    store = get_store()
    item_id = request.match_info.get("item_id", "")
    record = store.get_item(owner, item_id)
    if record is None:
        return web.json_response({"error": "Inbox item not found"}, status=404)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "JSON body with binder_id required"}, status=400)
    binder_id = str((body or {}).get("binder_id") or "").strip()
    if not binder_id:
        return web.json_response({"error": "binder_id is required"}, status=400)
    if not store.verify_checksum(record):
        return web.json_response({"error": "Inbox original failed checksum verification", "reason": "checksum_mismatch"}, status=409)
    from app.flow import binder_engine
    from app.services import intake_service

    try:
        binder_dir = binder_engine._existing_binder_dir(binder_id)
        receipt = intake_service.intake_binder_source(
            binder_dir=binder_dir,
            file_name=record["file_name"],
            content_bytes=store.read_original(record),
            source_uri=f"inbox:{item_id}",
            doc_id=f"src-{record['sha256'][:12]}",
        )
        source_entry = binder_engine.attach_source_to_binder(
            binder_id=binder_id,
            doc_id=receipt["doc_id"],
            file_name=receipt["file_name"],
            source_sha256=receipt["source_sha256"],
            markdown_path=receipt["markdown_path"],
            original_path=receipt.get("original_path"),
        )
    except FileNotFoundError:
        return web.json_response({"error": f"Binder '{binder_id}' not found"}, status=404)
    except Exception as exc:  # noqa: BLE001 - record the failure on the item
        log.exception("Inbox attach failed for %s", item_id)
        store.update_item(owner, item_id, error=f"attach failed: {exc}")
        return web.json_response({"error": str(exc)}, status=500)
    updated = store.update_item(
        owner,
        item_id,
        binder_id=binder_id,
        binder_doc_id=receipt["doc_id"],
        attach_receipt={"receipt": receipt, "source": source_entry},
        error=None,
    )
    return web.json_response({"item": public_item(updated), "receipt": receipt, "source": source_entry})


def register_inbox_routes(app: web.Application) -> None:
    app.router.add_post("/api/inbox/items", handle_create_items)
    app.router.add_get("/api/inbox/items", handle_list_items)
    app.router.add_get("/api/inbox/items/{item_id}", handle_get_item)
    app.router.add_post("/api/inbox/items/{item_id}/attach", handle_attach_item)
    app.router.add_get("/api/inbox/triggers", handle_list_triggers)
    app.router.add_post("/api/inbox/triggers/{trigger_id}/enabled", handle_set_trigger_enabled)


async def handle_list_triggers(request: web.Request) -> web.Response:
    """GET /api/inbox/triggers - this profile's reviewed bindings."""
    from app.services.inbox_triggers import load_triggers

    owner = _active_owner()
    triggers = [t for t in load_triggers() if t.owner == owner]
    return web.json_response({"triggers": [
        {"trigger_id": t.trigger_id, "owner": t.owner, "workflow_id": t.workflow_id,
         "recipe_version_hash": t.recipe_version_hash, "enabled": t.enabled}
        for t in triggers
    ]})


async def handle_set_trigger_enabled(request: web.Request) -> web.Response:
    """POST /api/inbox/triggers/{trigger_id}/enabled {enabled} - pause/resume."""
    from app.services.inbox_triggers import load_triggers, save_triggers, set_enabled

    owner = _active_owner()
    trigger_id = request.match_info.get("trigger_id", "")
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "JSON body with enabled required"}, status=400)
    enabled = (body or {}).get("enabled")
    if not isinstance(enabled, bool):
        return web.json_response({"error": "enabled must be a boolean"}, status=400)
    triggers = load_triggers()
    mine = [t for t in triggers if t.trigger_id == trigger_id and t.owner == owner]
    if not mine:
        return web.json_response({"error": "Trigger not found"}, status=404)
    save_triggers(set_enabled(triggers, trigger_id, enabled))
    return web.json_response({"trigger_id": trigger_id, "enabled": enabled})
