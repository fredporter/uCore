"""Popcorn orchestration routes (macOS only)."""
from __future__ import annotations

import asyncio
import platform as plat_module

from aiohttp import web

from app.api.connections_api import profile
from app.services import popcorn_menu
from app.services.identity import get_full_identity


async def popcorn_status_handler(request: web.Request) -> web.Response:
    """GET /api/surfaces/popcorn/status — get Popcorn status."""
    try:
        if plat_module.system() != "Darwin":
            return web.json_response(
                {"error": "Popcorn is macOS-only"}, status=501,
            )

        from app.services.popcorn_manager import get_popcorn_status

        status = await asyncio.to_thread(get_popcorn_status)
        return web.json_response(status)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def popcorn_action_handler(request: web.Request) -> web.Response:
    """POST /api/surfaces/popcorn/{action} — control Popcorn."""
    try:
        if plat_module.system() != "Darwin":
            return web.json_response(
                {"error": "Popcorn is macOS-only"}, status=501,
            )

        action = request.match_info.get("action", "").lower()
        from app.services.popcorn_manager import perform_action

        result = await asyncio.to_thread(perform_action, action)
        status_code = 200 if result.get("success") else 400
        return web.json_response(result, status=status_code)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def popcorn_menu_handler(request: web.Request) -> web.Response:
    if plat_module.system() != "Darwin":
        raise web.HTTPNotImplemented(text="Popcorn is macOS-only.")
    if request.remote not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}:
        raise web.HTTPForbidden(text="Popcorn settings are local to this Mac.")
    identity = get_full_identity()
    profile(request, identity=identity)
    role = str((identity.get("active_profile") or {}).get("role", ""))
    from app.services.human_roles import is_wizard
    if not is_wizard(role, authenticated=bool(identity.get("authenticated"))):
        raise web.HTTPForbidden(text="The Mac’s owner or wizard can edit the Popcorn menu.")
    try:
        items = popcorn_menu.save((await request.json())["items"]) if request.method == "PUT" else popcorn_menu.load()
    except (KeyError, TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid Popcorn menu settings.") from None
    return web.json_response({"fields": popcorn_menu.FIELDS, "items": items}, headers={"Cache-Control": "no-store"})


def register(app: web.Application) -> None:
    app.router.add_get("/api/surfaces/popcorn/menu", popcorn_menu_handler)
    app.router.add_put("/api/surfaces/popcorn/menu", popcorn_menu_handler)
    app.router.add_get(
        "/api/surfaces/popcorn/status", popcorn_status_handler,
    )
    app.router.add_post(
        "/api/surfaces/popcorn/{action}", popcorn_action_handler,
    )
