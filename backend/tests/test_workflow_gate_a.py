"""Gate A (791b3): durable admission store — schema, idempotency, cancel flag."""
from __future__ import annotations

import sqlite3

from app.core.settings import settings
from app.services.workflow_manager import WorkflowManager


def _manager(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    manager = WorkflowManager()
    manager._db_path = tmp_path / "workflows.db"
    manager._init_db()
    return manager


def test_legacy_schema_gains_gate_a_columns_and_keeps_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db = tmp_path / "workflows.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE workflows (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
            "description TEXT, schedule TEXT, created_at TEXT NOT NULL, steps TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE workflow_runs (run_id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, "
            "workflow_name TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT NOT NULL, "
            "status TEXT NOT NULL, steps TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO workflows VALUES ('wf-legacy', 'Legacy', '', 'manual', 't0', '[]')")
        conn.execute(
            "INSERT INTO workflow_runs VALUES ('run-legacy', 'wf-legacy', 'Legacy', 't0', 't1', 'completed', '[]')"
        )

    manager = WorkflowManager()
    row = manager.get_run("run-legacy", owner="default")

    assert row is not None
    assert row["status"] == "completed"
    assert row["idempotency_key"] is None
    assert row["source"] == "manual"
    assert row["correlation_id"] is None
    assert row["resumed_from"] is None
    assert row["admission"] == {}
    assert row["cancel_requested"] is False
    assert row["cancel_reason"] is None
    # Migration is idempotent: a second manager over the same file still works.
    assert WorkflowManager().get_run("run-legacy", owner="default")["run_id"] == "run-legacy"


def test_start_run_reports_created_vs_existing_on_idempotency_key(tmp_path, monkeypatch):
    manager = _manager(tmp_path, monkeypatch)
    manager.create_workflow("wf-1", "W", [], owner="alice")

    first, created_first = manager.start_run(
        run_id="run-a", workflow_id="wf-1", workflow_name="W", started_at="t0",
        owner="alice", idempotency_key="key-1", source="manual",
        correlation_id="corr-1", admission={"profile": "alice"},
    )
    second, created_second = manager.start_run(
        run_id="run-b", workflow_id="wf-1", workflow_name="W", started_at="t1",
        owner="alice", idempotency_key="key-1",
    )

    assert created_first is True
    assert created_second is False
    assert second["run_id"] == first["run_id"] == "run-a"
    assert first["idempotency_key"] == "key-1"
    assert first["source"] == "manual"
    assert first["correlation_id"] == "corr-1"
    assert first["admission"] == {"profile": "alice"}
    assert manager.get_run_by_idempotency_key(
        owner="alice", workflow_id="wf-1", idempotency_key="key-1"
    )["run_id"] == "run-a"
    # The same key under another profile is a different admission scope.
    assert manager.get_run_by_idempotency_key(
        owner="bob", workflow_id="wf-1", idempotency_key="key-1"
    ) is None
    assert len(manager.get_all_runs(owner="alice")) == 1


def test_start_run_reused_deterministic_id_does_not_recreate(tmp_path, monkeypatch):
    manager = _manager(tmp_path, monkeypatch)
    manager.create_workflow("wf-1", "W", [], owner="alice")
    manager.start_run(run_id="run-det", workflow_id="wf-1", workflow_name="W", started_at="t0", owner="alice")

    again, created = manager.start_run(
        run_id="run-det", workflow_id="wf-1", workflow_name="W", started_at="t9", owner="alice"
    )

    assert created is False
    assert again["started_at"] == "t0"


def test_new_fields_survive_history_and_all_runs(tmp_path, monkeypatch):
    manager = _manager(tmp_path, monkeypatch)
    manager.create_workflow("wf-1", "W", [], owner="alice")
    manager.start_run(
        run_id="run-1", workflow_id="wf-1", workflow_name="W", started_at="t0",
        owner="alice", idempotency_key="k", source="cronova", correlation_id="c-1",
        resumed_from="run-0",
    )

    for row in (manager.get_run_history("wf-1", owner="alice")[0], manager.get_all_runs(owner="alice")[0]):
        assert row["idempotency_key"] == "k"
        assert row["source"] == "cronova"
        assert row["correlation_id"] == "c-1"
        assert row["resumed_from"] == "run-0"


