"""Integration tests for Secret Store API endpoints."""
from __future__ import annotations

import tempfile
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

from app.secret import store as store_module
from app.secret.store import SecretStore


def setUpModule():  # noqa: N802 - unittest hook
    """Never let this module's store touch the live secrets file.

    The handlers below import the store and write to it; without this redirect a run of the
    suite rewrites ``$UDOS_HOME/secrets`` with the placeholder values these tests use.
    """
    import atexit
    import shutil

    directory = Path(tempfile.mkdtemp(prefix="ucore-secret-api-test-"))
    atexit.register(shutil.rmtree, directory, True)
    store_module.SECRETS_DIR = directory
    store_module.SECRETS_FILE = directory / "secrets.enc"
    store_module.KEY_FILE = directory / ".store_key"
    store_module.AUDIT_FILE = directory / "secrets.audit.jsonl"
    store_module.DATA_DIR = directory


class SecretsAPITest(AioHTTPTestCase):
    async def get_application(self):
        # Create a fresh in-memory secret store for tests
        self._store = SecretStore()
        self._store._secrets = {}
        self._store._dirty = False
        import app.secret.store as store_mod
        store_mod._store = self._store

        from app.api.secret_store_api import (
            handle_delete_secret,
            handle_get_secret,
            handle_import_from_env,
            handle_list_env_vars,
            handle_list_secrets,
            handle_set_secret,
        )

        app = web.Application()
        app.router.add_get("/api/secrets", handle_list_secrets)
        app.router.add_get("/api/secrets/env", handle_list_env_vars)
        app.router.add_post("/api/secrets/import-env", handle_import_from_env)
        app.router.add_get("/api/secrets/{name}", handle_get_secret)
        app.router.add_post("/api/secrets/{name}", handle_set_secret)
        app.router.add_delete("/api/secrets/{name}", handle_delete_secret)
        return app

    async def asyncTearDown(self):
        self._store._secrets = {}
        await super().asyncTearDown()

    async def test_list_secrets_empty(self):
        resp = await self.client.get("/api/secrets")
        assert resp.status == 200
        data = await resp.json()
        assert data["count"] == 0
        assert data["secrets"] == []

    async def test_set_and_get_secret(self):
        resp = await self.client.post("/api/secrets/TEST_KEY", json={"value": "test_value_123"})
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "saved"
        assert data["name"] == "TEST_KEY"

        # Verify via GET: masked status only, plaintext never leaves the store
        resp = await self.client.get("/api/secrets/TEST_KEY")
        assert resp.status == 200
        data = await resp.json()
        assert data["name"] == "TEST_KEY"
        assert data["present"] is True
        assert "value" not in data
        assert "test_value_123" not in str(data)

    async def test_get_nonexistent_secret(self):
        resp = await self.client.get("/api/secrets/DOES_NOT_EXIST")
        assert resp.status == 404
        data = await resp.json()
        assert "error" in data

    async def test_delete_secret(self):
        # Set first
        await self.client.post("/api/secrets/DELETE_ME", json={"value": "to_delete"})
        # Delete
        resp = await self.client.delete("/api/secrets/DELETE_ME")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "deleted"

        # Verify gone
        resp = await self.client.get("/api/secrets/DELETE_ME")
        assert resp.status == 404

    async def test_delete_nonexistent(self):
        resp = await self.client.delete("/api/secrets/ALREADY_GONE")
        assert resp.status == 404

    async def test_set_secret_invalid_json(self):
        resp = await self.client.post("/api/secrets/BAD", data=b"not json",
                                       headers={"Content-Type": "application/json"})
        assert resp.status == 400

    async def test_set_secret_empty_value(self):
        resp = await self.client.post("/api/secrets/EMPTY", json={"value": ""})
        assert resp.status == 400

    async def test_list_env_vars(self):
        resp = await self.client.get("/api/secrets/env")
        assert resp.status == 200
        data = await resp.json()
        assert "env_vars" in data
        assert "count" in data

    async def test_import_from_env(self):
        resp = await self.client.post("/api/secrets/import-env")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "imported"

    async def test_list_after_set(self):
        await self.client.post("/api/secrets/KEY_A", json={"value": "val_a"})
        await self.client.post("/api/secrets/KEY_B", json={"value": "val_b"})
        resp = await self.client.get("/api/secrets")
        data = await resp.json()
        assert data["count"] == 2
        names = [s["name"] for s in data["secrets"]]
        assert "KEY_A" in names
        assert "KEY_B" in names

    async def test_export_to_env_route_removed(self):
        # Secrets are never exported to plaintext .env files: the old
        # export endpoint is gone (the {name} route treats "export-env" as
        # a secret name and rejects the valueless body).
        resp = await self.client.post(
            "/api/secrets/export-env",
            json={"target": "/tmp/not-allowed.env"},
        )
        assert resp.status == 400
        assert not Path("/tmp/not-allowed.env").exists()
