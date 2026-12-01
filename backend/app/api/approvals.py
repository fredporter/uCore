"""Approvals surface API — cards reconciled against git, read-only.

Every read requires an authenticated local profile, like the other host routes.
Approval and annotation actions arrive in later milestones and stay behind an
owner/wizard check with an explicit confirm header.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from aiohttp import web

from app.services.annotations import (
    AnnotationError,
    capture_path,
    capture_preview,
    list_annotations,
    retry_annotation,
    save_annotation,
)
from app.services.identity import get_full_identity
from app.services.preview_registry import (
    PreviewError,
    list_previews,
    start_preview,
    stop_preview,
)
from app.services.preview_registry import (
    status as preview_status,
)
from app.services.round_accept import RoundError, settle
from app.services.round_state import list_approval_items

log = logging.getLogger("ucore.approvals")

APPROVAL_COLUMNS = ("review", "in_progress", "backlog")
OWNER_ROLES = {"owner", "wizard"}


def _require_profile() -> str:
    identity = get_full_identity()
    if not identity.get("authenticated") or not identity.get("active_profile_id"):
        raise web.HTTPUnauthorized(text="Choose a local user profile first")
    return identity["active_profile_id"]


def _require_owner(request: web.Request) -> str:
    """Owner or Wizard only, with an explicit confirm header."""
    identity = get_full_identity()
    profile = identity.get("active_profile") or {}
    if not identity.get("authenticated") or not profile.get("id"):
        raise web.HTTPUnauthorized(text="Choose a local user profile first")
    if profile.get("role") not in OWNER_ROLES:
        raise web.HTTPForbidden(text="Owner or Wizard profile required")
    if request.headers.get("x-ucore-confirm", "").lower() != "yes":
        raise web.HTTPForbidden(text="Add x-ucore-confirm: yes to start or stop a preview")
    return profile["id"]


def _require_confirm(request: web.Request) -> str:
    """Any authenticated profile, with an explicit confirm header."""
    profile = _require_profile()
    if request.headers.get("x-ucore-confirm", "").lower() != "yes":
        raise web.HTTPForbidden(text="Add x-ucore-confirm: yes to capture or annotate")
    return profile


def _card_context(card: str) -> dict:
    payload = list_approval_items(columns=APPROVAL_COLUMNS)
    item = next((entry for entry in payload["items"] if entry["card"] == card), None)
    if item is None:
        raise web.HTTPNotFound(text=f"Card {card} is not on a live board column")
    return item


def _columns(request: web.Request) -> tuple[str, ...]:
    """Requested columns, defaulting to the ones that can need a decision."""
    raw = request.query.get("columns", "")
    names = tuple(name.strip() for name in raw.split(",") if name.strip())
    chosen = tuple(name for name in names if name in APPROVAL_COLUMNS)
    return chosen or ("review", "in_progress")


async def handle_approvals_list(request: web.Request) -> web.Response:
    """GET /api/approvals[?columns=review,in_progress] — cards vs git."""
    _require_profile()
    columns = _columns(request)
    payload = await asyncio.to_thread(
        lambda: list_approval_items(columns=columns)
    )
    return web.json_response(payload)


async def handle_previews_list(request: web.Request) -> web.Response:
    """GET /api/approvals/previews — registered previews and their liveness."""
    _require_profile()
    return web.json_response(await asyncio.to_thread(list_previews))


async def handle_preview_status(request: web.Request) -> web.Response:
    """GET /api/approvals/{card}/preview — one preview's state."""
    _require_profile()
    card = request.match_info["card"]
    return web.json_response(await asyncio.to_thread(preview_status, card))


async def handle_preview_start(request: web.Request) -> web.Response:
    """POST /api/approvals/{card}/preview — start the card's preview (Owner/Wizard)."""
    _require_owner(request)
    card = request.match_info["card"]
    try:
        item = await asyncio.to_thread(_card_context, card)
        worktree = Path(item["worktree"]) if item.get("worktree") else None
        result = await asyncio.to_thread(
            start_preview, card, Path(item["repository"]), worktree
        )
        return web.json_response(result)
    except PreviewError as exc:
        return web.json_response({"error": str(exc)}, status=409)


