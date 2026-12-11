from __future__ import annotations

import pytest

from app.models.snack import SnackPriority, SnackType
from app.services import cogsend_snacks
from app.services.snackbar_orchestrator import SnackbarOrchestrator
from app.services.social_task_template import render_social_task, schedule_payload


def test_queue_schedule_snack_carries_no_credentials():
    orchestrator = SnackbarOrchestrator(persist=False)
    snack = cogsend_snacks.queue_cogsend_snack(
        orchestrator,
        cogsend_snacks.SCHEDULE_SNACK,
        workspace="fred-porter",
        feed_id="feed-1",
        run_at="2026-12-12T09:00:00Z",
        connection_ids=["conn-1"],
        task_id="task-1",
        cronova_run="cron-9",
        priority=SnackPriority.HIGH,
    )
    assert snack.type is SnackType.TASK
    assert snack.content["action"] == "feed-schedule"
    assert snack.content["workspace"] == "fred-porter"
    assert "key" not in str(snack.content).lower()
    assert orchestrator.pending_count() == 1


def test_queue_schedule_snack_requires_feed_and_run_at():
    orchestrator = SnackbarOrchestrator(persist=False)
    with pytest.raises(ValueError):
        cogsend_snacks.queue_cogsend_snack(
            orchestrator, cogsend_snacks.SCHEDULE_SNACK, workspace="fred-porter"
        )


def test_execute_snack_posts_to_workspace_action(monkeypatch):
    calls = []

    def fake_post(workspace, action, body):
        calls.append((workspace, action, body))
        return {"draft_id": "draft-1"}

    monkeypatch.setattr(cogsend_snacks, "_post_action", fake_post)
    orchestrator = SnackbarOrchestrator(persist=False)
    snack = cogsend_snacks.queue_cogsend_snack(
        orchestrator,
        cogsend_snacks.SCHEDULE_SNACK,
        workspace="fred-porter",
        feed_id="feed-1",
        run_at="2026-12-12T09:00:00Z",
        connection_ids=["conn-1"],
    )
    result = cogsend_snacks.execute_cogsend_snack(snack)
    assert result == {"draft_id": "draft-1"}
    assert calls[0][0] == "fred-porter"
    assert calls[0][1] == "feed-schedule"
    assert calls[0][2]["feed_id"] == "feed-1"


def test_social_task_template_links_feed_workspace_and_due():
    rendered = render_social_task(
        title="Opening night post",
        workspace="fred-porter",
        feed_id="feed-1",
        run_at="2026-12-12T09:00:00Z",
        connection_ids=["conn-1"],
        task_id="task-1",
    )
    assert "feed_id: feed-1" in rendered
    assert "workspace: fred-porter" in rendered
    assert "2026-12-12T09:00:00Z" in rendered
    payload = schedule_payload(
        workspace="fred-porter",
        feed_id="feed-1",
        run_at="2026-12-12T09:00:00Z",
        connection_ids=["conn-1"],
        task_id="task-1",
        cronova_run="cron-9",
    )
    assert payload["cronova_run"] == "cron-9"
