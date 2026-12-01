"""Library Index API — endpoints for unified vault search."""
from __future__ import annotations

import logging
from pathlib import Path

from aiohttp import web

log = logging.getLogger("ucore.library_api")


async def handle_library_workspaces(request: web.Request) -> web.Response:
    """GET /api/library/workspaces — list registered additional workspaces."""
    try:
        from app.services.library_index import list_workspaces

        return web.json_response({"workspaces": list_workspaces()})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_library_remove_workspace(request: web.Request) -> web.Response:
    """DELETE /api/library/workspaces?source=... — unregister a workspace."""
    source = request.query.get("source", "").strip()
    if not source:
        return web.json_response({"error": "source is required"}, status=400)
    try:
        from app.services.library_index import remove_workspace

        return web.json_response(remove_workspace(source))
    except Exception as exc:
        log.exception("Remove workspace failed")
        return web.json_response({"error": str(exc)}, status=500)


async def handle_library_add_workspace(request: web.Request) -> web.Response:
    """POST /api/library/workspaces — register an existing vault/folder."""
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON payload"}, status=400)

    path_value = str(body.get("path") or "").strip()
    name = str(body.get("name") or "").strip()
    if not path_value:
        return web.json_response({"error": "path is required"}, status=400)

    try:
        from app.services.library_index import register_workspace

        result = register_workspace(name, path_value)
        return web.json_response({"status": "ok", **result})
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        log.exception("Add workspace failed")
        return web.json_response({"error": str(exc)}, status=500)


async def handle_library_workspace_file(request: web.Request) -> web.Response:
    """POST /api/library/workspaces/file — create a markdown file in a workspace."""
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        return web.json_response({"error": "Invalid JSON payload"}, status=400)

    source = str(body.get("source") or "").strip()
    if not source:
        return web.json_response({"error": "source is required"}, status=400)

    try:
        from app.services.library_index import create_workspace_file

        result = create_workspace_file(
            source=source,
            title=str(body.get("title") or ""),
            filename=str(body.get("filename") or ""),
            binder=str(body.get("binder") or ""),
            content=str(body.get("content") or ""),
        )
        return web.json_response(result)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        log.exception("Create workspace file failed")
        return web.json_response({"error": str(exc)}, status=500)


async def handle_library_browse(request: web.Request) -> web.Response:
    """GET /api/library/browse?path=... — list subdirectories for the picker."""
    try:
        from app.services.library_index import browse_directory

        path_value = request.query.get("path", "").strip()
        return web.json_response(browse_directory(path_value))
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


def _is_allowed_library_path(path: Path) -> bool:
    """Allow reads only from configured library roots."""
    from app.services.library_index import VAULT_PATHS

    try:
        resolved = path.expanduser().resolve()
    except Exception:
        return False

    for root in VAULT_PATHS.values():
        try:
            if resolved.is_relative_to(root.expanduser().resolve()):
                return True
        except Exception:
            continue
    return False


async def handle_library_build(request: web.Request) -> web.Response:
    """POST /api/library/build — rebuild the unified index."""
    try:
        from app.services.library_index import build_index

        result = build_index()
        return web.json_response(result)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_library_search(request: web.Request) -> web.Response:
    """GET /api/library/search?q=...&source=..."""
    try:
        from app.services.library_index import search

        query = request.query.get("q", "")
        source = request.query.get("source")
        limit = min(1000, max(1, int(request.query.get("limit", 50))))
        offset = max(0, int(request.query.get("offset", 0)))

        if not query:
            return web.json_response(
                {"error": "Query parameter 'q' is required"},
                status=400,
            )

        results = search(query, source=source, limit=limit, offset=offset)
        return web.json_response({
            "query": query,
            "source": source,
            "count": len(results),
            "results": results,
        })
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_library_references_rebuild(request: web.Request) -> web.Response:
    """POST /api/library/references/rebuild — rebuild the reference catalogue from archives.

    The rebuild walks Vault history, edition manifests, Nugget records and receipts, so it
    runs off the event loop: a live surface must stay responsive while the index is replaced.
    """
    try:
        import asyncio

        from app.services.reference_catalogue import rebuild_catalogue

        result = await asyncio.to_thread(rebuild_catalogue)
        return web.json_response(result)
    except Exception as e:
        log.warning("Reference rebuild failed: %s", e)
        return web.json_response({"error": str(e)}, status=500)