def test_durable_cancel_flag_visible_to_fresh_manager(tmp_path, monkeypatch):
    manager = _manager(tmp_path, monkeypatch)
    manager.create_workflow("wf-1", "W", [], owner="alice")
    manager.start_run(run_id="run-1", workflow_id="wf-1", workflow_name="W", started_at="t0", owner="alice")

    assert manager.request_cancel(run_id="run-1", owner="alice") is True
    # Cross-profile cancel must not land.
    assert manager.request_cancel(run_id="run-1", owner="bob") is False

    fresh = WorkflowManager()
    fresh._db_path = tmp_path / "workflows.db"
    assert fresh.is_cancel_requested(run_id="run-1", owner="alice") is True
    assert fresh.is_cancel_requested(run_id="run-1", owner="bob") is False
    row = fresh.get_run("run-1", owner="alice")
    assert row["cancel_requested"] is True
    assert row["cancel_reason"] == "user_cancelled"
    # Recovery still only touches running rows; the flag does not resurrect it.
    assert fresh.recover_interrupted_runs(now="t2") == 1
    assert fresh.get_run("run-1", owner="alice")["status"] == "interrupted"


# ─── S2–S6: admission contract (791b3) ─────────────────────────────────
import asyncio as _asyncio
import json as _json
from unittest.mock import AsyncMock as _AsyncMock

import pytest as _pytest
from aiohttp.test_utils import make_mocked_request as _mocked_request

from app.flow import workflow_api as _api
from app.services import identity as _identity

_AUDITED = {"type": "skill", "skill_id": "ollama_health", "params": {"deep": False, "persist": False}}


def _setup_api(tmp_path, monkeypatch, steps, owner="alice"):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    manager = WorkflowManager()
    manager._db_path = tmp_path / "workflows.db"
    manager._init_db()
    manager.create_workflow("wf-1", "Workflow", steps, owner=owner)
    monkeypatch.setattr(_api, "_manager", manager)
    state = {"owner": owner}
    monkeypatch.setattr(
        _identity, "get_full_identity",
        lambda: {
            "authenticated": True,
            "active_profile_id": state["owner"],
            "active_profile": {"id": state["owner"], "role": "developer"},
        },
    )
    return manager, state


def _run_request(key=None, workflow_id="wf-1"):
    headers = {"Idempotency-Key": key} if key is not None else {}
    return _mocked_request(
        "POST", f"/api/workflows/{workflow_id}/run",
        match_info={"workflow_id": workflow_id}, headers=headers,
    )


async def _drain(run_id):
    task = _api._background_runs.get(run_id)
    if task is not None:
        await task


@_pytest.mark.asyncio
async def test_same_key_replays_without_reexecuting(tmp_path, monkeypatch):
    from app.skills import registry as skill_registry

    manager, _state = _setup_api(tmp_path, monkeypatch, [_AUDITED, dict(_AUDITED)])
    calls = []

    async def fake_run(skill_id, **_kwargs):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(skill_registry, "run_skill_by_id", fake_run)

    first = await _api.handle_run_workflow(_run_request("key-42"))
    assert first.status == 202
    run_id = _json.loads(first.text)["run_id"]
    await _drain(run_id)
    assert len(calls) == 2

    second = await _api.handle_run_workflow(_run_request("key-42"))
    payload = _json.loads(second.text)
    assert second.status == 200
    assert payload["run_id"] == run_id
    assert payload["deduplicated"] is True
    assert payload["status"] == "completed"
    assert len(calls) == 2  # replay executed nothing
    assert len([r for r in manager.get_all_runs(owner="alice") if r["run_id"] == run_id]) == 1


@_pytest.mark.asyncio
async def test_body_key_scope_and_cross_profile_replay_denied(tmp_path, monkeypatch):
    from app.skills import registry as skill_registry

    manager, state = _setup_api(tmp_path, monkeypatch, [_AUDITED])
    calls = []

    async def fake_run(skill_id, **_kwargs):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(skill_registry, "run_skill_by_id", fake_run)
    request = _run_request()
    request.json = _AsyncMock(return_value={"idempotency_key": "body-key"})
    first = await _api.handle_run_workflow(request)
    assert first.status == 202
    await _drain(_json.loads(first.text)["run_id"])

    # Same key under another profile: workflow lookup is profile-scoped, so
    # this is a clean 404 — nothing executed, nothing leaked.
    state["owner"] = "bob"
    other = await _api.handle_run_workflow(_run_request("body-key"))
    assert other.status == 404
    assert len(calls) == 1
    assert manager.get_all_runs(owner="bob") == []


@_pytest.mark.asyncio
async def test_junk_idempotency_key_rejected(tmp_path, monkeypatch):
    _setup_api(tmp_path, monkeypatch, [_AUDITED])
    response = await _api.handle_run_workflow(_run_request("not a valid key!"))
    assert response.status == 400
    assert _json.loads(response.text)["error"] == "Invalid Idempotency-Key"


