"""K11 S3/S4: seed endpoint gate, preview, and task decoupling.

The identity gate is monkeypatched at the ``get_full_identity`` seam (the
same predicate shape ``test_curation_api`` uses); vault, binder roots and
the receipt store all resolve inside ``tmp_path``.
"""
from __future__ import annotations

from pathlib import Path

import pytest


def _identity(role="user", authenticated=True, profile_id="default"):
    return {
        "authenticated": authenticated,
        "active_profile_id": profile_id,
        "active_profile": {"role": role} if profile_id else None,
    }


@pytest.fixture()
def vault_env(tmp_path, monkeypatch):
    import app.api.user_workflow as mod
    from app.flow import binder_engine

    vault = tmp_path / "Vault"
    data_dir = tmp_path / "data"
    vault.mkdir()
    monkeypatch.setattr(mod.settings, "vault_root", vault)
    monkeypatch.setattr(mod.settings, "data_dir", data_dir)
    monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
    monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")
    return vault, data_dir


def _app(monkeypatch, *, identity=None, bind_seed=True):
    from aiohttp import web

    import app.api.user_workflow as mod

    monkeypatch.setattr(
        "app.services.identity.get_full_identity",
        lambda: identity if identity is not None else _identity(),
    )
    app = web.Application()
    if bind_seed:
        app.router.add_post("/api/user/workflow/seed", mod.handle_user_workflow_seed)
    app.router.add_post("/api/user/workflow/reset", mod.handle_user_workflow_reset)
    return app


async def _client(app):
    from aiohttp.test_utils import TestClient, TestServer

    return TestClient(TestServer(app))


@pytest.mark.asyncio
async def test_seed_guest_and_unauthenticated_forbidden(vault_env, monkeypatch):
    vault, _data = vault_env
    for identity in (
        _identity(role="guest"),
        _identity(authenticated=False, profile_id=""),
        _identity(role=""),
    ):
        app = _app(monkeypatch, identity=identity)
        async with await _client(app) as client:
            resp = await client.post("/api/user/workflow/seed", json={})
            assert resp.status == 403
    assert not (vault / "Sandbox").exists()


@pytest.mark.asyncio
async def test_seed_preview_writes_nothing(vault_env, monkeypatch):
    vault, data_dir = vault_env
    app = _app(monkeypatch)
    async with await _client(app) as client:
        resp = await client.post("/api/user/workflow/seed", json={"preview": True})
        assert resp.status == 200
        body = await resp.json()
    assert body["preview"] is True
    assert body["mode"] == "plain"
    assert body["plan"]["counts"] == {
        "create": 2, "unchanged": 0, "upgrade": 0, "conflict": 0, "foreign": 0,
    }
    assert body["plan"]["seed_id"] == "vault.user_vault_seed"
    assert body["plan"]["version"] == "3.1.0"
    assert not (vault / "Sandbox").exists()
    assert not (data_dir / "seed_install.json").exists()


@pytest.mark.asyncio
async def test_seed_apply_writes_vault_docs_only(vault_env, monkeypatch):
    vault, data_dir = vault_env
    app = _app(monkeypatch)
    async with await _client(app) as client:
        resp = await client.post("/api/user/workflow/seed", json={"reason": "k11-test"})
        assert resp.status == 200
        body = await resp.json()
        assert body["seed"]["vault_docs"]["created_count"] == 2
        assert body["seed"]["vault_docs"]["seed"]["version"] == "3.1.0"
        assert "tasks" not in body["seed"]
        assert "workflows" not in body["seed"]

        again = await client.post("/api/user/workflow/seed", json={})
        assert again.status == 200
        again_body = await again.json()
        assert again_body["seed"]["vault_docs"]["created_count"] == 0

    assert (vault / "Sandbox" / "README.md").is_file()
    assert (vault / "Memory" / "README.md").is_file()
    assert (data_dir / "seed_install.json").is_file()
    # S4 invariant: zero tasker files, zero workflow rows (no db written).
    assert not (data_dir / "workflows.db").exists()


@pytest.mark.asyncio
async def test_reset_without_seed_tasks_skips_tasks_and_workflows(vault_env, monkeypatch, tmp_path):
    import app.api.user_workflow as mod

    vault, data_dir = vault_env
    tasker_dir = tmp_path / ".tasker"
    monkeypatch.setattr(mod, "default_tasker_dir", lambda: tasker_dir)
    monkeypatch.setattr(mod.settings, "logs_dir", tmp_path / "logs")

    app = _app(monkeypatch)
    async with await _client(app) as client:
        resp = await client.post(
            "/api/user/workflow/reset", json={"reason": "k11-reset"}
        )
        assert resp.status == 200
        body = await resp.json()
    assert body["seed"]["tasks"] is None
    assert body["seed"]["workflows"] is None
    assert body["seed"]["vault_docs"]["created_count"] == 2
    assert not (data_dir / "workflows.db").exists()
    task_files = [p for p in tasker_dir.rglob("*.md")] if tasker_dir.exists() else []
    assert task_files == []


@pytest.mark.asyncio
async def test_reset_with_seed_tasks_true_restores_legacy_behaviour(
    vault_env, monkeypatch, tmp_path
):
    import app.api.user_workflow as mod

    vault, data_dir = vault_env
    tasker_dir = tmp_path / ".tasker"
    monkeypatch.setattr(mod, "default_tasker_dir", lambda: tasker_dir)
    monkeypatch.setattr(mod.settings, "logs_dir", tmp_path / "logs")

    class _StubManager:
        def create_workflow(self, **kwargs):
            return {"id": kwargs["workflow_id"], "name": kwargs["name"]}

    monkeypatch.setattr(
        "app.services.workflow_manager.WorkflowManager",
        lambda: _StubManager(),
    )
    app = _app(monkeypatch)
    async with await _client(app) as client:
        resp = await client.post(
            "/api/user/workflow/reset",
            json={"reason": "k11-reset", "seed_tasks": True},
        )
        assert resp.status == 200
        body = await resp.json()
    assert body["seed"]["tasks"]["created_count"] == 4
    assert body["seed"]["workflows"]["created_count"] == 1


def test_seed_user_tasks_never_overwrites_existing_file(tmp_path: Path):
    import app.api.user_workflow as mod

    tasker_dir = tmp_path / ".tasker"
    first = mod._seed_user_tasks(tasker_dir)
    assert first["created_count"] == 4
    written = {Path(p): Path(p).read_text(encoding="utf-8") for p in first["created"]}
    for path, text in written.items():
        path.write_text("user edit\n", encoding="utf-8")

    second = mod._seed_user_tasks(tasker_dir)
    assert second["created_count"] == 0
    assert second["skipped_existing"] == 4
    for path in written:
        assert path.read_text(encoding="utf-8") == "user edit\n"
