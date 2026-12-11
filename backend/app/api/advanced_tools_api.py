"""Advanced tools / Wizard workspace catalogue API (K13, S2).

``GET /api/advanced-tools`` -- one read-only projection of the reviewed
Google, engineering and surface-recipe workflows plus the A06 skills
and the reviewed app catalogue, each labelled with capability, effect
and status by :mod:`app.services.advanced_tools_catalogue`.

Reads require an authenticated non-guest profile (the same gate shape
as the K10 curation API); the per-row ``available`` flag additionally
requires the row's K09 capability, so a Knight sees the labels without
being offered an action the server would refuse. There are no writes:
opening a row means/to its owning surface, which keeps its own gates.
Retired arbitrary development execution is listed as ``retired`` and
is never made runnable here.
"""
from __future__ import annotations

import logging
from typing import Any

from aiohttp import web

from app.services.advanced_tools_catalogue import build_catalogue

log = logging.getLogger("ucore.api.advanced_tools")

FORBIDDEN = "Your active profile does not have this capability."


def _require_authenticated() -> dict[str, Any]:
    """Authenticated non-guest gate reusing today's predicates (K10 D4 shape)."""
    from app.services.identity import get_full_identity

    identity = get_full_identity()
    profile = identity.get("active_profile") or {}
    role = str(profile.get("role") or "").strip().casefold()
    if (
        not identity.get("authenticated")
        or not str(identity.get("active_profile_id") or "").strip()
        or role in ("", "guest")
    ):
        raise web.HTTPForbidden(text=FORBIDDEN)
    return identity


def _inventories() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Live skill registry + resolver-described catalogue applications."""
    from app.services.app_catalogue import resolver
    from app.services.app_catalogue.manifest import catalogue_path, load_catalogue
    from app.skills.registry import list_skills

    skills = list_skills()
    catalogue = load_catalogue(catalogue_path())
    applications: list[dict[str, Any]] = []
    for entry in catalogue.get("entries") or []:
        if entry.get("type") != "application":
            continue
        described = dict(entry)
        try:
            described.update(resolver.evaluate(entry))
        except Exception:  # noqa: BLE001 - a failed probe must not hide the entry
            log.warning("Catalogue resolver failed for %s", entry.get("id"), exc_info=True)
            described.setdefault("state", "")
        applications.append(described)
    return skills, applications


async def handle_get_advanced_tools(request: web.Request) -> web.Response:
    """GET /api/advanced-tools -- labelled catalogue projection (read-only)."""
    identity = _require_authenticated()
    caps = identity.get("human_roles") or {}
    try:
        skills, applications = _inventories()
    except Exception:  # noqa: BLE001 - a broken inventory must not hide the labels
        log.warning("Advanced tools inventory load failed; serving labels only", exc_info=True)
        skills, applications = [], []
    payload = build_catalogue(
        skills=skills, applications=applications, capabilities=caps
    )
    return web.json_response(payload)


def register_advanced_tools_routes(app: web.Application) -> None:
    """Register the Advanced tools catalogue endpoint (K13 pass 1)."""
    app.router.add_get("/api/advanced-tools", handle_get_advanced_tools)
    log.info("Registered advanced tools catalogue API routes")
