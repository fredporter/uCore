"""Reviewed application catalogue API.

The catalogue is read-only from the API's point of view; installing, verifying and
rolling back are the only writes, and each one runs the installer on a worker
thread so a large artifact never blocks the event loop.

Removal answers ``501`` with a reason instead of pretending: data-preserving
removal is a later card (A03/C06). A host-provided application answers ``409`` with
the same honesty — uCore does not install a second Ollama beside the host's.

Mutating routes require ``manage_applications``; reads do not.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from aiohttp import web

from app.services.app_catalogue import installer, resolver
from app.services.app_catalogue.manifest import (
    AppCatalogueError,
    catalogue_path,
    find_entry,
    load_catalogue,
)

log = logging.getLogger("ucore.api.catalogue")

CAPABILITY = "manage_applications"
FORBIDDEN = "Managing installed applications requires an administrator profile."
CATALOGUE_PATH: Path | None = None


def _has_capability() -> bool:
    """Read the capability lazily so profile switches and tests take effect."""
    from app.services.identity import has_publishing_capability

    return has_publishing_capability(CAPABILITY)


def _forbidden() -> web.Response:
    return web.json_response({"error": FORBIDDEN}, status=403)


def _catalogue() -> dict[str, Any]:
    return load_catalogue(CATALOGUE_PATH if CATALOGUE_PATH is not None else catalogue_path())


def _entry(app_id: str) -> dict[str, Any] | None:
    return find_entry(_catalogue(), app_id)


def _error(exc: Exception) -> web.Response:
    if isinstance(exc, PermissionError):
        return web.json_response({"error": str(exc)}, status=403)
    if isinstance(
        exc,
        (
            installer.AppVerificationFailed,
            installer.AppRollbackUnavailable,
            installer.AppInstallError,
        ),
    ):
        return web.json_response({"error": str(exc)}, status=409)
    if isinstance(exc, AppCatalogueError):
        return web.json_response({"error": str(exc)}, status=400)
    log.error("Catalogue request failed: %s", exc)
    return web.json_response({"error": str(exc)}, status=500)


def _unknown(app_id: str) -> web.Response:
    return web.json_response(
        {"error": f"'{app_id}' is not in the reviewed app catalogue."}, status=404
    )


async def _described(entry: dict[str, Any]) -> dict[str, Any]:
    """One entry with what this host reports about it."""
    evaluation = await asyncio.to_thread(resolver.evaluate, entry)
    return {**entry, **evaluation}


async def handle_catalogue(request: web.Request) -> web.Response:
    """GET /api/catalogue?type= — every entry with its resolved state."""
    try:
        catalogue = _catalogue()
        app_type = request.query.get("type")
        entries = catalogue["entries"]
        if app_type:
            known = {entry["type"] for entry in entries}
            if app_type not in known:
                return web.json_response(
                    {
                        "error": (
                            f"type: '{app_type}' is not one of {', '.join(sorted(known))}"
                        )
                    },
                    status=400,
                )
            entries = [entry for entry in entries if entry["type"] == app_type]
        rows = []
        for entry in entries:
            rows.append(await _described(entry))
    except AppCatalogueError as exc:
        return _error(exc)
    return web.json_response(
        {
            "schema": catalogue["schema"],
            "reviewed": catalogue["reviewed"],
            "owner": catalogue["owner"],
            "entries": rows,
            "count": len(rows),
        }
    )


async def handle_catalogue_entry(request: web.Request) -> web.Response:
    """GET /api/catalogue/{id} — one entry with its state and install record."""
    app_id = request.match_info.get("id", "").strip()
    try:
        entry = _entry(app_id)
        if entry is None:
            return _unknown(app_id)
        described = await _described(entry)
        described["installed"] = await asyncio.to_thread(installer.status, entry)
    except AppCatalogueError as exc:
        return _error(exc)
    return web.json_response(described)
async def handle_catalogue_install(request: web.Request) -> web.Response:
    """POST /api/catalogue/{id}/install — stage, verify and activate one release."""
    if not _has_capability():
        return _forbidden()
    app_id = request.match_info.get("id", "").strip()
    # Optional explicit Mission link for the attempt/install receipt (A07).
    mission_id = None
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 - bodyless installs remain valid
        body = None
    if isinstance(body, dict) and body.get("mission_id") is not None:
        raw_mission = body["mission_id"]
        if not isinstance(raw_mission, str) or not raw_mission.strip():
            return web.json_response({"error": "Invalid mission ID"}, status=400)
        mission_id = raw_mission.strip()
        try:
            import uuid

            uuid.UUID(mission_id)
        except ValueError:
            return web.json_response({"error": "Invalid mission ID"}, status=400)
    try:
        entry = _entry(app_id)
        if entry is None:
            return _unknown(app_id)
        result = await asyncio.to_thread(installer.install, entry, mission_id=mission_id)
    except Exception as exc:  # noqa: BLE001 - mapped to a status by _error
        return _error(exc)
    return web.json_response({"success": True, **result})


async def handle_catalogue_verify(request: web.Request) -> web.Response:
    """POST /api/catalogue/{id}/verify — re-hash the active payload."""
    if not _has_capability():
        return _forbidden()
    app_id = request.match_info.get("id", "").strip()
    try:
        entry = _entry(app_id)
        if entry is None:
            return _unknown(app_id)
        report = await asyncio.to_thread(installer.verify, entry)
    except Exception as exc:  # noqa: BLE001 - mapped to a status by _error
        return _error(exc)
    return web.json_response({"success": True, **report})


async def handle_catalogue_rollback(request: web.Request) -> web.Response:
    """POST /api/catalogue/{id}/rollback — restore the recorded previous version."""
    if not _has_capability():
        return _forbidden()
    app_id = request.match_info.get("id", "").strip()
    try:
        entry = _entry(app_id)
        if entry is None:
            return _unknown(app_id)
        result = await asyncio.to_thread(installer.rollback, entry)
    except Exception as exc:  # noqa: BLE001 - mapped to a status by _error
        return _error(exc)
    return web.json_response({"success": True, **result})


async def handle_catalogue_delete(request: web.Request) -> web.Response:
    """DELETE /api/catalogue/{id} — refused with a reason; removal is A03/C06."""
    if not _has_capability():
        return _forbidden()
    app_id = request.match_info.get("id", "").strip()
    try:
        entry = _entry(app_id)
        if entry is None:
            return _unknown(app_id)
        refusal = installer.refuse_removal(entry)
    except AppCatalogueError as exc:
        return _error(exc)
    return web.json_response(
        {
            "success": False,
            "status": "not-implemented",
            **refusal,
        },
        status=501,
    )


def register_catalogue_routes(app: web.Application) -> None:
    """Register the reviewed application catalogue endpoints."""
    app.router.add_get("/api/catalogue", handle_catalogue)
    app.router.add_get("/api/catalogue/{id}", handle_catalogue_entry)
    app.router.add_post("/api/catalogue/{id}/install", handle_catalogue_install)
    app.router.add_post("/api/catalogue/{id}/verify", handle_catalogue_verify)
    app.router.add_post("/api/catalogue/{id}/rollback", handle_catalogue_rollback)
    app.router.add_delete("/api/catalogue/{id}", handle_catalogue_delete)
    log.info("Registered reviewed application catalogue API routes")