async def handle_library_references_search(request: web.Request) -> web.Response:
    """GET /api/library/references/search?q=...&kind=...&binder=...&scope=...&limit=..."""
    try:
        import asyncio

        from app.services.reference_catalogue import search_references

        query = request.query.get("q", "")
        kind = request.query.get("kind") or None
        scope = request.query.get("scope") or None
        binder = request.query.get("binder") or None
        limit = min(500, max(1, int(request.query.get("limit", 50))))

        results = await asyncio.to_thread(
            search_references,
            query,
            kind=kind,
            scope=scope,
            binder_id=binder,
            limit=limit,
        )
        return web.json_response({
            "query": query,
            "filters": {"kind": kind, "scope": scope, "binder": binder, "limit": limit},
            "count": len(results),
            "results": results,
        })
    except Exception as e:
        log.warning("Reference search failed: %s", e)
        return web.json_response({"error": str(e)}, status=500)


async def handle_library_reference_resolve(request: web.Request) -> web.Response:
    """GET /api/library/references/resolve?id=... — verify a stored reference."""
    reference_id = request.query.get("id", "").strip()
    if not reference_id:
        return web.json_response({"error": "Query parameter 'id' is required"}, status=400)
    try:
        import asyncio

        from app.services.reference_catalogue import resolve_reference

        resolved = await asyncio.to_thread(
            resolve_reference, reference_id,
            include_preview=request.query.get("preview") == "1",
        )
        status = 404 if resolved.get("state") == "missing" else 200
        return web.json_response(resolved, status=status)
    except Exception as e:
        log.warning("Reference resolve failed: %s", e)
        return web.json_response({"error": str(e)}, status=500)


async def handle_library_file(request: web.Request) -> web.Response:
    """GET /api/library/file?path=... — read an indexed vault file."""
    path_value = request.query.get("path", "").strip()
    if not path_value:
        return web.json_response(
            {"error": "Query parameter 'path' is required"},
            status=400,
        )

    path = Path(path_value)
    if not _is_allowed_library_path(path):
        return web.json_response(
            {"error": "Path is outside library roots"},
            status=403,
        )
    if not path.exists() or not path.is_file():
        return web.json_response({"error": "File not found"}, status=404)

    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

    return web.json_response({
        "path": str(path),
        "filename": path.name,
        "extension": path.suffix.lower().lstrip("."),
        "content": content,
    })


async def handle_library_stats(request: web.Request) -> web.Response:
    """GET /api/library/stats — index statistics."""
    try:
        from app.services.library_index import get_stats

        stats = get_stats()
        return web.json_response(stats)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


def register_library_routes(app: web.Application) -> None:
    """Register library index routes."""
    app.router.add_post("/api/library/build", handle_library_build)
    app.router.add_get("/api/library/search", handle_library_search)
    app.router.add_post(
        "/api/library/references/rebuild", handle_library_references_rebuild
    )
    app.router.add_get(
        "/api/library/references/search", handle_library_references_search
    )
    app.router.add_get(
        "/api/library/references/resolve", handle_library_reference_resolve
    )
    app.router.add_get("/api/library/file", handle_library_file)
    app.router.add_get("/api/library/stats", handle_library_stats)
    app.router.add_get("/api/library/workspaces", handle_library_workspaces)
    app.router.add_post("/api/library/workspaces", handle_library_add_workspace)
    app.router.add_delete("/api/library/workspaces", handle_library_remove_workspace)
    app.router.add_post(
        "/api/library/workspaces/file", handle_library_workspace_file,
    )
    app.router.add_get("/api/library/browse", handle_library_browse)
