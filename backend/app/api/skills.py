"""Skills API — execute governed internal uDos capabilities.

POST /api/skills/{skill_id}/run — execute a skill by ID
POST /api/skills/run — run a skill by directory path
"""
from __future__ import annotations

import logging

from aiohttp import web

from app.core.settings import settings
from app.services.execution_authority import (
    GUEST_ROLES,
    active_identity,
    active_profile,
    build_context,
    is_guest_role,
)
from app.services.health import get_health_summary
from app.skills.registry import SERVER_RUN_FIELDS, get_skill, run_skill_by_id
from app.skills.state import read_state

log = logging.getLogger("ucore.skills")

#: Gate for enable/disable toggles, mirroring the catalogue API (A06 D3).
SKILL_TOGGLE_CAPABILITY = "manage_applications"
SKILL_TOGGLE_FORBIDDEN = (
    "Enabling or disabling skills requires an administrator profile."
)

async def handle_run_skill(request: web.Request) -> web.Response:
    """POST /api/skills/{skill_id}/run — execute a skill by ID.

    Body (optional): { "args": [...], "env": {...}, "timeout": 60 }
    Returns: { "stdout": "...", "stderr": "...", "exit_code": 0 }
    """
    skill_id = request.match_info.get("skill_id", "")
    return await _run_skill_by_id(skill_id, request)


async def handle_run_named_skill(request: web.Request) -> web.Response:
    """POST /api/skills/run — run a skill by path/name.

    Body: { "skill": "skill-name", "args": [...], "timeout": 60 }
    """
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)

    skill_name = body.get("skill", "") if isinstance(body, dict) else ""
    skill_name = skill_name.strip() if isinstance(skill_name, str) else ""
    if not skill_name:
        return web.json_response({"error": "skill name is required"}, status=400)

    return await _run_skill_by_id(skill_name, request, body)


async def _run_skill_by_id(
    skill_id: str, request: web.Request, body: dict | None = None,
) -> web.Response:
    """Internal: find and execute a skill (tries Python registry first)."""
    if body is None:
        try:
            body = await request.json() if request.body_exists else {}
        except Exception:
            body = {}

    if not isinstance(body, dict):
        return web.json_response({"error": "Expected an object"}, status=400)

    identity = active_identity()
    if not identity.get("authenticated", True):
        return web.json_response(
            {"error": "Authenticate a local profile to run skills"},
            status=403,
        )
    owner, role = active_profile(identity)
    context = build_context(lane="skills", surface="skill-run", owner=owner, role=role)

    # Try Python skill registry first (for builtin skills)
    skill = get_skill(skill_id)
    if skill:
        # Merge params dict with top-level body keys (for flexibility)
        kwargs = body.get("params", {})
        if isinstance(kwargs, dict):
            for k, v in body.items():
                if k != "params":
                    kwargs.setdefault(k, v)
        else:
            kwargs = body
        if SERVER_RUN_FIELDS.intersection(kwargs):
            return web.json_response({"error": "Skill parameters include a server-owned field"}, status=400)
        # Enforce confirmation for skills that require explicit user approval
        requires_confirm = getattr(skill.meta, "requires_confirmation", False) or skill.meta.category in ("mutating", "destructive", "write")
        # Confirmation can be provided via JSON body {"confirm": true} or header X-User-Confirm: true
        confirmed = False
        if (isinstance(body, dict) and body.get("confirm") is True) or request.headers.get("X-User-Confirm", "").lower() == "true":
            confirmed = True

        if requires_confirm and is_guest_role(role):
            return web.json_response(
                {
                    "error": "Guest profiles cannot authorise mutating skills",
                    "skill_id": skill_id,
                    "requires_confirmation": True,
                },
                status=403,
            )

        if requires_confirm and not confirmed:
            return web.json_response({
                "error": "Skill requires explicit confirmation. Re-submit with {\"confirm\": true} in the body or header 'X-User-Confirm: true'.",
                "skill_id": skill_id,
                "requires_confirmation": True,
            }, status=403)

        result = await run_skill_by_id(
            skill_id,
            execution_authorized=confirmed,
            context=context,
            **kwargs,
        )
        # Broadcast completion to SSE subscribers
        try:
            from app.api.render_api import publish_event
            from app.services.render import render_markdown
            payload = result if isinstance(result, dict) else {"result": str(result)}
            payload["skill"] = skill_id
            publish_event("skill_complete", {**payload, "rendered": render_markdown(payload)})
        except Exception:
            pass
        payload = result if isinstance(result, dict) else {"result": str(result)}
        payload.setdefault("runtime", settings.runtime_context(user_profile_uid=owner))
        return web.json_response(payload)

    return web.json_response({"error": f"Skill '{skill_id}' not found"}, status=404)