@_pytest.mark.asyncio
async def test_single_flight_conflict_names_running_run(tmp_path, monkeypatch):
    from app.skills import registry as skill_registry

    manager, _state = _setup_api(tmp_path, monkeypatch, [_AUDITED])
    started = _asyncio.Event()
    release = _asyncio.Event()

    async def blocking_run(skill_id, **_kwargs):
        started.set()
        await release.wait()
        return {"success": True}

    monkeypatch.setattr(skill_registry, "run_skill_by_id", blocking_run)
    first = await _api.handle_run_workflow(_run_request("flight-1"))
    assert first.status == 202
    run_id = _json.loads(first.text)["run_id"]
    await started.wait()

    second = await _api.handle_run_workflow(_run_request("flight-2"))
    assert second.status == 409
    conflict = _json.loads(second.text)
    assert conflict["status"] == "running"
    assert conflict["run_id"] == run_id

    release.set()
    await _drain(run_id)
    assert manager.get_run(run_id, owner="alice")["status"] == "completed"

    third = await _api.handle_run_workflow(_run_request("flight-3"))
    assert third.status == 202
    await _drain(_json.loads(third.text)["run_id"])


@_pytest.mark.asyncio
async def test_non_allowlisted_and_bad_shape_refused_before_execution(tmp_path, monkeypatch):
    from app.skills import registry as skill_registry

    manager, _state = _setup_api(
        tmp_path, monkeypatch,
        [{"type": "skill", "skill_id": "ollama_health", "params": {"deep": False, "persist": True}}],
    )
    calls = []

    async def fake_run(skill_id, **_kwargs):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(skill_registry, "run_skill_by_id", fake_run)
    response = await _api.handle_run_workflow(_run_request("shape-1"))
    payload = _json.loads(response.text)
    assert response.status == 200
    assert calls == []
    assert payload["status"] == "failed"
    assert payload["steps"][0]["result"]["reason"] == "recipe_not_allowlisted"
    assert manager.get_run(payload["run_id"], owner="alice")["status"] == "failed"

    # A refused key replays as the same refusal receipt.
    replay = await _api.handle_run_workflow(_run_request("shape-1"))
    assert _json.loads(replay.text)["run_id"] == payload["run_id"]
    assert _json.loads(replay.text)["deduplicated"] is True


@_pytest.mark.asyncio
async def test_tab_closure_background_completes_and_restart_resume(tmp_path, monkeypatch):
    """S4: handler returns while the skill blocks; completion needs no client."""
    from app.skills import registry as skill_registry

    manager, _state = _setup_api(tmp_path, monkeypatch, [_AUDITED, dict(_AUDITED)])
    gate = _asyncio.Event()
    calls = []

    async def gated_run(skill_id, **_kwargs):
        calls.append(skill_id)
        await gate.wait()
        return {"success": True}

    monkeypatch.setattr(skill_registry, "run_skill_by_id", gated_run)
    response = await _api.handle_run_workflow(_run_request("tab-1"))
    assert response.status == 202
    run_id = _json.loads(response.text)["run_id"]
    # The row is durable and visible to a fresh manager before completion.
    fresh = WorkflowManager()
    fresh._db_path = tmp_path / "workflows.db"
    assert fresh.get_run(run_id, owner="alice")["status"] == "running"
    gate.set()
    await _drain(run_id)
    done = fresh.get_run(run_id, owner="alice")
    assert done["status"] == "completed" and len(done["steps"]) == 2
    assert calls == ["ollama_health", "ollama_health"]

    # Simulated restart mid-run: recovery marks interrupted, resume runs
    # only the remaining steps under a row that records resumed_from.
    manager.start_run(run_id="run-crashed", workflow_id="wf-1", workflow_name="Workflow", started_at="t0", owner="alice")
    manager.checkpoint_run(run_id="run-crashed", steps=[{"index": 1, "skill_id": "ollama_health", "success": True}], owner="alice")
    assert manager.recover_interrupted_runs(now="t9") == 1
    assert manager.get_run("run-crashed", owner="alice")["status"] == "interrupted"

    calls.clear()
    async def quick_run(skill_id, **_kwargs):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(skill_registry, "run_skill_by_id", quick_run)
    resumed_resp = await _api.handle_resume_run(
        _mocked_request("POST", "/api/workflows/runs/run-crashed/resume", match_info={"run_id": "run-crashed"})
    )
    assert resumed_resp.status == 202
    resumed_run_id = _json.loads(resumed_resp.text)["run_id"]
    await _drain(resumed_run_id)
    resumed = manager.get_run(resumed_run_id, owner="alice")
    assert resumed["status"] == "completed"
    assert resumed["resumed_from"] == "run-crashed"
    assert calls == ["ollama_health"]
    assert [s["index"] for s in resumed["steps"]] == [2]