async def handle_preview_stop(request: web.Request) -> web.Response:
    """DELETE /api/approvals/{card}/preview — stop the preview this service started."""
    _require_owner(request)
    card = request.match_info["card"]
    try:
        return web.json_response(await asyncio.to_thread(stop_preview, card))
    except PreviewError as exc:
        return web.json_response({"error": str(exc)}, status=409)


async def handle_capture_start(request: web.Request) -> web.Response:
    """POST /api/approvals/{card}/capture — screenshot the running preview."""
    _require_confirm(request)
    card = request.match_info["card"]
    await asyncio.to_thread(_card_context, card)
    preview = await asyncio.to_thread(preview_status, card)
    url = (preview or {}).get("url")
    if not url:
        return web.json_response(
            {"error": "Start a preview before capturing it"}, status=409
        )
    try:
        result = await asyncio.to_thread(capture_preview, card, url)
    except AnnotationError as exc:
        return web.json_response({"error": str(exc)}, status=502)
    return web.json_response(result)


async def handle_capture_image(request: web.Request) -> web.StreamResponse:
    """GET /api/approvals/{card}/capture — the latest capture as PNG."""
    _require_profile()
    path = capture_path(request.match_info["card"])
    if not path.is_file():
        raise web.HTTPNotFound(text="No capture yet")
    return web.FileResponse(path, headers={"cache-control": "no-store"})


async def handle_annotate(request: web.Request) -> web.Response:
    """POST /api/approvals/{card}/annotate — store markup and deliver it to Cline."""
    _require_confirm(request)
    card = request.match_info["card"]
    item = await asyncio.to_thread(_card_context, card)
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "body must be JSON"}, status=400)
    try:
        result = await asyncio.to_thread(
            save_annotation,
            card,
            body.get("note", ""),
            body.get("shapes") or [],
            body.get("image", ""),
            body.get("surface", ""),
            workspace=item["board"],
        )
    except AnnotationError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(result)


async def handle_annotations_list(request: web.Request) -> web.Response:
    _require_profile()
    card = request.match_info["card"]
    item = await asyncio.to_thread(_card_context, card)
    notes = await asyncio.to_thread(list_annotations, card, item["board"])
    return web.json_response({"items": notes})


async def handle_annotation_retry(request: web.Request) -> web.Response:
    _require_confirm(request)
    card = request.match_info["card"]
    item = await asyncio.to_thread(_card_context, card)
    try:
        result = await asyncio.to_thread(retry_annotation, card, request.match_info["annotation"], item["board"])
    except AnnotationError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    return web.json_response(result)


async def handle_round_settle(request: web.Request) -> web.Response:
    """POST /api/approvals/{card}/round — approve, reconcile or park, with a receipt."""
    actor = _require_owner(request)
    card = request.match_info["card"]
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "body must be JSON"}, status=400)
    try:
        item = await asyncio.to_thread(_card_context, card)
        receipt = await asyncio.to_thread(
            settle, card, body.get("intent", ""), actor, body.get("reason", ""), workspace=item["board"]
        )
    except RoundError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except (OSError, ValueError) as exc:
        log.warning("Round settle failed for %s: %s", card, exc)
        return web.json_response({"error": "board runtime unavailable"}, status=502)
    log.info("%s settled %s as %s", actor, card, receipt["intent"])
    return web.json_response(receipt)


def register_approvals_routes(app: web.Application) -> None:
    """Register the approvals surface routes."""
    app.router.add_get("/api/approvals", handle_approvals_list)
    app.router.add_get("/api/approvals/previews", handle_previews_list)
    app.router.add_get("/api/approvals/{card}/preview", handle_preview_status)
    app.router.add_post("/api/approvals/{card}/preview", handle_preview_start)
    app.router.add_delete("/api/approvals/{card}/preview", handle_preview_stop)
    app.router.add_post("/api/approvals/{card}/capture", handle_capture_start)
    app.router.add_get("/api/approvals/{card}/capture", handle_capture_image)
    app.router.add_post("/api/approvals/{card}/annotate", handle_annotate)
    app.router.add_get("/api/approvals/{card}/annotations", handle_annotations_list)
    app.router.add_post("/api/approvals/{card}/annotations/{annotation}/retry", handle_annotation_retry)
    app.router.add_post("/api/approvals/{card}/round", handle_round_settle)
