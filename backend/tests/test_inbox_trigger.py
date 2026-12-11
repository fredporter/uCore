"""ac963 S7: reviewed On-file-arrival trigger."""
from __future__ import annotations

import hashlib

import pytest

from app.core.settings import settings
from app.services import identity
from app.services.inbox_store import InboxStore
from app.services.inbox_triggers import InboxTrigger, admit_on_arrival
from app.services.recipe_compiler import STARTER_RECIPE, compile_recipe, recipe_version_hash
from app.services.workflow_manager import WorkflowManager
from app.skills.registry import get_skill


def _lookup(skill_id):
    skill = get_skill(skill_id)
    return skill.meta if skill is not None else None


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    manager = WorkflowManager()
    manager._db_path = tmp_path / "workflows.db"
    manager._init_db()
    store = InboxStore(root=tmp_path / "inbox")
    from app.api import inbox_api
    monkeypatch.setattr(inbox_api, "_store", store)
    compiled = compile_recipe(STARTER_RECIPE, skill_lookup=_lookup)
    assert compiled["ok"]
    workflow = manager.create_workflow(
        "wf-recipe", "Preview incoming document", compiled["steps"],
        owner="alice", recipe_text=STARTER_RECIPE,
        recipe_version_hash=recipe_version_hash(STARTER_RECIPE), recipe_version="1",
    )
    monkeypatch.setattr(identity, "get_full_identity", lambda: {"authenticated": True, "active_profile_id": "alice", "active_profile": {"id": "alice", "role": "developer"}})
    return manager, store, workflow


def _trigger(workflow, enabled=True):
    return InboxTrigger("trig-1", "alice", workflow["id"], recipe_version_hash(STARTER_RECIPE), enabled)


@pytest.mark.asyncio
async def test_automatic_run_after_manual_proof(env):
    manager, store, workflow = env
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# Arrived")
    # Event data names only the item; the binding names workflow + version.
    result = await admit_on_arrival(manager, owner="alice", item_id=record["item_id"], triggers=[_trigger(workflow)], store=store)
    assert result["status"] == "admitted" and result["run_id"]
    run = manager.get_run(result["run_id"], owner="alice")
    assert run["source"] == "inbox" and run["correlation_id"] == record["item_id"]
    assert run["status"] == "completed"
    item = store.get_item("alice", record["item_id"])
    assert item["status"] == "preview_ready" and item["run_id"] == result["run_id"]
    assert item["binder_id"] is None  # Binder only explicitly, post-preview


@pytest.mark.asyncio
async def test_replay_and_restart_converge_on_single_run(env):
    manager, store, workflow = env
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# Arrived")
    first = await admit_on_arrival(manager, owner="alice", item_id=record["item_id"], triggers=[_trigger(workflow)], store=store)
    second = await admit_on_arrival(manager, owner="alice", item_id=record["item_id"], triggers=[_trigger(workflow)], store=store)
    assert second["run_id"] == first["run_id"]
    runs = [r for r in manager.get_all_runs(owner="alice") if r["correlation_id"] == record["item_id"]]
    assert len(runs) == 1
    # Replay is also exactly-once at preview level.
    assert store.get_item("alice", record["item_id"])["preview_writes"] == 1


@pytest.mark.asyncio
async def test_paused_trigger_admits_nothing(env):
    manager, store, workflow = env
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# Arrived")
    result = await admit_on_arrival(manager, owner="alice", item_id=record["item_id"], triggers=[_trigger(workflow, enabled=False)], store=store)
    assert result["status"] == "suppressed" and result["reason"] == "disabled"
    assert manager.get_all_runs(owner="alice") == []


@pytest.mark.asyncio
async def test_version_mismatch_suppressed(env):
    manager, store, workflow = env
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# Arrived")
    wrong = InboxTrigger("trig-1", "alice", workflow["id"], hashlib.sha256(b"other").hexdigest(), True)
    result = await admit_on_arrival(manager, owner="alice", item_id=record["item_id"], triggers=[wrong], store=store)
    assert result["status"] == "suppressed" and result["reason"] == "version_mismatch"
    assert manager.get_all_runs(owner="alice") == []


@pytest.mark.asyncio
async def test_no_binding_default_deny(env):
    manager, store, workflow = env
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# Arrived")
    result = await admit_on_arrival(manager, owner="alice", item_id=record["item_id"], triggers=[], store=store)
    assert result["status"] == "suppressed" and result["reason"] == "unmatched"
