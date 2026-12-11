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
