"""Settings app inventory and Snackbar-owned local exchange endpoints."""

from aiohttp import web

from app.services.connections.store import CollectionStore


def owner(request):
    from app.api.connections_api import profile

    return profile(request)


async def apps(request):
    owner(request)
    from app.services.app_catalog import catalog

    return web.json_response(catalog())


def _sync_status_payload(profile):
    """Snackbar status with the same plan/capability view Connections already has.

    Additive over the previous payload: plans come from ``sync_plan`` (local state
    only, no adapter constructed), capabilities from the declared contract, and
    counts/conflicts/pending mirror ``connections_api.state``.
    """
    import platform

    from app.services.connections.capabilities import provider_capabilities
    from app.services.connections.engine import sync_plan

    store = CollectionStore()
    connections = store.connections(profile)
    host = platform.system()
    # One capability summary per provider present, computed once per request.
    capabilities = {
        provider: provider_capabilities(provider, host_platform=host)
        for provider in sorted({c["provider"] for c in connections})
    }
    conf = [c for c in store.conflicts(profile)]
    pending = [
        p for p in store.pending_exports(profile)
        if any(c["id"] == p["connection"] for c in connections)
    ]
    return {
        "coordinator": "snackbar",
        "connections": connections,
        "browser_mode": "manual-file-exchange",
        "plans": {c["id"]: sync_plan(store, c) for c in connections},
        "capabilities": capabilities,
        "counts": {
            kind: sum(1 for r in store.records(profile, kind) if not r["data"].get("merged_into"))
            for kind in ("tasks", "contacts", "notes", "calendar", "mail")
        },
        "conflicts": len(conf),
        "pending_exports": len(pending),
    }


async def sync_status(request):
    profile = owner(request)
    return web.json_response(_sync_status_payload(profile))


async def sync_run(request):
    profile = owner(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="Expected an object")
    from app.services.snackbar_sync import sync_connection

    try:
        return web.json_response(
            await sync_connection(profile, body.get("connection", ""), manual=True)
        )
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None


async def browser_import(request):
    profile = owner(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="Expected an object")
    import asyncio

    from app.services.browser_library import import_html

    try:
        result = await asyncio.to_thread(
            import_html,
            CollectionStore(),
            profile,
            body.get("html"),
            body.get("source", "browser"),
            body.get("selection", "all"),
        )
        from app.services.connections.engine import SyncEngine

        await asyncio.to_thread(SyncEngine().project_feed, profile)
        return web.json_response(result)
    except (ValueError, TypeError) as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None


async def thunderbird_import(request):
    profile_id = owner(request)
    import asyncio
    import platform

    from app.services.local_mail_intake import import_eml

    if platform.system() != "Linux":
        return web.json_response({"error": "Thunderbird intake is available on Linux"}, status=404)
    if request.content_type != "message/rfc822":
        return web.json_response({"error": "Choose a saved Thunderbird .eml message"}, status=415)
    content = bytearray()
    async for chunk in request.content.iter_chunked(128 * 1024):
        content.extend(chunk)
        if len(content) > 5_000_000:
            return web.json_response({"error": "Choose an .eml message under 5 MB"}, status=413)
    try:
        return web.json_response(await asyncio.to_thread(import_eml, profile_id, bytes(content)))
    except (OSError, ValueError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def standard_import(request):
    """Import a .vcf/.ics file exported by a stable local app (Linux handoff).

    Bounded raw body like the Thunderbird intake; import-only — no export, no
    writeback, no live adapter. Host-agnostic (a file import, not app access),
    so unlike Thunderbird intake this is not Linux-gated.
    """
    profile_id = owner(request)
    import asyncio

    from app.services.standard_handoff import MAX_BYTES, import_standard

    content_length = request.content_length
    if content_length is not None and content_length > MAX_BYTES:
        return web.json_response({"error": "Choose a standards export under 2 MB"}, status=413)
    content = bytearray()
    async for chunk in request.content.iter_chunked(128 * 1024):
        content.extend(chunk)
        if len(content) > MAX_BYTES:
            return web.json_response({"error": "Choose a standards export under 2 MB"}, status=413)
    if not content:
        return web.json_response({"error": "Choose a .vcf or .ics file"}, status=400)
    source = (request.query.get("source") or "auto").lower()
    filename = request.query.get("filename", "")
    try:
        result = await asyncio.to_thread(
            import_standard,
            CollectionStore(),
            profile_id,
            bytes(content),
            source=source,
            filename=filename,
        )
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    from app.services.connections.engine import SyncEngine

    await asyncio.to_thread(SyncEngine().project_feed, profile_id)
    return web.json_response(result)


async def browser_export(request):
    profile = owner(request)
    from app.services.browser_library import export_html

    return web.Response(
        text=export_html(CollectionStore().records(profile)),
        content_type="text/html",
        headers={
            "Content-Disposition": 'attachment; filename="udos-bookmarks.html"',
            "Content-Security-Policy": "default-src 'none'",
        },
    )


def register(app):
    app.router.add_get("/api/apps", apps)
    app.router.add_post("/api/snackbar/sync/thunderbird/import", thunderbird_import)
    app.router.add_post("/api/snackbar/sync/standard/import", standard_import)
    app.router.add_get("/api/snackbar/sync", sync_status)
    app.router.add_post("/api/snackbar/sync", sync_run)
    app.router.add_post("/api/snackbar/sync/browser/import", browser_import)
    app.router.add_get("/api/snackbar/sync/browser/export", browser_export)
