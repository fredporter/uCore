"""The macOS monitor route: loopback only, owner only, honest when unconfigured."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

MAC_REPO = Path(
    os.environ.get("UCORE_MAC_REPO", str(Path.home() / "Code" / "uCoreMac"))
).expanduser()

pytestmark = pytest.mark.skipif(
    not (MAC_REPO / "udos_mac" / "src" / "file_monitor_routes.py").is_file(),
    reason="uCoreMac checkout is not available",
)


def build_app(register_monitor, restrict_mac_routes):
    app = web.Application(middlewares=[restrict_mac_routes])
    register_monitor(app)
    return app


@pytest.fixture
def addon(tmp_path, monkeypatch):
    for name in [name for name in sys.modules if name.startswith("udos_mac")]:
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(str(MAC_REPO))
    roots = tmp_path / "roots"
    roots.mkdir()
    (roots / "note.txt").write_text("payload", encoding="utf-8")
    monkeypatch.setenv("UCORE_MAC_MONITOR_PROFILE", "profile-1")
    monkeypatch.setenv("UCORE_MAC_MONITOR_ROOTS", json.dumps({"Docs": str(roots)}))
    from udos_mac.src.file_monitor_routes import register_monitor
    from udos_mac.src.routes import restrict_mac_routes

    return register_monitor, restrict_mac_routes


async def test_reports_unconfigured_without_environment(monkeypatch):
    monkeypatch.delenv("UCORE_MAC_MONITOR_PROFILE", raising=False)
    monkeypatch.delenv("UCORE_MAC_MONITOR_ROOTS", raising=False)
    monkeypatch.syspath_prepend(str(MAC_REPO))
    from udos_mac.src.file_monitor_routes import register_monitor

    app = web.Application()
    register_monitor(app)
    async with TestClient(TestServer(app)) as client:
        response = await client.get("/api/mac/files/monitor")
        assert response.status == 200
        assert await response.json() == {"configured": False, "error": ""}


async def test_reports_observations_to_the_owning_profile(addon, monkeypatch):
    register_monitor, restrict_mac_routes = addon
    from app.api import connections_api

    monkeypatch.setattr(connections_api, "profile", lambda request, identity=None: "profile-1")
    app = build_app(register_monitor, restrict_mac_routes)
    async with TestClient(TestServer(app)) as client:
        response = await client.get("/api/mac/files/monitor")
        assert response.status == 200
        body = await response.json()
        assert body["configured"] is True
        assert body["folders"]["Docs"]["state"] in {"waiting", "observed"}


async def test_hides_another_profiles_observations(addon, monkeypatch):
    register_monitor, restrict_mac_routes = addon
    from app.api import connections_api

    monkeypatch.setattr(connections_api, "profile", lambda request, identity=None: "profile-2")
    app = build_app(register_monitor, restrict_mac_routes)
    async with TestClient(TestServer(app)) as client:
        response = await client.get("/api/mac/files/monitor")
        assert response.status == 404


async def test_rejects_a_foreign_origin(addon, monkeypatch):
    register_monitor, restrict_mac_routes = addon
    from app.api import connections_api

    monkeypatch.setattr(connections_api, "profile", lambda request, identity=None: "profile-1")
    app = build_app(register_monitor, restrict_mac_routes)
    async with TestClient(TestServer(app)) as client:
        response = await client.get(
            "/api/mac/files/monitor", headers={"Origin": "https://elsewhere.example"}
        )
        assert response.status == 403
