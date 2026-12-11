"""K09 S2/S3: server-side enforcement bypass tests.

Knight/Sorcerer must be denied admin/cloud capabilities with no side
effects; header spoofing must never elevate; only a Wizard grants/revokes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app.api import identity_api
from app.identity import routes as identity_routes
from app.identity.wordpress_rbac import WordPressUserStore, get_current_user
from app.services import identity as identity_service
from app.services.connections.google_auth import require_direct_google
from app.services.human_roles import has_capability, publishing_capabilities_for


def _seed_install(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    monkeypatch.setattr(identity_service.settings, "data_dir", data_dir)
    monkeypatch.setattr(identity_service.settings, "udos_home", tmp_path)
    (data_dir / "identity.json").write_text(
        json.dumps(
            {
                "user_id": "UDOS-TEST",
                "install_id": "install-1",
                "active_profile_id": "default",
                "authenticated": True,
                "profiles": [
                    {"id": "default", "name": "Boss", "role": "wizard"},
                    {"id": "knight1", "name": "Knight One", "role": "knight"},
                    {"id": "sorc", "name": "Sorcerer One", "role": "sorcerer"},
                ],
            }
        ),
        encoding="utf-8",
    )
    return data_dir


def _app() -> web.Application:
    app = web.Application()
    identity_api.register_identity_routes(app)
    identity_routes.register_routes(app)
    return app


def _roles_on_disk(data_dir: Path) -> dict[str, str]:
    data = json.loads((data_dir / "identity.json").read_text(encoding="utf-8"))
    return {p["id"]: p["role"] for p in data["profiles"]}


@pytest.mark.asyncio
async def test_knight_denied_role_change_and_migration_no_side_effect(tmp_path, monkeypatch):
    data_dir = _seed_install(tmp_path, monkeypatch)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post("/api/identity/switch", json={"profile_id": "knight1"})
        assert resp.status == 200
        body = await resp.json()
        caps = body["identity"]["human_roles"]
        assert caps["publish_cloud"] is False
        assert caps["grant_revoke"] is False

        resp = await client.post(
            "/api/identity/profile",
            json={"profile_id": "knight1", "role": "wizard"},
        )
        assert resp.status == 403
        assert _roles_on_disk(data_dir)["knight1"] == "knight"

        resp = await client.get("/api/identity/migration/preview")
        assert resp.status == 403
        resp = await client.post("/api/identity/migration/apply", json={})
        assert resp.status == 403
        assert _roles_on_disk(data_dir)["knight1"] == "knight"


@pytest.mark.asyncio
async def test_sorcerer_denied_admin_caps_wizard_allowed(tmp_path, monkeypatch):
    data_dir = _seed_install(tmp_path, monkeypatch)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post("/api/identity/switch", json={"profile_id": "sorc"})
        assert resp.status == 200
        caps = (await resp.json())["identity"]["human_roles"]
        assert caps["publish_cloud"] is True
        assert caps["manage_knowledge_canon"] is False
        assert caps["grant_revoke"] is False

        resp = await client.post(
            "/api/identity/profile", json={"profile_id": "knight1", "role": "wizard"}
        )
        assert resp.status == 403
        assert _roles_on_disk(data_dir)["knight1"] == "knight"

        # Wizard: preview/apply/rollback all succeed.
        await client.post("/api/identity/switch", json={"profile_id": "default"})
        resp = await client.get("/api/identity/migration/preview")
        assert resp.status == 200
        resp = await client.post("/api/identity/migration/apply", json={})
        assert resp.status == 200
        resp = await client.post("/api/identity/migration/rollback", json={})
        assert resp.status == 200


@pytest.mark.asyncio
async def test_switch_unknown_profile_refused_no_autocreate(tmp_path, monkeypatch):
    data_dir = _seed_install(tmp_path, monkeypatch)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post("/api/identity/switch", json={"profile_id": "developer"})
        assert resp.status == 404
        assert "developer" not in _roles_on_disk(data_dir)


@pytest.mark.asyncio
async def test_wizard_grant_revoke_effective_and_audited(tmp_path, monkeypatch):
    data_dir = _seed_install(tmp_path, monkeypatch)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post(
            "/api/identity/profile", json={"profile_id": "knight1", "role": "sorcerer"}
        )
        assert resp.status == 200
        assert _roles_on_disk(data_dir)["knight1"] == "sorcerer"
        assert publishing_capabilities_for("sorcerer", authenticated=True)["publish_cloud"] is True
        resp = await client.post(
            "/api/identity/profile", json={"profile_id": "knight1", "role": "knight"}
        )
        assert resp.status == 200
        assert _roles_on_disk(data_dir)["knight1"] == "knight"
        assert publishing_capabilities_for("knight", authenticated=True)["publish_cloud"] is False
        data = json.loads((data_dir / "identity.json").read_text(encoding="utf-8"))
        audit = data.get("meta", {}).get("role_audit", [])
        assert {e["to"] for e in audit} == {"sorcerer", "knight"}


def test_last_wizard_demotion_refused(tmp_path, monkeypatch):
    _seed_install(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="last Wizard"):
        identity_service.update_profile("default", role="knight")


def test_owner_recovery_install_id_match_only(tmp_path, monkeypatch):
    _seed_install(tmp_path, monkeypatch)
    with pytest.raises(PermissionError):
        identity_service.recover_owner({"install_id": "other-install"}, expected_install_id="install-1")
    # Demote via direct file write (service refuses last-wizard demotion),
    # then recovery with matching install_id re-asserts wizard.
    data = json.loads((tmp_path / "data" / "identity.json").read_text(encoding="utf-8"))
    for p in data["profiles"]:
        if p["id"] == "default":
            p["role"] = "knight"
    (tmp_path / "data" / "identity.json").write_text(json.dumps(data), encoding="utf-8")
    result = identity_service.recover_owner({"install_id": "install-1"}, expected_install_id="install-1")
    assert result["active_profile"]["role"] == "wizard"


def test_google_and_matrix_bypass_per_role(tmp_path, monkeypatch):
    _seed_install(tmp_path, monkeypatch)
    require_direct_google("sorc")  # sorcerer: direct google ok
    require_direct_google("default")
    with pytest.raises(PermissionError):
        require_direct_google("knight1")
    with pytest.raises(PermissionError):
        require_direct_google("sorc", administrator=True)
    with pytest.raises(PermissionError):
        require_direct_google("knight1", administrator=True)
    assert not has_capability("knight", "manage_domains")
    assert not has_capability("knight", "manage_knowledge_canon")


class _Req:
    def __init__(self, headers):
        self.headers = headers


def test_header_spoofing_cannot_elevate(tmp_path, monkeypatch):
    store_file = tmp_path / "users.json"
    store = WordPressUserStore(store_file)
    # X-Udos-Role naming wizard is ignored: falls through to seed owner
    # resolution by store, never to a header-granted role for a guest id.
    user = get_current_user(_Req({"X-Udos-Role": "wizard", "X-Udos-User": "guest"}), store=store)
    assert user["role"] == "guest"
    # Unknown user id header resolves to guest, not to the spoofed role.
    user = get_current_user(_Req({"X-Udos-Role": "wizard", "X-Udos-User": "nobody"}), store=store)
    assert user["role"] == "guest"
    assert not store.has_capability(user, "grant_revoke")


@pytest.mark.asyncio
async def test_wordpress_inbound_mapping_grants_nothing(tmp_path, monkeypatch):
    _seed_install(tmp_path, monkeypatch)
    before = (tmp_path / "data" / "identity.json").read_bytes()
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post(
            "/api/identity/wordpress/map-inbound",
            json={"role": "administrator", "user": {"email": "a@b.c", "display_name": "A"}},
        )
        assert resp.status == 200
        body = await resp.json()
        assert body["identity"]["grants_local_role"] is False
        assert body["identity"]["suggested_human_role"] == "wizard"
    assert (tmp_path / "data" / "identity.json").read_bytes() == before