async def handle_list_skills(request: web.Request) -> web.Response:
    """GET /api/skills — list all available skills."""
    from app.skills.registry import list_skills as ls
    skills = ls()
    # Sort by category priority, then by name
    skills.sort(key=lambda s: (s.get("category_priority", 7), s.get("name", "")))
    return web.json_response({
        "skills": skills,
        "count": len(skills),
        "runtime": settings.runtime_context(),
    })


async def handle_skill_source(request: web.Request) -> web.Response:
    """GET /api/skills/{skill_id}/source — return skill source code for editor viewing."""
    skill_id = request.match_info.get("skill_id", "")

    # Try Python registry (builtin skills are .py files)
    skill = get_skill(skill_id)
    if skill:
        try:
            import inspect
            source = inspect.getsource(type(skill))
            return web.json_response({
                "skill_id": skill_id,
                "source": source,
                "language": "python",
                "filename": f"{skill_id}.py",
            })
        except (OSError, TypeError):
            pass

    return web.json_response({"error": f"Skill '{skill_id}' not found"}, status=404)


async def handle_skill_state(request: web.Request) -> web.Response:
    """GET /api/skills/state — return persisted skill run state."""
    try:
        state = read_state()
        return web.json_response({"state": state})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_health(request: web.Request) -> web.Response:
    try:
        summary = get_health_summary()
        return web.json_response({"health": summary})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_skill_usage(_request: web.Request) -> web.Response:
    """Report observed local runs, keeping developer-lane usage separate."""
    from app.skills.usage import report

    return web.json_response({"days": 30, "skills": report()})


def _has_toggle_capability() -> bool:
    """Read the capability lazily so profile switches and tests take effect."""
    from app.services.identity import has_publishing_capability

    return has_publishing_capability(SKILL_TOGGLE_CAPABILITY)


async def _set_skill_enabled(request: web.Request, enabled: bool) -> web.Response:
    """POST /api/skills/{skill_id}/enable|disable — install-wide toggle (D3).

    Reads stay open; the toggle itself needs ``manage_applications`` exactly
    like the app catalogue's mutating routes. A non-optional (core) skill
    refuses with 409 and names its ``uninstall_effects``; a write failure is
    surfaced, never swallowed.
    """
    if not _has_toggle_capability():
        return web.json_response({"error": SKILL_TOGGLE_FORBIDDEN}, status=403)

    skill_id = request.match_info.get("skill_id", "").strip()
    skill = get_skill(skill_id)
    if skill is None:
        return web.json_response(
            {"error": f"Skill '{skill_id}' not found"}, status=404
        )

    from app.skills.state import set_skill_enabled

    catalogue = getattr(skill, "_catalogue_entry", {}) or {}
    optional = bool(catalogue.get("optional", getattr(skill.meta, "optional", True)))
    if not enabled and not optional:
        from app.skills.registry import _manifest_fields

        return web.json_response(
            {
                "error": (
                    f"Skill '{skill_id}' is a core skill and cannot be disabled"
                ),
                "skill_id": skill_id,
                "enabled": True,
                "optional": False,
                "uninstall_effects": _manifest_fields(skill, catalogue)[
                    "uninstall_effects"
                ],
            },
            status=409,
        )

    try:
        record = set_skill_enabled(skill_id, enabled)
    except OSError as exc:
        log.error("Skill toggle could not be persisted: %s", exc)
        return web.json_response(
            {"error": f"Could not persist the skill toggle: {exc}"}, status=500
        )
    return web.json_response(
        {
            "success": True,
            "skill_id": skill_id,
            "enabled": bool(record.get("enabled", enabled)),
            "optional": optional,
        }
    )


async def handle_enable_skill(request: web.Request) -> web.Response:
    """POST /api/skills/{skill_id}/enable — re-enable a disabled skill."""
    return await _set_skill_enabled(request, True)


async def handle_disable_skill(request: web.Request) -> web.Response:
    """POST /api/skills/{skill_id}/disable — hide an optional skill from runs."""
    return await _set_skill_enabled(request, False)
