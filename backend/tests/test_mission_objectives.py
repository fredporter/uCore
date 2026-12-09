"""Objectives persist independently of Binders in the existing uFlow database."""
import json
from unittest.mock import AsyncMock

import pytest
from aiohttp.test_utils import make_mocked_request

from app.core.settings import settings
from app.services.workflow_manager import WorkflowManager


def test_mission_persistence_profile_isolation_and_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    manager = WorkflowManager()
    mission = manager.create_mission('alice', 'Prepare a garden plan')
    assert list(tmp_path.glob('*.db')) == [tmp_path / 'workflows.db']
    reloaded = WorkflowManager().list_missions('alice')[0]
    assert reloaded['id'] == mission['id']
    assert reloaded['binder'] == ''
    assert WorkflowManager().list_missions('bob') == []
    with pytest.raises(KeyError):
        manager.update_mission('bob', mission['id'], {'status': 'completed'})
    changed = manager.update_mission('alice', mission['id'], {'binder': 'garden', 'status': 'completed'})
    assert changed['id'] == mission['id']
    assert changed['status'] == 'completed'
    assert manager.update_mission('alice', mission['id'], {'status': 'archived'})['status'] == 'archived'
    with pytest.raises(ValueError):
        manager.create_mission('alice', ' ')


@pytest.mark.asyncio
async def test_mission_api_uses_active_profile_and_reports_invalid_link(tmp_path, monkeypatch):
    from app.flow import binder_engine
    from app.flow.workflow_api import handle_user_missions
    from app.services import identity
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    monkeypatch.setattr(identity, 'get_full_identity', lambda: {'active_profile_id': 'alice'})
    monkeypatch.setattr(binder_engine, 'VAULT_ROOT', tmp_path)
    monkeypatch.setattr(binder_engine, 'BINDERS_ROOT', tmp_path / 'Binders')
    request = make_mocked_request('POST', '/api/workflow/missions')
    request.json = AsyncMock(return_value={'title': 'Read about local history', 'profile': 'bob'})
    response = await handle_user_missions(request)
    assert response.status == 201
    mission = json.loads(response.text)['mission']
    assert mission['profile'] == 'alice'
    request.json = AsyncMock(return_value={'title': 'A mission', 'binder': 'missing'})
    assert (await handle_user_missions(request)).status == 404
    request.json = AsyncMock(return_value={'title': 'A mission', 'binder': True})
    assert (await handle_user_missions(request)).status == 400


def test_mission_story_retries_and_task_due_date(tmp_path, monkeypatch):
    from app.api.tasker_api import _create_workflow_task
    from app.services import identity

    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    monkeypatch.setattr(identity, 'get_full_identity', lambda: {'active_profile_id': 'alice'})
    manager = WorkflowManager()
    intake_id = 'b03bbc72-3588-413c-a398-4d2da1efaa2c'
    mission = manager.create_mission('alice', 'Garden plan', 'garden', intake_id=intake_id)
    assert manager.create_mission('alice', 'Garden plan', 'garden', intake_id=intake_id) == mission
    with pytest.raises(ValueError):
        manager.create_mission('bob', 'Garden plan', 'garden', intake_id=intake_id)

    body = {
        'title': 'Review planting notes', 'mission': mission['id'], 'binder': 'garden',
        'intake_position': 0, 'due': '2026-12-18',
    }
    first = _create_workflow_task(tmp_path, body)['updated']
    retry = _create_workflow_task(tmp_path, body)
    assert first['due'] == '2026-12-18'
    assert retry['existing'] and retry['updated']['id'] == first['id']


@pytest.mark.asyncio
async def test_development_tasks_stay_out_of_user_reads_and_writes(tmp_path, monkeypatch):
    from app.api import tasker_api as api
    from app.flow.task_store import scan_tasker_boards

    monkeypatch.setattr(api, "default_tasker_dir", lambda: tmp_path)
    board = tmp_path / "engineering"
    board.mkdir()
    (board / "round.md").write_text(
        "---\nid: leaked\nsource: user\ntags: uengineering, round\n---\n# uEngineering round · ucore/1\n",
        encoding="utf-8",
    )
    assert api._find_task_file(tmp_path, "leaked") is None
    assert scan_tasker_boards(tmp_path)["boards"] == []
    for scope in ("user", "all"):
        response = await api.handle_workflow_tasks(make_mocked_request("GET", f"/api/workflow/tasks?scope={scope}"))
        assert json.loads(response.text)["tasks"] == []
    with pytest.raises(ValueError, match="uEngineering"):
        api._create_workflow_task(tmp_path, {"title": "Build feature", "board": "engineering"})


def test_workflow_run_carries_mission_id(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    manager = WorkflowManager()
    mission = manager.create_mission("alice", "Garden plan")
    manager.create_workflow("wf-1", "Workflow", [], owner="alice")
    manager.start_run(
        run_id="run-1",
        workflow_id="wf-1",
        workflow_name="Workflow",
        started_at="t0",
        owner="alice",
        mission_id=mission["id"],
    )
    assert manager.get_run("run-1", owner="alice")["mission_id"] == mission["id"]

    manager.save_run(
        "run-1", "wf-1", "Workflow", "t0", "t1", "completed", [],
        owner="alice", mission_id=mission["id"],
    )
    assert manager.get_run("run-1", owner="alice")["mission_id"] == mission["id"]
    assert manager.get_all_runs(owner="alice")[0]["mission_id"] == mission["id"]
    assert manager.get_run_history("wf-1", owner="alice")[0]["mission_id"] == mission["id"]

    manager.start_run(
        run_id="run-2",
        workflow_id="wf-1",
        workflow_name="Workflow",
        started_at="t0",
        owner="alice",
    )
    assert manager.get_run("run-2", owner="alice")["mission_id"] is None


def test_user_skill_usage_aggregates_runs_without_development_rows(tmp_path, monkeypatch):
    from app.skills import usage

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    usage.record("vault", "user", failed=False, duration_ms=14)
    usage.record("vault", "user", failed=True, duration_ms=21)
    usage.record("round", "developer", failed=False, duration_ms=10)
    assert usage.report() == [{"skill": "vault", "lane": "user", "runs": 2, "failures": 1, "duration_ms": 35}]
