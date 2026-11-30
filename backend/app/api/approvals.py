"""Approvals surface API — cards reconciled against git, read-only.

Every read requires an authenticated local profile, like the other host routes.
Approval and annotation actions arrive in later milestones and stay behind an
owner/wizard check with an explicit confirm header.
"""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from app.services.identity import get_full_identity
from app.services.round_state import list_approval_items

log = logging.getLogger("ucore.approvals")

APPROVAL_COLUMNS = ("review", "in_progress", "backlog")


def _require_profile() -> str:
    identity = get_full_identity()
    if not identity.get("authenticated") or not identity.get("active_profile_id"):
        raise web.HTTPUnauthorized(text="Choose a local user profile first")
    return identity["active_profile_id"]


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


def register_approvals_routes(app: web.Application) -> None:
    """Register the approvals surface routes."""
    app.router.add_get("/api/approvals", handle_approvals_list)
