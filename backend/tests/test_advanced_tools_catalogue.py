"""K13 advanced-tools catalogue: labels, gating and honest ceilings."""
from __future__ import annotations

import pytest

from app.services.advanced_tools_catalogue import (
    RECIPE_DESTINATIONS,
    build_catalogue,
    skill_rows,
)
from app.services.human_roles import capabilities_for

WIZARD = capabilities_for("wizard")
KNIGHT = capabilities_for("knight")


def _skill(**overrides):
    row = {
        "id": "summarise_excerpt",
        "name": "Summarise excerpt",
        "description": "Summarise text.",
        "category": "assist",
        "owner": "uCore",
        "lane": "assist",
        "risk": "read",
        "version": "1.0.0",
        "provenance": "builtin",
        "review_status": "reviewed",
        "enabled": True,
        "output_kind": "result",
    }
    row.update(overrides)
    return row


def _by_id(payload, entry_id):
    return next(row for row in payload["entries"] if row["id"] == entry_id)


def _app(entry_id, **overrides):
    row = {
        "id": entry_id,
        "name": entry_id,
        "type": "application",
        "owner": "uCore",
        "description": "Entry.",
        "licence": "MIT",
        "review_status": "reviewed",
        "state": "provided-by-host",
    }
    row.update(overrides)
    return row


def test_every_row_carries_explicit_capability_effect_and_status():
    payload = build_catalogue(
        skills=[_skill()], applications=[_app("ollama")], capabilities=WIZARD
    )
    assert payload["schema"] == "ucore.advanced-tools/1"
    for row in payload["entries"]:
        assert row["id"] and row["kind"] and row["title"], row
        assert row["capability"], row
        assert row["effect"] in ("read", "write", "destructive", "none"), row
        assert row["status"] in (
            "runnable", "disabled", "unqualified", "preview",
            "reference", "unsupported", "retired",
        ), row
        assert row["owner"], row
    assert payload["counts"]["total"] == len(payload["entries"])


def test_enabled_skill_runnable_disabled_skill_disabled():
    payload = build_catalogue(
        skills=[_skill(), _skill(id="prose_edit", name="Prose edit", enabled=False)],
        capabilities=KNIGHT,
    )
    assert _by_id(payload, "skill:summarise_excerpt")["status"] == "runnable"
    disabled = _by_id(payload, "skill:prose_edit")
    assert disabled["status"] == "disabled"
    assert "retained" in disabled["detail"]


def test_developer_lane_skills_are_not_catalogued():
    assert skill_rows([_skill(id="git_maintenance", lane="developer", risk="write")]) == []
    payload = build_catalogue(skills=[_skill(id="git_maintenance", lane="developer")], capabilities=WIZARD)
    assert all(r["id"] != "skill:git_maintenance" for r in payload["entries"])


def test_draft_output_skill_is_preview_not_runnable():
    rows = skill_rows([_skill(output_kind="draft")])
    assert rows[0]["status"] == "preview"
    assert "not-run" in rows[0]["detail"]


def test_mutating_skill_effect_requires_confirmation_wording():
    rows = skill_rows([_skill(category="workflow", risk="write")])
    assert rows[0]["effect"] == "write"
    assert "confirmation" in rows[0]["detail"]


def test_unqualified_application_is_never_installable():
    payload = build_catalogue(
        applications=[_app("ucore-google", review_status="discovered-unqualified", state="available")],
        capabilities=WIZARD,
    )
    row = _by_id(payload, "app:ucore-google")
    assert row["status"] == "unqualified"
    assert "no install action" in row["detail"]
    assert row["capability"] == "manage_applications"


def test_provided_by_host_application_is_runnable_reference():
    payload = build_catalogue(applications=[_app("ollama")], capabilities=WIZARD)
    row = _by_id(payload, "app:ollama")
    assert row["status"] == "runnable"
    assert "second copy" in row["detail"]


def test_skill_type_catalogue_entries_are_not_applications():
    payload = build_catalogue(applications=[{"id": "skill-x", "type": "skill", "name": "X"}], capabilities=WIZARD)
    assert all(r["id"] != "app:skill-x" for r in payload["entries"])


def test_recipes_point_at_working_surfaces_never_sample_state():
    payload = build_catalogue(capabilities=KNIGHT)
    recipes = {r["id"]: r for r in payload["entries"] if r["kind"] == "recipe"}
    assert len(recipes) == len(RECIPE_DESTINATIONS) == 10
    for recipe_id, destination in RECIPE_DESTINATIONS.items():
        row = recipes[f"recipe:{recipe_id}"]
        assert row["destination"] == destination
        assert row["status"] in ("preview", "reference")
    assert recipes["recipe:terminal-ansi"]["destination"] == "/ucode?tab=terminal"
    assert recipes["recipe:task-list"]["destination"] == "/workflow?tab=tasks"
    assert recipes["recipe:story-form"]["destination"] == "/setup"


