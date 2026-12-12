"""Local Engineering Kanban controls (loopback board lifecycle only).

These routes are deliberately narrow: status is read-only, and the two
POST actions only ever start/attach to the one Cline Kanban board on
127.0.0.1:3484 (or open it in Safari on macOS). There is no generic
command execution, no second daemon and no model/task launching here —
starting the board is separate from running Cline rounds, which stay
with uEngineering / the operator's own session.

Authority: every route requires a loopback caller; the POST actions
additionally require an authenticated profile holding ``system_admin``
(the Wizard capability governs host process starts). The Advanced
display preference controls *visibility* of the Snackbar panel and
never grants this authority.
"""
from __future__ import annotations

import asyncio
import re

from aiohttp import web

from app.api.connections_api import profile
from app.services import kanban_control
from app.services.human_roles import has_capability
from app.services.identity import get_full_identity

_LAUNCH_LOCK = web.AppKey("engineering_launch_lock", asyncio.Lock)
_BOARD_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")
_LOCAL_ORIGIN_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _local(request: web.Request) -> None:
    if request.remote not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}:
        raise web.HTTPForbidden(text="Engineering controls are local to this host.")


def _authorize_start(request: web.Request) -> None:
    """Loopback + authenticated system_admin for host process actions."""
    _local(request)
    identity = get_full_identity()
    profile(request, identity=identity)
    role = str((identity.get("active_profile") or {}).get("role", ""))
    if not has_capability(role, "system_admin", authenticated=bool(identity.get("authenticated"))):
        raise web.HTTPForbidden(
            text="Starting the Kanban board requires the system_admin capability (Wizard profile)."
        )


async def kanban_status(request: web.Request) -> web.Response:
    _local(request)
    return web.json_response(
        await asyncio.to_thread(kanban_control.status),
        headers={"Cache-Control": "no-store"},
    )


async def kanban_ensure(request: web.Request) -> web.Response:
    _authorize_start(request)
    async with request.app[_LAUNCH_LOCK]:
        result = await asyncio.to_thread(kanban_control.ensure)
    return web.json_response(result, status=200 if result["success"] else 503)


async def kanban_open(request: web.Request) -> web.Response:
    _authorize_start(request)
    try:
        from urllib.parse import urlsplit

        origin = urlsplit(request.headers.get("Origin", ""))
    except ValueError:
        raise web.HTTPForbidden(text="Invalid origin.") from None
    if origin.scheme not in {"http", "https"} or origin.hostname not in _LOCAL_ORIGIN_HOSTS:
        raise web.HTTPForbidden(text="Open Kanban from the local uCore webapp.")
    board = request.match_info["board"]
    if not _BOARD_RE.fullmatch(board):
        raise web.HTTPBadRequest(text="Invalid Kanban board.")
    async with request.app[_LAUNCH_LOCK]:
        result = await asyncio.to_thread(kanban_control.open_in_safari, board)
    return web.json_response(result, status=200 if result["success"] else 503)


async def _maybe_auto_start(app: web.Application) -> None:
    """Start the board on uCore startup only when the profile opted in.

    Opt-in lives in the existing user-preferences owner
    (``kanbanAutoStart``, default off). Startup never writes the
    preference, and a board already running is reused, not restarted.
    Failures are logged, never fatal to uCore startup.
    """
    import logging

    log = logging.getLogger("ucore.engineering")
    try:
        from app.services.settings_manager import get_settings_manager

        prefs = get_settings_manager().get_user_preferences()
        if prefs.get("kanbanAutoStart") is not True:
            return
        async with app[_LAUNCH_LOCK]:
            result = await asyncio.to_thread(kanban_control.ensure)
        if result.get("success"):
            log.info("Cline Kanban auto-started (kanbanAutoStart opt-in).")
        else:
            log.warning("Kanban auto-start did not succeed: %s", result.get("message"))
    except Exception:  # noqa: BLE001 - auto-start must never block startup
        log.warning("Kanban auto-start check failed", exc_info=True)


def register(app: web.Application) -> None:
    app[_LAUNCH_LOCK] = asyncio.Lock()
    app.router.add_get("/api/engineering/kanban", kanban_status)
    app.router.add_post("/api/engineering/kanban/ensure", kanban_ensure)
    app.router.add_post("/api/engineering/kanban/open/{board}", kanban_open)
    app.on_startup.append(_maybe_auto_start)
