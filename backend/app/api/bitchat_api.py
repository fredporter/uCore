"""BitChat & Decentralized Mesh Transport API (K15, card ``2bff7``).

Every handler is gated on the authenticated local profile + the K09
``bitchat_local`` capability (connections_api ``profile()`` semantics — no
new token scheme). Sender identity is server-derived from the active
profile; client-supplied names are kept only as untrusted metadata.
Messages are same-server history + WebSocket fan-out — there is no automatic
beaconing, relay or cloud submission anywhere in this module.

Endpoints:
- GET  /api/network/mesh/peers          — List discovered LAN peers & services
- POST /api/network/mesh/announce       — Explicit local subnet UDP beacon announcement
- GET  /api/network/bitchat/messages    — Fetch recent chat history by channel
- POST /api/network/bitchat/send        — Send chat message, alert Feed Activity Pod, broadcast
- POST /api/network/bitchat/save-to-binder — Save selected messages as markdown evidence into binder
- POST /api/network/bitchat/convert-to-task — Promote message to sovereign task (optional explicit Mission)
- GET  /api/network/bitchat/ws          — Real-time WebSocket conduit
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, Set

import aiohttp
from aiohttp import web

from app.services.bitchat_store import get_bitchat_store
from app.services.mesh_transport import get_mesh_discovery, get_mesh_registry

log = logging.getLogger("ucore.bitchat_api")

# Set of active WebSocket connections for real-time chat broadcasts
_active_websockets: Set[web.WebSocketResponse] = set()


def _gate(request: web.Request) -> tuple[str, str, str]:
    """Authenticated profile + ``bitchat_local`` gate (K15 S2).

    Returns ``(profile_id, sender_name, sender_peer_id)`` with the sender
    identity server-derived from the active profile. Unauthenticated →
    401 (via ``profile()``); an authenticated caller whose role lacks the
    capability (e.g. guest) → 403.
    """
    from app.api.connections_api import profile
    from app.services.human_roles import has_capability, normalize_raw_role
    from app.services.identity import get_full_identity

    profile_id = profile(request)  # raises HTTP 401/403
    identity = get_full_identity()
    active = identity.get("active_profile") or {}
    # Stored profiles are canonicalised at load (wizard/sorcerer/knight);
    # a raw "guest" string is the K09 denied residue. ``capabilities_for``
    # gives the guest row bitchat_local=True for *reading*, but K15 gates
    # messaging on an authenticated non-guest profile (curation_api D4
    # precedent), so guest is refused explicitly; everyone else goes
    # through the K09 matrix.
    if normalize_raw_role(active.get("role")) == "guest":
        raise web.HTTPForbidden(text="Your profile cannot use local BitChat")
    if not has_capability(active.get("role"), "bitchat_local", authenticated=True):
        raise web.HTTPForbidden(text="Your profile cannot use local BitChat")
    sender_name = str(active.get("name") or "").strip() or profile_id
    sender_peer_id = get_mesh_registry().local_peer_id
    return profile_id, sender_name, sender_peer_id


async def broadcast_ws(event: Dict[str, Any]) -> None:
    """Broadcast an event dictionary to all active WebSocket clients."""
    if not _active_websockets:
        return
    payload_str = json.dumps(event)
    stale = []
    for ws in list(_active_websockets):
        try:
            if not ws.closed:
                await ws.send_str(payload_str)
            else:
                stale.append(ws)
        except Exception as exc:
            log.debug("WebSocket broadcast error: %s", exc)
            stale.append(ws)

    for ws in stale:
        _active_websockets.discard(ws)


async def handle_get_peers(request: web.Request) -> web.Response:
    """GET /api/network/mesh/peers — Get discovered mesh peers."""
    profile_id, sender_name, _peer = _gate(request)
    service_type = request.query.get("service_type")
    include_stale = request.query.get("include_stale", "false").lower() in ("true", "1")
    registry = get_mesh_registry()
    peers = registry.get_peers(service_type=service_type, include_stale=include_stale)
    return web.json_response({
        "status": "ok",
        "local_peer_id": registry.local_peer_id,
        "local_node_name": registry.local_node_name,
        "profile_id": profile_id,
        "sender_name": sender_name,
        "peers": peers,
    })


async def handle_mesh_announce(request: web.Request) -> web.Response:
    """POST /api/network/mesh/announce — Explicit broadcast beacon (only send path)."""
    _gate(request)
    discovery = get_mesh_discovery()
    success = discovery.send_broadcast_beacon()
    return web.json_response({
        "status": "ok",
        "announced": success,
        "peer_id": discovery.registry.local_peer_id,
        "node_name": discovery.registry.local_node_name,
    })


async def handle_get_messages(request: web.Request) -> web.Response:
    """GET /api/network/bitchat/messages — Retrieve messages for a channel."""
    profile_id, _name, _peer = _gate(request)
    channel = request.query.get("channel", "#general")
    limit_str = request.query.get("limit", "50")
    since = request.query.get("since")
    try:
        limit = int(limit_str)
    except ValueError:
        limit = 50

    store = get_bitchat_store()
    messages = store.get_messages(channel=channel, limit=limit, since=since, profile_id=profile_id)
    return web.json_response({
        "status": "ok",
        "channel": channel,
        "messages": messages,
    })


async def handle_send_message(request: web.Request) -> web.Response:
    """POST /api/network/bitchat/send — Record message and broadcast to peers."""
    profile_id, sender_name, sender_peer_id = _gate(request)
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)

    # Server-derived identity wins; a client-claimed name is untrusted only.
    raw_claimed = data.get("sender_name")
    claimed_sender_name = raw_claimed.strip() if isinstance(raw_claimed, str) and raw_claimed.strip() else sender_name
    content = str(data.get("content") or "").strip()
    if not content:
        return web.json_response({"error": "Content cannot be empty"}, status=400)

    channel = str(data.get("channel") or "#general").strip() or "#general"
    recipient_id = data.get("recipient_id")
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}

    store = get_bitchat_store()
    record = store.send_message(
        sender_name=sender_name,
        content=content,
        channel=channel,
        sender_peer_id=sender_peer_id,
        recipient_id=recipient_id,
        metadata=metadata,
        profile_id=profile_id,
        claimed_sender_name=claimed_sender_name,
    )

    # Real-time WebSocket broadcast
    await broadcast_ws({
        "type": "chat_message",
        "channel": channel,
        "message": record,
    })

    return web.json_response({
        "status": "ok",
        "message": record,
    })


async def handle_save_to_binder(request: web.Request) -> web.Response:
    """POST /api/network/bitchat/save-to-binder — Save messages as markdown evidence."""
    profile_id, _name, _peer = _gate(request)
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)

    msg_ids = data.get("msg_ids")
    if not msg_ids or not isinstance(msg_ids, list):
        return web.json_response({"error": "msg_ids list is required"}, status=400)

    binder_name = str(data.get("binder") or "").strip()
    title = str(data.get("title") or "").strip() or "Discussion Evidence"

    store = get_bitchat_store()
    result = store.save_to_binder(
        msg_ids=msg_ids,
        binder_name=binder_name,
        title=title,
        profile_id=profile_id,
    )

    if not result.get("ok"):
        return web.json_response(result, status=400)

    return web.json_response(result)


async def handle_convert_to_task(request: web.Request) -> web.Response:
    """POST /api/network/bitchat/convert-to-task — Promote message to sovereign task."""
    profile_id, _name, _peer = _gate(request)
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)
    if not isinstance(data, dict):
        return web.json_response({"error": "Invalid JSON body"}, status=400)

    msg_id = str(data.get("msg_id") or "").strip()
    if not msg_id:
        return web.json_response({"error": "msg_id is required"}, status=400)

    board = str(data.get("board") or "inbox")
    priority = str(data.get("priority") or "medium")
    binder = str(data.get("binder") or "")
    due_date = data.get("due_date")
    sync_apple_reminders = bool(data.get("sync_apple_reminders", False))
    # Explicit mission intake only (K15 S3): validate exactly as feed_api does
    # (mission belongs to the active profile and mission.binder == binder).
    mission = data.get("mission") or data.get("mission_id")
    if mission:
        if not isinstance(mission, str):
            return web.json_response({"error": "Mission does not belong to this Binder"}, status=400)
        mission = mission.strip()
        if not mission:
            mission = None
        else:
            from app.services.workflow_manager import WorkflowManager

            selected = next(
                (item for item in WorkflowManager().list_missions(profile_id) if item["id"] == mission),
                None,
            )
            if not selected or selected["binder"] != binder:
                return web.json_response({"error": "Mission does not belong to this Binder"}, status=400)

    store = get_bitchat_store()
    result = store.convert_message_to_task(
        msg_id=msg_id,
        board=board,
        priority=priority,
        binder=binder,
        due_date=due_date,
        sync_apple_reminders=sync_apple_reminders,
        mission=mission or None,
        profile_id=profile_id,
    )

    if not result.get("ok"):
        return web.json_response(result, status=404 if "not found" in result.get("error", "").lower() else 400)

    return web.json_response(result)


async def handle_bitchat_ws(request: web.Request) -> web.WebSocketResponse:
    """GET /api/network/bitchat/ws — WebSocket connection for real-time BitChat.

    The gate runs before the upgrade (same ``profile()`` semantics, no new
    token scheme) and the handshake never beacons (K15 S1/S2/S5).
    """
    profile_id, sender_name, sender_peer_id = _gate(request)
    ws = web.WebSocketResponse()
    await ws.prepare(request)

    _active_websockets.add(ws)
    log.info("BitChat WebSocket connected (total: %d)", len(_active_websockets))

    # Send initial welcome / handshake
    registry = get_mesh_registry()
    await ws.send_str(json.dumps({
        "type": "handshake",
        "peer_id": sender_peer_id,
        "node_name": registry.local_node_name,
        "profile_id": profile_id,
        "sender_name": sender_name,
        "timestamp": asyncio.get_event_loop().time(),
    }))

    store = get_bitchat_store()

    try:
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                try:
                    payload = json.loads(msg.data)
                except Exception:
                    continue

                msg_type = payload.get("type")
                if msg_type == "ping":
                    await ws.send_str(json.dumps({"type": "pong"}))
                elif msg_type in ("chat_message", "send_message"):
                    content = str(payload.get("content") or "").strip()
                    if content:
                        # Server-derived identity wins; claimed name is untrusted metadata.
                        raw_claimed = payload.get("sender_name")
                        claimed = raw_claimed.strip() if isinstance(raw_claimed, str) and raw_claimed.strip() else sender_name
                        channel = str(payload.get("channel") or "#general")
                        record = store.send_message(
                            sender_name=sender_name,
                            content=content,
                            channel=channel,
                            sender_peer_id=sender_peer_id,
                            recipient_id=payload.get("recipient_id"),
                            metadata=payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
                            profile_id=profile_id,
                            claimed_sender_name=claimed,
                        )
                        await broadcast_ws({
                            "type": "chat_message",
                            "channel": channel,
                            "message": record,
                        })
                elif msg_type == "announce":
                    discovery = get_mesh_discovery()
                    discovery.send_broadcast_beacon()
                    peers = registry.get_peers()
                    await ws.send_str(json.dumps({
                        "type": "peer_list",
                        "peers": peers,
                    }))
            elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSE):
                break
    finally:
        _active_websockets.discard(ws)
        log.info("BitChat WebSocket disconnected (remaining: %d)", len(_active_websockets))

    return ws


def register_bitchat_routes(app: web.Application) -> None:
    """Register BitChat & Mesh discovery routes."""
    app.router.add_get("/api/network/mesh/peers", handle_get_peers)
    app.router.add_post("/api/network/mesh/announce", handle_mesh_announce)
    app.router.add_get("/api/network/bitchat/messages", handle_get_messages)
    app.router.add_post("/api/network/bitchat/send", handle_send_message)
    app.router.add_post("/api/network/bitchat/save-to-binder", handle_save_to_binder)
    app.router.add_post("/api/network/bitchat/convert-to-task", handle_convert_to_task)
    app.router.add_get("/api/network/bitchat/ws", handle_bitchat_ws)
