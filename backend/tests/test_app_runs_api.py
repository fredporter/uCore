"""A02 app-run API (S4): 202 lifecycle, capability gate, refuse mapping."""

from __future__ import annotations

from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app.api import app_runs_api, catalogue_api
from app.core.settings import settings
from app.services.app_catalogue.runs import AppRunQueue
from tests.test_app_runs import FakeRunner, FakeSecretStore, _entry, _input_file

MISSION = "b03bbc72-3588-413c-a398-4d2da1efaa2c"


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "udos_home"
    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    monkeypatch.setattr(settings, "udos_home", root)
    monkeypatch.setattr(settings, "vault_root", vault)
    monkeypatch.setattr(settings, "shared_vault_root", tmp_path / "shared")
    return root


def _app(queue: AppRunQueue, monkeypatch: pytest.MonkeyPatch, *, capability: bool = True,
         entry: dict | None = None) -> web.Application:
    monkeypatch.setattr(catalogue_api, "_has_capability", lambda: capability)
    monkeypatch.setattr(app_runs_api, "_has_capability", lambda: capability)
    monkeypatch.setattr(catalogue_api, "_entry", lambda app_id: (entry or _entry()) if app_id == "demo-app" else None)
    monkeypatch.setattr(app_runs_api, "_entry", lambda app_id: (entry or _entry()) if app_id == "demo-app" else None)
    # Enqueue re-reads the entry through the queue's provider; keep one source.
    real = entry or _entry()
    queue._entry_provider = lambda app_id: real if app_id == "demo-app" else None
    app = web.Application()
    app["app_run_queue"] = queue
    app_runs_api.register_app_run_routes(app)
    return app


@pytest.fixture()
def queue(tmp_path: Path) -> AppRunQueue:
    return AppRunQueue(
        tmp_path / "app-runs.db", runner=FakeRunner(), secret_store=FakeSecretStore(),
        entry_provider=lambda app_id: _entry(), verify_provider=lambda e: {"state": "ready"},
    )

@pytest.mark.asyncio
async def test_create_list_get_logs_cancel_retry_lifecycle(queue: AppRunQueue, home: Path, monkeypatch: pytest.MonkeyPatch):
    source = _input_file(home)
    app = _app(queue, monkeypatch)
    async with TestClient(TestServer(app)) as client:
        bad_mission = await client.post("/api/catalogue/demo-app/runs", json={"inputs": [{"mount": "input", "path": str(source)}], "mission_id": "not-a-uuid"})
        assert bad_mission.status == 400
        created = await client.post("/api/catalogue/demo-app/runs", json={"inputs": [{"mount": "input", "path": str(source)}], "mission_id": MISSION})
        assert created.status == 202
        body = await created.json()
        run_id = body["run_id"]
        assert body["id"] == run_id and body["state"] == "queued" and body["mission_id"] == MISSION
        unknown = await client.post("/api/catalogue/nope/runs", json={})
        assert unknown.status == 404
        done = await queue.process_next()
        assert done["state"] == "completed"
        fetched = await (await client.get(f"/api/catalogue/demo-app/runs/{run_id}")).json()
        assert fetched["state"] == "completed" and fetched["receipt"]["app_id"] == "demo-app"
        listed = await (await client.get("/api/catalogue/demo-app/runs")).json()
        assert listed["count"] == 1 and listed["runs"][0]["id"] == run_id
        logs = await (await client.get(f"/api/catalogue/demo-app/runs/{run_id}/logs?tail=10")).json()
        assert logs["lines"] and logs["total_lines"] >= 1
        missing = await client.get("/api/catalogue/demo-app/runs/nope")
        assert missing.status == 404
        cancel_done = await client.post(f"/api/catalogue/demo-app/runs/{run_id}/cancel")
        assert cancel_done.status == 200
        retry = await client.post(f"/api/catalogue/demo-app/runs/{run_id}/retry")
        assert retry.status == 409  # completed runs are not retryable


@pytest.mark.asyncio
async def test_non_admin_forbidden_and_not_ready_conflict(queue: AppRunQueue, home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    source = _input_file(home)
    app = _app(queue, monkeypatch, capability=False)
    async with TestClient(TestServer(app)) as client:
        resp = await client.post("/api/catalogue/demo-app/runs", json={"inputs": [{"mount": "input", "path": str(source)}]})
        assert resp.status == 403
    # Not-ready: verify fails -> 409, nothing queued.
    def _boom(entry: dict) -> None:
        raise RuntimeError("payload tampered")
    queue2 = AppRunQueue(tmp_path / "second.db", runner=FakeRunner(), secret_store=FakeSecretStore(), entry_provider=lambda app_id: _entry(), verify_provider=_boom)
    app2 = _app(queue2, monkeypatch, capability=True)
    async with TestClient(TestServer(app2)) as client:
        resp = await client.post("/api/catalogue/demo-app/runs", json={"inputs": [{"mount": "input", "path": str(source)}]})
        assert resp.status == 409
        assert "does not verify" in (await resp.json())["error"]
    assert queue2.list_jobs() == []
