"""Local Engineering service controls."""
from __future__ import annotations

from aiohttp import web

from app.services import kanban_control


def _local(request: web.Request) -> None:
    if request.remote not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}:
        raise web.HTTPForbidden(text="Engineering controls are local to this host.")


async def kanban_status(request: web.Request) -> web.Response:
    _local(request)
    return web.json_response(kanban_control.status(), headers={"Cache-Control": "no-store"})


async def kanban_ensure(request: web.Request) -> web.Response:
    _local(request)
    result = kanban_control.ensure()
    return web.json_response(result, status=200 if result["success"] else 503)


def register(app: web.Application) -> None:
    app.router.add_get("/api/engineering/kanban", kanban_status)
    app.router.add_post("/api/engineering/kanban/ensure", kanban_ensure)
