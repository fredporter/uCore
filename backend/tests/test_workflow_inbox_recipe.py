"""ac963 S3: starter recipe validates, reviews, runs once with $ chaining."""
from __future__ import annotations

import asyncio as _asyncio
import json as _json

import pytest as _pytest
from aiohttp.test_utils import make_mocked_request as _mocked_request

from app.core.settings import settings
from app.flow import workflow_api as _api
from app.services import identity as _identity
from app.services.inbox_store import InboxStore
from app.services.recipe_compiler import STARTER_RECIPE
from app.services.workflow_manager import WorkflowManager


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    manager = WorkflowManager()
    manager._db_path = tmp_path / "workflows.db"
    manager._init_db()
    monkeypatch.setattr(_api, "_manager", manager)
    store = InboxStore(root=tmp_path / "inbox")
    from app.api import inbox_api
    monkeypatch.setattr(inbox_api, "_store", store)
    monkeypatch.setattr(_identity, "get_full_identity", lambda: {"authenticated": True, "active_profile_id": "alice", "active_profile": {"id": "alice", "role": "developer"}})
    return manager, store


async def _create_recipe_workflow(name="Preview incoming document"):
    request = _mocked_request("POST", "/api/workflows")
    request.json = lambda: _asyncio.sleep(0, result={"name": name, "recipe_text": STARTER_RECIPE, "recipe_version": "1"})
    response = await _api.handle_create_workflow(request)
    return response


@_pytest.mark.asyncio
async def test_starter_recipe_runs_once_with_chained_refs(tmp_path, monkeypatch):
    manager, store = _setup(tmp_path, monkeypatch)
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# Hello")
    created = await _create_recipe_workflow()
    assert created.status == 201
    workflow = _json.loads(created.text)
    assert _api.recipe_allowlist_violation(workflow) is None
    assert workflow["recipe_version_hash"]
    request = _mocked_request("POST", f"/api/workflows/{workflow['id']}/run", match_info={"workflow_id": workflow["id"]}, headers={"Idempotency-Key": "once-1"})
    request.json = lambda: _asyncio.sleep(0, result={"input": {"FILE": record["item_id"]}})
    response = await _api.handle_run_workflow(request)
    assert response.status == 202
    run_id = _json.loads(response.text)["run_id"]
    task = _api._background_runs.get(run_id)
    if task is not None:
        await task
    final = manager.get_run(run_id, owner="alice")
    assert final["status"] == "completed"
    assert [s["skill_id"] for s in final["steps"]] == ["inbox_validate", "inbox_preview"]
    item = store.get_item("alice", record["item_id"])
    assert item["status"] == "preview_ready" and item["preview_ref"]


@_pytest.mark.asyncio
async def test_non_allowlisted_skill_still_refused_with_receipt(tmp_path, monkeypatch):
    manager, store = _setup(tmp_path, monkeypatch)
    manager.create_workflow("wf-bad", "Bad", [{"type": "skill", "skill_id": "backup", "params": {}}], owner="alice")
    request = _mocked_request("POST", "/api/workflows/wf-bad/run", match_info={"workflow_id": "wf-bad"}, headers={"Idempotency-Key": "bad-1"})
    request.json = lambda: _asyncio.sleep(0, result={})
    response = await _api.handle_run_workflow(request)
    assert response.status == 200
    payload = _json.loads(response.text)
    assert payload["status"] == "failed"
    assert payload["steps"][0]["result"]["reason"] == "recipe_not_allowlisted"


@_pytest.mark.asyncio
async def test_inbox_skill_wrong_shape_refused(tmp_path, monkeypatch):
    manager, store = _setup(tmp_path, monkeypatch)
    manager.create_workflow("wf-shape", "Shape", [{"type": "skill", "skill_id": "inbox_preview", "params": {"item": 123, "path": "/etc"}}], owner="alice")
    request = _mocked_request("POST", "/api/workflows/wf-shape/run", match_info={"workflow_id": "wf-shape"})
    request.json = lambda: _asyncio.sleep(0, result={})
    response = await _api.handle_run_workflow(request)
    payload = _json.loads(response.text)
    assert payload["steps"][0]["result"]["reason"] == "recipe_not_allowlisted"


@_pytest.mark.asyncio
async def test_compile_endpoint_validates_without_writes(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    request = _mocked_request("POST", "/api/workflows/recipes/compile")
    request.json = lambda: _asyncio.sleep(0, result={"recipe_text": STARTER_RECIPE})
    response = await _api.handle_compile_recipe(request)
    assert response.status == 200
    payload = _json.loads(response.text)
    assert payload["ok"] is True and payload["version_hash"]
