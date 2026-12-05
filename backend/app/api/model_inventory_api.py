"""Central model inventory endpoints."""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from app.services import model_inventory

log = logging.getLogger("model_inventory")
REFRESH_TASK_KEY = web.AppKey("model_inventory_refresh", object)


def _flag(request: web.Request, name: str) -> bool | None:
    value = request.query.get(name)
    return None if value is None else value.lower() in {"1", "true", "yes"}


async def handle_inventory(request: web.Request) -> web.Response:
    data = await asyncio.to_thread(model_inventory.load)
    try:
        limit = int(request.query.get("limit", "100"))
    except ValueError:
        limit = 100
    available = _flag(request, "available")
    rows = model_inventory.query(
        data, provider=request.query.get("provider", ""), free=_flag(request, "free"),
        tools=_flag(request, "tools"), available=True if available is None else available, limit=limit)
    return web.json_response({"updated_at": data["updated_at"], "stale": model_inventory.is_stale(data),
                              "sources": data["sources"], "models": rows, "count": len(rows)})


async def handle_inventory_changes(request: web.Request) -> web.Response:
    data = await asyncio.to_thread(model_inventory.load)
    try:
        limit = max(1, min(int(request.query.get("limit", "50")), 500))
    except ValueError:
        limit = 50
    return web.json_response({"changes": list(reversed(data["changes"]))[:limit]})


async def handle_inventory_refresh(_request: web.Request) -> web.Response:
    data = await asyncio.to_thread(model_inventory.refresh)
    return web.json_response({"updated_at": data["updated_at"], "sources": data["sources"],
                              "changes": list(reversed(data["changes"]))[:20]})


async def model_inventory_ctx(app: web.Application):
    """Refresh the inventory daily; a failed refresh is logged and retried next hour."""
    async def loop() -> None:
        while True:
            delay = model_inventory.REFRESH_SECONDS
            try:
                if model_inventory.is_stale():
                    await asyncio.to_thread(model_inventory.refresh)
            except Exception as exc:  # noqa: BLE001 - the scheduler must keep running
                log.warning("Model inventory refresh failed: %s", exc)
                delay = 3600
            await asyncio.sleep(min(delay, 3600))

    app[REFRESH_TASK_KEY] = task = asyncio.create_task(loop(), name="model-inventory")
    try:
        yield
    finally:
        task.cancel()
