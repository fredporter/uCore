"""Enable/disable a skill: default-on, persisted, gated, refused when off (A06)."""

from __future__ import annotations

import json

import pytest
from aiohttp.test_utils import make_mocked_request

from app.api.skills import handle_disable_skill
from app.core.settings import settings
from app.services import identity
from app.skills import registry, state


@pytest.fixture()
def skill_home(tmp_path, monkeypatch):
    """Point skill state at a tmp UDOS_HOME; the path is resolved per call."""
    home = tmp_path / "udos_home"
    monkeypatch.setattr(settings, "udos_home", home)
    return home


def test_default_enabled_and_persist_reload_in_tmp_home(skill_home):
    assert state.is_skill_enabled("summarise_excerpt") is True

    state.set_skill_enabled("summarise_excerpt", False)

    assert state.is_skill_enabled("summarise_excerpt") is False
    # A fresh read (reload) sees the persisted record; other keys survive.
    state.update_skill_state("summarise_excerpt", {"last_run": "2026-12-10"})
    assert state.read_state()["summarise_excerpt"]["last_run"] == "2026-12-10"
    assert state.skill_enabled_map()["summarise_excerpt"] is False
    # Atomic write: the file is whole JSON, no temp litter left behind.
    on_disk = json.loads((skill_home / "skill-state.json").read_text(encoding="utf-8"))
    assert on_disk["_skills_enabled"]["summarise_excerpt"]["enabled"] is False
    assert not list(skill_home.glob(".skill-state.json.*.tmp"))


@pytest.mark.asyncio
async def test_disabled_skill_refused_by_registry_before_confirmation(skill_home):
    state.set_skill_enabled("hello-world", False)

    result = await registry.run_skill_by_id("hello-world")

    assert result["success"] is False
    assert result["enabled"] is False
    # Listing still shows the skill, with enabled: false (D7).
    listed = {skill["id"]: skill for skill in registry.list_skills()}
    assert listed["hello-world"]["enabled"] is False


@pytest.mark.asyncio
async def test_declared_defaults_are_applied_in_run_path(skill_home):
    result = await registry.run_skill_by_id("hello-world")

    assert result["success"] is True
    assert result["message"] == "Hello, World!"

    explicit = await registry.run_skill_by_id("hello-world", name="Continue")
    assert explicit["message"] == "Hello, Continue!"


def _toggle_request(skill_id: str, headers=None):
    return make_mocked_request(
        "POST",
        f"/api/skills/{skill_id}/disable",
        match_info={"skill_id": skill_id},
        headers=headers or {},
    )


@pytest.mark.asyncio
async def test_non_admin_toggle_is_403(skill_home, monkeypatch):
    monkeypatch.setattr(identity, "has_publishing_capability", lambda name: False)

    response = await handle_disable_skill(_toggle_request("hello-world"))

    assert response.status == 403
    assert "administrator" in json.loads(response.text)["error"]
    assert state.is_skill_enabled("hello-world") is True


@pytest.mark.asyncio
async def test_core_skill_disable_is_409_with_uninstall_effects(skill_home, monkeypatch):
    monkeypatch.setattr(identity, "has_publishing_capability", lambda name: True)

    response = await handle_disable_skill(_toggle_request("backup"))

    payload = json.loads(response.text)
    assert response.status == 409
    assert payload["optional"] is False
    assert "A03/C06" in payload["uninstall_effects"]
    assert state.is_skill_enabled("backup") is True


@pytest.mark.asyncio
async def test_guest_cannot_toggle_even_with_confirmation(skill_home, monkeypatch):
    monkeypatch.setattr(identity, "has_publishing_capability", lambda name: False)

    response = await handle_disable_skill(
        _toggle_request("hello-world", headers={"X-User-Confirm": "true"})
    )

    assert response.status == 403

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

from app.api import skills as skills_api
from app.api.skills import (
    handle_enable_skill,
    handle_list_skills,
    handle_run_skill,
)


class EnableDisableAPITest(AioHTTPTestCase):
    async def get_application(self):
        app = web.Application()
        app.router.add_get("/api/skills", handle_list_skills)
        app.router.add_post("/api/skills/{skill_id}/run", handle_run_skill)
        app.router.add_post("/api/skills/{skill_id}/enable", handle_enable_skill)
        app.router.add_post("/api/skills/{skill_id}/disable", handle_disable_skill)
        return app

    async def test_disable_then_run_refused_then_enable_runs(self):
        original = skills_api._has_toggle_capability
        skills_api._has_toggle_capability = lambda: True
        try:
            resp = await self.client.post("/api/skills/hello-world/disable")
            assert resp.status == 200
            assert (await resp.json())["enabled"] is False

            listed = await (await self.client.get("/api/skills")).json()
            hello = next(s for s in listed["skills"] if s["id"] == "hello-world")
            assert hello["enabled"] is False

            run = await self.client.post("/api/skills/hello-world/run", json={})
            assert run.status == 200
            payload = await run.json()
            assert payload["success"] is False
            assert payload["enabled"] is False

            resp = await self.client.post("/api/skills/hello-world/enable")
            assert resp.status == 200
            run = await self.client.post("/api/skills/hello-world/run", json={})
            assert (await run.json())["success"] is True
        finally:
            skills_api._has_toggle_capability = original

    async def test_unknown_skill_toggle_is_404(self):
        original = skills_api._has_toggle_capability
        skills_api._has_toggle_capability = lambda: True
        try:
            resp = await self.client.post("/api/skills/nope-skill/disable")
            assert resp.status == 404
        finally:
            skills_api._has_toggle_capability = original
