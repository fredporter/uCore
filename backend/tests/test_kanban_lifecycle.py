"""Engineering Kanban routes: loopback + capability gates and auto-start opt-in."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app.snackbar.modules import engineering


def _identity(role: str, authenticated: bool = True):
    return {"authenticated": authenticated, "active_profile": {"id": "default", "role": role}}


@pytest.fixture(autouse=True)
def no_real_identity(monkeypatch):
    monkeypatch.setattr(engineering, "get_full_identity", lambda: _identity("wizard"))
    monkeypatch.setattr(engineering, "profile", lambda request, identity=None: None)


async def _client(monkeypatch, *, running=True):
    monkeypatch.setattr(
        engineering.kanban_control,
        "status",
        lambda: {"running": running, "url": engineering.kanban_control.BOARD_URL},
    )
    app = web.Application()
    engineering.register(app)
    app.router.add_get("/__whoami", lambda request: web.json_response({"remote": request.remote}))
    client = TestClient(TestServer(app, host="127.0.0.1"))
    await client.start_server()
    return client


@pytest.mark.asyncio
async def test_status_route_is_loopback_read_only(monkeypatch):
    client = await _client(monkeypatch, running=True)
    try:
        resp = await client.get("/api/engineering/kanban")
        assert resp.status == 200
        body = await resp.json()
        assert body["running"] is True
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_ensure_requires_system_admin(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(
        engineering.kanban_control,
        "ensure",
        lambda: calls.append("ensure") or {"success": True, "started": False},
    )
    client = await _client(monkeypatch)
    try:
        # Knight (no system_admin) with Advanced display on still cannot start.
        monkeypatch.setattr(engineering, "get_full_identity", lambda: _identity("knight"))
        resp = await client.post("/api/engineering/kanban/ensure")
        assert resp.status == 403
        assert calls == []

        monkeypatch.setattr(engineering, "get_full_identity", lambda: _identity("wizard"))
        resp = await client.post("/api/engineering/kanban/ensure")
        assert resp.status == 200
        assert calls == ["ensure"]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_open_validates_board_and_origin(monkeypatch):
    monkeypatch.setattr(
        engineering.kanban_control,
        "open_in_safari",
        lambda board: {"success": True, "running": True},
    )
    client = await _client(monkeypatch)
    try:
        resp = await client.post("/api/engineering/kanban/open/ucode", headers={"Origin": "http://127.0.0.1:5176"})
        assert resp.status == 200

        resp = await client.post("/api/engineering/kanban/open/bad_board%21", headers={"Origin": "http://127.0.0.1:5176"})
        assert resp.status in (400, 404)

        resp = await client.post("/api/engineering/kanban/open/ucode", headers={"Origin": "https://example.com"})
        assert resp.status == 403
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_auto_start_only_on_explicit_opt_in(monkeypatch):
    monkeypatch.setattr(
        engineering.kanban_control,
        "ensure",
        lambda: (_ for _ in ()).throw(AssertionError("ensure must not run without opt-in")),
    )
    app = web.Application()
    engineering.register(app)

    class _Prefs:
        def __init__(self, value):
            self.value = value

        def get_user_preferences(self):
            return {"kanbanAutoStart": self.value} if self.value is not None else {}

    import app.snackbar.modules.engineering as eng_mod

    monkeypatch.setattr("app.services.settings_manager.get_settings_manager", lambda: _Prefs(None))
    await eng_mod._maybe_auto_start(app)  # default off: no start, no error

    monkeypatch.setattr("app.services.settings_manager.get_settings_manager", lambda: _Prefs(False))
    await eng_mod._maybe_auto_start(app)

    started: list[str] = []
    monkeypatch.setattr(engineering.kanban_control, "ensure", lambda: started.append("x") or {"success": True})
    monkeypatch.setattr("app.services.settings_manager.get_settings_manager", lambda: _Prefs(True))
    await eng_mod._maybe_auto_start(app)
    assert started == ["x"]
    await asyncio.sleep(0)
    _ = SimpleNamespace  # keep import surface stable for linters
