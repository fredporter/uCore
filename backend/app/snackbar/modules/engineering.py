"""Local Engineering service controls."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit

from aiohttp import web

from app.services import kanban_control


_LAUNCH_LOCK = web.AppKey("engineering_launch_lock", asyncio.Lock)


def _local(request: web.Request) -> None:
    if request.remote not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}:
        raise web.HTTPForbidden(text="Engineering controls are local to this host.")


async def kanban_status(request: web.Request) -> web.Response:
    _local(request)
    return web.json_response(await asyncio.to_thread(kanban_control.status), headers={"Cache-Control": "no-store"})


async def kanban_ensure(request: web.Request) -> web.Response:
    _local(request)
    async with request.app[_LAUNCH_LOCK]:
        result = await asyncio.to_thread(kanban_control.ensure)
    return web.json_response(result, status=200 if result["success"] else 503)



async def kanban_open(request: web.Request) -> web.Response:
    _local(request)
    try:
        origin = urlsplit(request.headers.get("Origin", ""))
    except ValueError:
        raise web.HTTPForbidden(text="Invalid origin.") from None
    if origin.scheme not in {"http", "https"} or origin.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise web.HTTPForbidden(text="Open Kanban from the local uCore webapp.")
    board = request.match_info["board"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", board):
        raise web.HTTPBadRequest(text="Invalid Kanban board.")
    async with request.app[_LAUNCH_LOCK]:
        result = await asyncio.to_thread(kanban_control.open_in_safari, board)
    return web.json_response(result, status=200 if result["success"] else 503)


def register(app: web.Application) -> None:
    app[_LAUNCH_LOCK] = asyncio.Lock()
    app.router.add_get("/api/engineering/kanban", kanban_status)
    app.router.add_post("/api/engineering/kanban/ensure", kanban_ensure)
    app.router.add_post("/api/engineering/kanban/open/{board}", kanban_open)
