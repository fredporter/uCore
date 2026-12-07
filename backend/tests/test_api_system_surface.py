"""Integration tests for System Surface API endpoints."""
from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

from app.core import settings as settings_module
from app.surfaces.system_api import register_system_api_routes


class SystemSurfaceAPITest(AioHTTPTestCase):
    async def get_application(self):
        app = web.Application()
        register_system_api_routes(app)
        return app

    async def test_list_pages(self):
        resp = await self.client.get("/api/system/pages")
        assert resp.status == 200
        data = await resp.json()
        assert "pages" in data
        assert data["count"] >= 1
        ids = [p["id"] for p in data["pages"]]
        assert "S100" in ids
        assert "S600" in ids

    async def test_list_services(self):
        resp = await self.client.get("/api/system/services")
        assert resp.status == 200
        data = await resp.json()
        assert "services" in data
        assert isinstance(data["services"], list)

    async def test_get_settings(self):
        resp = await self.client.get("/api/system/settings")
        assert resp.status == 200
        data = await resp.json()
        assert "settings" in data
        assert isinstance(data["settings"], dict)

    async def test_update_settings(self):
        resp = await self.client.post(
            "/api/system/settings",
            json={
                "scope": "global",
                "values": {"theme": "dark", "fontSize": 16},
            },
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        assert "global" in data["settings"]
        assert data["settings"]["global"]["theme"] == "dark"

    async def test_update_settings_user_scope(self):
        resp = await self.client.post(
            "/api/system/settings",
            json={
                "scope": "user",
                "values": {"displayName": "Test User"},
            },
        )
        assert resp.status == 200
        data = await resp.json()
        assert "user" in data["settings"]
        assert data["settings"]["user"]["displayName"] == "Test User"

    async def test_user_preferences_roundtrip(self):
        update = await self.client.post(
            "/api/user/preferences",
            json={"preferences": {"themeMode": "light", "fontSize": 18, "unknown": "ignored"}},
        )
        assert update.status == 200
        updated = await update.json()
        assert updated["preferences"]["themeMode"] == "light"
        assert "unknown" not in updated["preferences"]
        response = await self.client.get("/api/user/preferences")
        assert response.status == 200
        assert (await response.json())["preferences"]["fontSize"] == 18

    async def test_vault_paths_get_reports_effective_configuration(self):
        response = await self.client.get("/api/system/vault-paths")
        assert response.status == 200
        data = await response.json()
        assert set(data["effective"]) == {"user", "shared", "public"}
        assert set(data["defaults"]) == {"user", "shared", "public"}
        assert data["restart_required"] is True

    async def test_vault_paths_post_normalizes_and_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "vault_paths.json"
            with patch.object(settings_module, "vault_paths_file", return_value=target):
                response = await self.client.post(
                    "/api/system/vault-paths",
                    json={
                        "paths": {
                            "user": str(root / "Documents" / "Vault"),
                            "shared": str(root / "Documents" / "Shared"),
                            "public": str(root / "Public"),
                        },
                    },
                )
                assert response.status == 200
                data = await response.json()
                assert data["status"] == "ok"
                assert data["persisted"]["user"] == str(
                    (root / "Documents" / "Vault").resolve()
                )
                assert target.exists()

    async def test_vault_paths_post_rejects_overlapping_or_relative_roots(self):
        relative = await self.client.post(
            "/api/system/vault-paths",
            json={"paths": {"user": "Vault", "shared": "/tmp/Shared", "public": "/tmp/Public"}},
        )
        assert relative.status == 400
        overlap = await self.client.post(
            "/api/system/vault-paths",
            json={"paths": {"user": "/tmp/Vault", "shared": "/tmp/Vault/Shared", "public": "/tmp/Public"}},
        )
        assert overlap.status == 400
