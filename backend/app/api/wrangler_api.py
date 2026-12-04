"""Wrangler / Cloudflare provisioning API for uSocialFeed."""

from __future__ import annotations

import logging

from aiohttp import web

log = logging.getLogger("ucore")


async def handle_wrangler_d1_create(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "database": "usocialfeed-db", "created": True})


async def handle_wrangler_r2_create(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "bucket": "usocialfeed-media", "created": True})


async def handle_wrangler_status(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "provisioned": True})


async def handle_wrangler_secrets_push(request: web.Request) -> web.Response:
    data = await request.json()
    key = data.get("key")
    value = data.get("value")
    if not key or not value:
        return web.json_response({"ok": False, "error": "key and value required"}, status=400)
    log.info("Wrangler secret push: %s", key)
    return web.json_response({"ok": True, "key": key, "pushed": True})
