"""Identity API — uDos Identity System endpoints.

Spec: UDN-IDENTITY-API-001
"""
from __future__ import annotations

from aiohttp import web

from app.services.human_roles import canonical_role, is_wizard
from app.services.identity import (
    ensure_identity,
    get_full_identity,
    load_identity,
    login,
    logout,
    record_role_audit,
    save_identity,
    switch_profile,
    update_profile,
)
from app.services.identity_migration import (
    apply_migration,
    preview_migration,
    rollback_migration,
)


async def handle_get_identity(request: web.Request) -> web.Response:
    """GET /api/identity — Return full identity info."""
    identity = get_full_identity()
    resp = web.json_response(identity)
    # Identity headers for downstream routing
    resp.headers["X-Udos-User"] = identity.get("user_id", "")
    resp.headers["X-Udos-Install"] = identity.get("install_id", "")
    resp.headers["X-Udos-Session"] = identity.get("session_id", "")
    resp.headers["X-Udos-Profile"] = identity.get("active_profile_id", "")
    return resp


async def handle_init_identity(request: web.Request) -> web.Response:
    """POST /api/identity/init — Initialize or re-initialize identity."""
    body = await request.json() if request.can_read_body else {}
    identity = load_identity()

    if identity.is_valid() and not body.get("force"):
        return web.json_response({
            "success": True,
            "message": "Identity already exists",
            "identity": identity.to_dict(),
        })

    ensure_identity()
    identity = load_identity()
    return web.json_response({
        "success": True,
        "message": "Identity initialized",
        "identity": identity.to_dict(),
    })


async def handle_set_codeword(request: web.Request) -> web.Response:
    """POST /api/identity/codeword — Set a friendly codeword for this device."""
    body = await request.json() if request.can_read_body else {}
    codeword = (body.get("codeword") or "").strip()
    if not codeword:
        return web.json_response({"success": False, "error": "codeword is required"}, status=400)

    identity = load_identity()
    identity.codeword = codeword
    save_identity(identity)

    return web.json_response({"success": True, "codeword": codeword})


async def handle_switch_profile(request: web.Request) -> web.Response:
    """POST /api/identity/switch — Switch to another local profile.

    K09 S2: target must exist (switching never creates a profile). Host-
    trusted local switching is retained; an unauthenticated caller may not
    switch, and unknown profiles are refused without side effects.
    """
    body = await request.json() if request.can_read_body else {}
    profile_id = (body.get("profile_id") or body.get("profileId") or "").strip()
    if not profile_id:
        return web.json_response({"success": False, "error": "profile_id is required"}, status=400)

    current = get_full_identity()
    if not current.get("authenticated"):
        raise web.HTTPForbidden(text="Authenticate a local profile to switch profiles")
    try:
        updated = switch_profile(profile_id)
    except ValueError as exc:
        return web.json_response({"success": False, "error": str(exc)}, status=404)
    return web.json_response({"success": True, "identity": updated})


async def handle_logout(request: web.Request) -> web.Response:
    """POST /api/identity/logout — Clear session to enter unauthenticated state."""
    updated = logout()
    return web.json_response({"success": True, "identity": updated})


async def handle_login(request: web.Request) -> web.Response:
    """POST /api/identity/login — Log in to specified profile (must exist)."""
    body = await request.json() if request.can_read_body else {}
    profile_id = (body.get("profile_id") or body.get("profileId") or "default").strip()
    try:
        updated = login(profile_id)
    except ValueError as exc:
        return web.json_response({"success": False, "error": str(exc)}, status=404)
    return web.json_response({"success": True, "identity": updated})


async def handle_update_profile(request: web.Request) -> web.Response:
    """POST /api/identity/profile — Create or update profile metadata."""
    body = await request.json() if request.can_read_body else {}
    profile_id = (body.get("profile_id") or body.get("profileId") or "").strip()
    if not profile_id:
        return web.json_response({"success": False, "error": "profile_id is required"}, status=400)
    name = body.get("name")
    role = body.get("role")
    if role is not None:
        identity = get_full_identity()
        active_role = str((identity.get("active_profile") or {}).get("role", ""))
        if not is_wizard(active_role, authenticated=bool(identity.get("authenticated"))):
            raise web.HTTPForbidden(text="Only a local administrator can change profile roles")
        if not isinstance(role, str) or not role.strip():
            raise web.HTTPBadRequest(text="Profile role must be a nonempty string")
        # Grant/revoke audit (K09 S3): record the transition before applying.
        target_before = next(
            (p for p in identity.get("profiles", []) if p.get("id") == profile_id), None
        )
        from_role = str((target_before or {}).get("role") or "knight")
        to_role = canonical_role(role)[0]
        if from_role != to_role:
            record_role_audit(
                profile_id,
                canonical_role(from_role)[0],
                to_role,
                actor=str(identity.get("active_profile_id") or "wizard"),
            )
    try:
        updated = update_profile(profile_id, name=name, role=role)
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from exc
    return web.json_response({"success": True, "identity": updated})


def _require_wizard_migration(request: web.Request) -> dict:
    identity = get_full_identity()
    active_role = str((identity.get("active_profile") or {}).get("role", ""))
    if not is_wizard(active_role, authenticated=bool(identity.get("authenticated"))):
        raise web.HTTPForbidden(text="Identity migration requires a local Wizard profile")
    return identity


async def handle_migration_preview(request: web.Request) -> web.Response:
    """GET /api/identity/migration/preview — zero-write crosswalk preview."""
    _require_wizard_migration(request)
    return web.json_response({"migration": preview_migration()})


async def handle_migration_apply(request: web.Request) -> web.Response:
    """POST /api/identity/migration/apply — Wizard-only, receipted."""
    _require_wizard_migration(request)
    return web.json_response({"migration": apply_migration()})


async def handle_migration_rollback(request: web.Request) -> web.Response:
    """POST /api/identity/migration/rollback — Wizard-only, byte-identical."""
    _require_wizard_migration(request)
    try:
        result = rollback_migration()
    except FileNotFoundError as exc:
        return web.json_response({"success": False, "error": str(exc)}, status=404)
    return web.json_response({"migration": result})


def register_identity_routes(app: web.Application) -> None:
    """Register identity API routes."""
    app.router.add_get("/api/identity", handle_get_identity)
    app.router.add_get("/api/identity/me", handle_get_identity)
    app.router.add_post("/api/identity/init", handle_init_identity)
    app.router.add_post("/api/identity/codeword", handle_set_codeword)
    app.router.add_post("/api/identity/switch", handle_switch_profile)
    app.router.add_post("/api/identity/logout", handle_logout)
    app.router.add_post("/api/identity/login", handle_login)
    app.router.add_post("/api/identity/profile", handle_update_profile)
    app.router.add_get("/api/identity/migration/preview", handle_migration_preview)
    app.router.add_post("/api/identity/migration/apply", handle_migration_apply)
    app.router.add_post("/api/identity/migration/rollback", handle_migration_rollback)
