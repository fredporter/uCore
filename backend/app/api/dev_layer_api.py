"""Compatibility reads for the retired Dev Layer.

All mutating endpoints (enable, toggle) are removed. Read-only endpoints return
static retired responses without initialising any development services.
"""
from __future__ import annotations

import logging

from aiohttp import web

from app.core.settings import settings

log = logging.getLogger("ucore.api.dev_layer")


def _retired_state() -> dict:
    return {"mode": "off", "status": "retired", "available": False, "owner": "external-development"}


async def handle_get_dev_state(request: web.Request) -> web.Response:
    """Expose compatibility state without restoring a persisted development mode."""
    return web.json_response(_retired_state())


async def handle_get_dev_hud(request: web.Request) -> web.Response:
    """Retain the read URL without scanning tasks or initialising dev managers."""
    return web.json_response({
        "dev_mode": _retired_state(),
        "tasks": {},
        "variables": {},
        "capabilities": {},
        "quick_actions": [],
    })


def register_dev_layer_routes(app: web.Application) -> None:
    """Register Dev Layer API routes (read-only retired endpoints)."""
    app.router.add_get("/api/dev-layer/state", handle_get_dev_state)
    app.router.add_get("/api/dev-layer/hud", handle_get_dev_hud)
    log.debug("Dev Layer API routes registered (read-only retired)")