@_pytest.mark.asyncio
async def test_durable_cancel_and_revocation_stop_before_next_step(tmp_path, monkeypatch):
    """S5: cancel flag is durable; profile switch mid-run revokes."""
    from app.skills import registry as skill_registry

    manager, state = _setup_api(tmp_path, monkeypatch, [_AUDITED, dict(_AUDITED)])
    calls = []
    entered = _asyncio.Event()
    proceed = _asyncio.Event()

    async def first_blocks(skill_id, **_kwargs):
        calls.append(skill_id)
        if len(calls) == 1:
            entered.set()
            await proceed.wait()
        return {"success": True}

    monkeypatch.setattr(skill_registry, "run_skill_by_id", first_blocks)
    response = await _api.handle_run_workflow(_run_request("cancel-1"))
    run_id = _json.loads(response.text)["run_id"]
    await entered.wait()

    cancel = await _api.handle_cancel_run(
        _mocked_request("POST", f"/api/workflows/runs/{run_id}/cancel", match_info={"run_id": run_id})
    )
    assert cancel.status == 202
    # Visible to a fresh manager instance (restart-safe).
    fresh = WorkflowManager()
    fresh._db_path = tmp_path / "workflows.db"
    assert fresh.is_cancel_requested(run_id=run_id, owner="alice") is True

    proceed.set()
    await _drain(run_id)
    final = manager.get_run(run_id, owner="alice")
    assert final["status"] == "cancelled"
    assert final["cancel_reason"] == "user_cancelled"
    assert len(calls) == 1  # step 2 never started

    # Revocation: switch profile while step 1 is in flight.
    calls.clear()
    entered.clear()
    proceed.clear()
    response2 = await _api.handle_run_workflow(_run_request("revoke-1"))
    run_id2 = _json.loads(response2.text)["run_id"]
    await entered.wait()
    state["owner"] = "bob"
    proceed.set()
    await _drain(run_id2)
    revoked = manager.get_run(run_id2, owner="alice")
    assert revoked["status"] == "cancelled"
    assert revoked["cancel_reason"] == "access_revoked"
    assert len(calls) == 1
    events = [row["event"] for row in manager.get_logs("wf-1")]
    assert "workflow-run-revoked" in events


@_pytest.mark.asyncio
async def test_cross_profile_cancel_resume_and_logs_denied(tmp_path, monkeypatch):
    manager, state = _setup_api(tmp_path, monkeypatch, [_AUDITED])
    manager.start_run(run_id="run-alice", workflow_id="wf-1", workflow_name="Workflow", started_at="t0", owner="alice")
    state["owner"] = "bob"

    cancel = await _api.handle_cancel_run(
        _mocked_request("POST", "/api/workflows/runs/run-alice/cancel", match_info={"run_id": "run-alice"})
    )
    assert cancel.status == 404
    resume = await _api.handle_resume_run(
        _mocked_request("POST", "/api/workflows/runs/run-alice/resume", match_info={"run_id": "run-alice"})
    )
    assert resume.status == 404
    logs = await _api.handle_workflow_logs(
        _mocked_request("GET", "/api/workflows/wf-1/logs", match_info={"workflow_id": "wf-1"})
    )
    assert logs.status == 404
    assert manager.is_cancel_requested(run_id="run-alice", owner="alice") is False


@_pytest.mark.asyncio
async def test_trusted_deterministic_replay_executes_nothing(tmp_path, monkeypatch):
    """S6/G1: reused deterministic run_id must not re-execute (timing path)."""
    from app.skills import registry as skill_registry

    manager, _state = _setup_api(tmp_path, monkeypatch, [{"type": "skill", "skill_id": "vault_sync", "params": {}}])
    calls = []

    async def fake_run(skill_id, **_kwargs):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(skill_registry, "run_skill_by_id", fake_run)
    workflow = manager.get_workflow("wf-1", owner="alice")
    first = await _api.start_workflow_run(
        manager, workflow, "wf-1", "alice", run_id="run-det-1", source="timing", correlation_id="occ-1"
    )
    second = await _api.start_workflow_run(
        manager, workflow, "wf-1", "alice", run_id="run-det-1", source="timing", correlation_id="occ-1"
    )
    assert first["run_id"] == second["run_id"] == "run-det-1"
    assert first["source"] == "timing" and first["correlation_id"] == "occ-1"
    assert calls == ["vault_sync"]  # exactly one effect across the replay


@_pytest.mark.asyncio
async def test_trusted_engineering_reconcile_still_refused_by_name(tmp_path, monkeypatch):
    manager, _state = _setup_api(
        tmp_path, monkeypatch,
        [{"type": "skill", "skill_id": "engineering_reconcile", "params": {}}],
    )
    workflow = manager.get_workflow("wf-1", owner="alice")
    result = await _api.start_workflow_run(
        manager, workflow, "wf-1", "alice", run_id="run-rec", source="timing", correlation_id="occ-2"
    )
    assert result["status"] == "failed"
    assert result["steps"][0]["result"]["reason"] == "maintenance_scheduled_only"
