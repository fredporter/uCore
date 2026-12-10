"""Knowledge edition install REST API routes.

uCore installs a published edition; uCore-Publish compiles one. These routes
expose the installer contract in :mod:`app.knowledge.editions`: stage, verify,
activate and roll back an edition on an explicit destination.

They are registered from ``app.api.routes`` rather than ``app.knowledge.routes``,
so the documented knowledge route contract (``scripts/check_knowledge_route_contract.py``)
stays unchanged. Every mutating route requires the administrator-only
``manage_knowledge_canon`` capability; a canon destination additionally needs an
explicit ``allow_canon`` flag from that same caller.
"""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import web

from app.knowledge.editions import (
    EditionDestinationRefused,
    EditionManifestError,
    EditionRollbackUnavailable,
    EditionVerificationFailed,
    activate,
    rollback,
    stage,
    status,
    verify,
)

log = logging.getLogger("ucore.api.knowledge_editions")

CAPABILITY = "manage_knowledge_canon"
FORBIDDEN = "Managing installed knowledge editions requires an administrator profile."


def _has_capability() -> bool:
    """Read the capability lazily so profile switches and tests take effect."""
    from app.services.identity import get_full_identity

    capabilities = get_full_identity().get("publishing_capabilities") or {}
    return bool(capabilities.get(CAPABILITY))


def _forbidden() -> web.Response:
    return web.json_response({"error": FORBIDDEN}, status=403)


async def _body(request: web.Request) -> dict[str, Any] | None:
    try:
        payload = await request.json()
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _required_text(body: dict[str, Any], key: str) -> str:
    return str(body.get(key) or "").strip()


def _error(exc: Exception) -> web.Response:
    if isinstance(exc, EditionDestinationRefused):
        return web.json_response({"error": str(exc)}, status=403)
    if isinstance(exc, (EditionVerificationFailed, EditionRollbackUnavailable)):
        return web.json_response({"error": str(exc)}, status=409)
    return web.json_response({"error": str(exc)}, status=400)


async def handle_edition_stage(request: web.Request) -> web.Response:
    """POST /api/knowledge/editions/stage — copy a verified payload into staging."""
    if not _has_capability():
        return _forbidden()
    body = await _body(request)
    if body is None:
        return web.json_response({"error": "Expected a JSON object body."}, status=400)

    manifest_path = _required_text(body, "manifest_path")
    payload_root = _required_text(body, "payload_root")
    if not manifest_path or not payload_root:
        return web.json_response(
            {"error": "'manifest_path' and 'payload_root' are required."}, status=400
        )

    staging_root = _required_text(body, "staging_root") or None
    try:
        staged = stage(
            manifest_path,
            payload_root,
            staging_root,
            release=bool(body.get("release", True)),
        )
    except (EditionManifestError, EditionVerificationFailed, EditionDestinationRefused, OSError) as exc:
        return _error(exc)
    return web.json_response({"success": True, "staged": staged}, status=201)


async def handle_edition_verify(request: web.Request) -> web.Response:
    """POST /api/knowledge/editions/verify — re-hash a staged edition."""
    if not _has_capability():
        return _forbidden()
    body = await _body(request)
    if body is None:
        return web.json_response({"error": "Expected a JSON object body."}, status=400)

    staging_root = _required_text(body, "staging_root")
    if not staging_root:
        return web.json_response({"error": "'staging_root' is required."}, status=400)

    try:
        verified = verify(staging_root)
    except (EditionVerificationFailed, OSError) as exc:
        return _error(exc)
    return web.json_response({"success": True, "verified": verified})


async def handle_edition_activate(request: web.Request) -> web.Response:
    """POST /api/knowledge/editions/activate — switch a destination to a staged edition."""
    if not _has_capability():
        return _forbidden()
    body = await _body(request)
    if body is None:
        return web.json_response({"error": "Expected a JSON object body."}, status=400)

    destination = _required_text(body, "destination")
    if not destination:
        return web.json_response({"error": "'destination' is required."}, status=400)

    staging_root = _required_text(body, "staging_root")
    if not staging_root:
        return web.json_response({"error": "'staging_root' is required."}, status=400)

    try:
        result = activate(staging_root, destination, allow_canon=bool(body.get("allow_canon", False)))
    except (EditionVerificationFailed, EditionDestinationRefused, OSError) as exc:
        return _error(exc)
    return web.json_response({"success": True, **result})


async def handle_edition_rollback(request: web.Request) -> web.Response:
    """POST /api/knowledge/editions/rollback — restore the recorded previous edition."""
    if not _has_capability():
        return _forbidden()
    body = await _body(request)
    if body is None:
        return web.json_response({"error": "Expected a JSON object body."}, status=400)

    destination = _required_text(body, "destination")
    if not destination:
        return web.json_response({"error": "'destination' is required."}, status=400)

    try:
        result = rollback(destination, allow_canon=bool(body.get("allow_canon", False)))
    except (EditionRollbackUnavailable, EditionDestinationRefused, OSError) as exc:
        return _error(exc)
    return web.json_response({"success": True, **result})


async def handle_edition_status(request: web.Request) -> web.Response:
    """GET /api/knowledge/editions/status?destination=... — active edition report."""
    destination = request.query.get("destination", "").strip()
    if not destination:
        return web.json_response({"error": "Query parameter 'destination' is required."}, status=400)
    try:
        report = status(destination)
    except OSError as exc:
        return _error(exc)
    return web.json_response(report)


def register_knowledge_edition_routes(app: web.Application) -> None:
    """Register Knowledge Edition install endpoints."""
    app.router.add_post("/api/knowledge/editions/stage", handle_edition_stage)
    app.router.add_post("/api/knowledge/editions/verify", handle_edition_verify)
    app.router.add_post("/api/knowledge/editions/activate", handle_edition_activate)
    app.router.add_post("/api/knowledge/editions/rollback", handle_edition_rollback)
    app.router.add_get("/api/knowledge/editions/status", handle_edition_status)
    log.info("Registered Knowledge Edition API routes")
