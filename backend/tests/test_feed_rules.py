import sqlite3
from pathlib import Path

import pytest

from app.services.feed_rules import evaluate_feed_rules, load_feed_rules
from app.services.feed_store import FeedServer
from app.services.feed_workflow import project_execution_result


def test_rules_match_source_content_and_importance(tmp_path: Path):
    config = tmp_path / "rules.yaml"
    config.write_text(
        """auto_execute: false
rules:
  - id: follow-up
    enabled: true
    match:
      sources: [mail]
      contains: [follow up]
      min_importance: 0.5
    action:
      type: propose-task
      board: inbox
      priority: high
""",
        encoding="utf-8",
    )
    rules, metadata = load_feed_rules(config)
    proposals = evaluate_feed_rules(
        [
            {"id": 1, "source": "mail", "title": "Please follow up", "content": "", "importance": 0.8},
            {"id": 2, "source": "mail", "title": "Newsletter", "content": "", "importance": 0.8},
        ],
        rules,
    )

    assert metadata["auto_execute"] is False
    assert [proposal["activity_id"] for proposal in proposals] == [1]
    assert proposals[0]["priority"] == "high"


def test_example_rules_are_discoverable():
    rules, metadata = load_feed_rules()

    assert rules
    assert metadata["auto_execute"] is False


def test_proposals_and_context_are_durable(tmp_path: Path):
    path = tmp_path / "activity.db"
    store = FeedServer(str(path))
    store.update_context({"active_project": "Alpha", "active_binder": "Research"})
    proposal = store.upsert_rule_proposal({
        "rule_id": "follow-up", "activity_id": 7, "action": "create-task",
        "payload": {"binder": "Research"}, "permission": "workflow.write",
        "confirmation_required": True,
    })
    store.close()

    reopened = FeedServer(str(path))
    assert reopened.get_context()["active_project"] == "Alpha"
    assert reopened.list_rule_proposals("pending")[0]["id"] == proposal["id"]
    assert reopened.list_rule_proposals("pending")[0]["confirmation_required"] == 1


def test_existing_activity_database_is_migrated(tmp_path: Path):
    path = tmp_path / "activity.db"
    connection = sqlite3.connect(path)
    connection.execute("""CREATE TABLE user_activity (
        id INTEGER PRIMARY KEY, source TEXT, type TEXT, title TEXT, content TEXT,
        url TEXT, contact_id INTEGER, context_id INTEGER, timestamp DATETIME,
        importance REAL, processed BOOLEAN, metadata JSON
    )""")
    connection.execute("""CREATE TABLE source_sync_runtime (
        source TEXT PRIMARY KEY, interval_seconds INTEGER, paused BOOLEAN,
        last_run DATETIME, next_run DATETIME, cursor TEXT, imported_count INTEGER,
        failure_count INTEGER, last_error TEXT, updated_at DATETIME
    )""")
    connection.commit()
    connection.close()

    store = FeedServer(str(path))
    activity_columns = {row[1] for row in store._conn.execute("PRAGMA table_info(user_activity)")}
    runtime_columns = {row[1] for row in store._conn.execute("PRAGMA table_info(source_sync_runtime)")}
    assert "external_id" in activity_columns
    assert "automation_authorized" in runtime_columns
    assert store.get_context()["id"] == 1


@pytest.mark.asyncio
async def test_execution_result_projects_to_feed_and_task_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    tasker = tmp_path / "tasks"
    task = tasker / "inbox" / "todo-review-feed-1.md"
    task.parent.mkdir(parents=True)
    task.write_text("---\nid: todo-review-feed-1\nstatus: in-progress\n---\n\n# Review\n", encoding="utf-8")
    monkeypatch.setattr("app.services.feed_workflow.default_tasker_dir", lambda: tasker)
    feed = FeedServer(str(tmp_path / "activity.db"))

    projected = await project_execution_result(
        feed, kind="skill", executable_id="ask_vault", status="completed",
        result={"success": True}, task_id="todo-review-feed-1", project_id="Research",
    )

    assert projected["task_path"] == str(task)
    assert "skill:ask_vault · completed" in task.read_text(encoding="utf-8")
    rows = await feed.query_feed(source="workflow")
    assert rows[0]["type"] == "execution-result"