def test_retired_execution_stays_retired_with_external_owner():
    payload = build_catalogue(capabilities=WIZARD)
    row = _by_id(payload, "workflow:retired-execution")
    assert row["status"] == "retired"
    assert row["destination"] is None
    assert row["owner"] == "External development"
    assert "410" in row["detail"]
    assert payload["counts"]["retired"] == 1
    assert not any(r["status"] == "runnable" and "execution" in r["id"] for r in payload["entries"])


def test_read_only_inspection_is_reference_not_runnable():
    payload = build_catalogue(capabilities=WIZARD)
    row = _by_id(payload, "workflow:developer-inspection")
    assert row["status"] == "reference"
    assert row["effect"] == "read"
    assert row["destination"] is None


def test_google_studio_entries_are_honestly_unsupported():
    payload = build_catalogue(capabilities=WIZARD)
    for entry_id in ("workflow:google-studio-grounding", "workflow:google-studio-code"):
        row = _by_id(payload, entry_id)
        assert row["status"] == "unsupported", entry_id
        assert "no backend route" in row["detail"]
        assert row["capability"] == "direct_google"
    assert payload["counts"]["unsupported"] == 2


def test_google_workspace_requires_direct_google_capability():
    knight = build_catalogue(capabilities=KNIGHT)
    wizard = build_catalogue(capabilities=WIZARD)
    grow = "workflow:google-workspace"
    assert _by_id(knight, grow)["available"] is False
    assert _by_id(wizard, grow)["available"] is True
    assert _by_id(knight, grow)["capability"] == "direct_google"


def test_sonic_and_bitchat_are_normal_user_surfaces():
    payload = build_catalogue(capabilities=KNIGHT)
    for entry_id, destination in (("workflow:sonic-screwdriver", "/sonic"), ("workflow:bitchat", "/bitchat")):
        row = _by_id(payload, entry_id)
        assert row["capability"] == "authenticated-user", entry_id
        assert row["available"] is True, entry_id
        assert row["destination"] == destination
        assert "advanced-gated" in row["detail"]


def test_capability_labels_track_the_k09_matrix():
    knight = build_catalogue(applications=[_app("ollama")], capabilities=KNIGHT)
    sorcerer = build_catalogue(capabilities=capabilities_for("sorcerer"))
    apps_knight = [r for r in knight["entries"] if r["kind"] == "application"]
    assert all(r["available"] is False for r in apps_knight)
    grow = "workflow:google-workspace"
    assert _by_id(sorcerer, grow)["available"] is True
    assert _by_id(knight, grow)["available"] is False


def test_live_registry_projects_without_inventing_runnable():
    from app.services.app_catalogue.manifest import catalogue_path, load_catalogue
    from app.skills.registry import list_skills

    skills = [s for s in list_skills() if s.get("lane") != "developer"]
    catalogue = load_catalogue(catalogue_path())
    unqualified = {
        e["id"] for e in catalogue["entries"]
        if e.get("type") == "application" and e.get("review_status") == "discovered-unqualified"
    }
    payload = build_catalogue(skills=skills, applications=[], capabilities=KNIGHT)
    skill_ids = {r["id"].split(":", 1)[1] for r in payload["entries"] if r["kind"] == "skill"}
    assert skill_ids == {s["id"] for s in skills}
    assert not skill_ids & {"git_maintenance", "lint_fix"}
    assert {
        r["id"].split(":", 1)[1]: r["destination"]
        for r in payload["entries"] if r["kind"] == "recipe"
    } == RECIPE_DESTINATIONS
    # Live catalogue apps (resolver not consulted here) stay unqualified.
    live = build_catalogue(applications=catalogue["entries"], capabilities=WIZARD)
    for entry_id in unqualified:
        assert _by_id(live, f"app:{entry_id}")["status"] == "unqualified"


@pytest.mark.asyncio
async def test_advanced_tools_api_requires_authenticated_non_guest(monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    from app.api import advanced_tools_api as api

    def _identity(role="knight", authenticated=True, profile_id="default"):
        return {
            "authenticated": authenticated,
            "active_profile_id": profile_id,
            "active_profile": {"role": role} if profile_id else None,
            "human_roles": capabilities_for(role),
        }

    async def _get(identity):
        """Read status+body inside the client context (body stream dies on close)."""
        monkeypatch.setattr("app.services.identity.get_full_identity", lambda: identity)
        app = web.Application()
        api.register_advanced_tools_routes(app)
        async with TestClient(TestServer(app)) as client:
            resp = await client.get("/api/advanced-tools")
            return resp.status, (await resp.json() if resp.status == 200 else {})

    status, body = await _get(_identity(role="wizard"))
    assert status == 200
    assert body["schema"] == "ucore.advanced-tools/1"
    assert body["counts"]["retired"] == 1
    assert any(r["id"] == "workflow:retired-execution" and r["status"] == "retired" for r in body["entries"])
    assert (await _get(_identity(role="guest")))[0] == 403
    assert (await _get(_identity(authenticated=False, profile_id="")))[0] == 403
