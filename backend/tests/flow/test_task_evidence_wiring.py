"""Evidence wiring: task updates append a trail, HTTP views expose it read-only."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

from app.api import tasker_api
from app.flow import task_evidence
from app.flow.evidence_routes import handle_evidence_summary, handle_task_evidence
from app.flow.task_evidence import append, read
from app.flow.task_store import write_task_markdown


@pytest.fixture(autouse=True)
def evidence_root(monkeypatch, tmp_path: Path) -> Path:
    root = tmp_path / "evidence"
    monkeypatch.setenv("UFLOW_EVIDENCE_DIR", str(root))
    return root


def _seed(tmp_path: Path, task_id: str = "stable-task") -> dict:
    return write_task_markdown(
        title="Water the plants",
        board="inbox",
        status="todo",
        source_id=task_id,
        metadata={"id": task_id, "mission": "garden"},
        tasker_dir=str(tmp_path),
    )


def test_status_change_appends_evidence(tmp_path: Path, evidence_root: Path):
    _seed(tmp_path)
    tasker_api._update_task_file(
        base=tmp_path, task_id="stable-task", patch={"status": "in-progress"}
    )

    records = read("stable-task")
    assert len(records) == 1
    assert records[0]["kind"] == "status"
    assert "todo → in-progress" in records[0]["title"]
    assert records[0]["actor"] == "system"


def test_unrelated_update_appends_nothing(tmp_path: Path, evidence_root: Path):
    _seed(tmp_path)
    tasker_api._update_task_file(
        base=tmp_path, task_id="stable-task", patch={"binder": ""}
    )
    assert read("stable-task") == []


def test_status_change_survives_a_task_file_rename(tmp_path: Path, evidence_root: Path):
    """A status change renames the .md; the trail stays keyed by the stable id."""
    _seed(tmp_path)
    tasker_api._update_task_file(
        base=tmp_path, task_id="stable-task", patch={"status": "completed"}
    )

    markdown = sorted(path.name for path in tmp_path.rglob("*.md"))
    assert markdown == ["completed-water-the-plants-stable-task.md"]
    assert read("stable-task")[0]["title"].startswith("status todo → completed")


def test_evidence_failure_never_blocks_a_task_write(
    tmp_path: Path, evidence_root: Path, monkeypatch
):
    _seed(tmp_path)

    def explode(*_args, **_kwargs):
        raise RuntimeError("simulated disk failure")

    monkeypatch.setattr(task_evidence, "record_status_change", explode)
    updated = tasker_api._update_task_file(
        base=tmp_path, task_id="stable-task", patch={"status": "in-progress"}
    )
    assert updated["updated"]["status"] == "in-progress"


class EvidenceAPITest(AioHTTPTestCase):
    async def get_application(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        os.environ["UFLOW_EVIDENCE_DIR"] = self._tmp.name
        self.addCleanup(os.environ.pop, "UFLOW_EVIDENCE_DIR", None)
        append("api-task", kind="note", title="hello from the api")

        app = web.Application()
        app.router.add_get(
            "/api/workflow/tasks/evidence-summary", handle_evidence_summary
        )
        app.router.add_get(
            "/api/workflow/tasks/{task_id}/evidence", handle_task_evidence
        )
        return app

    async def test_evidence_returns_records(self):
        response = await self.client.get("/api/workflow/tasks/api-task/evidence")
        assert response.status == 200
        payload = await response.json()
        assert payload["count"] == 1
        assert payload["records"][0]["title"] == "hello from the api"

    async def test_non_numeric_limit_is_rejected(self):
        response = await self.client.get(
            "/api/workflow/tasks/api-task/evidence?limit=soon"
        )
        assert response.status == 400

    async def test_invalid_task_id_is_rejected(self):
        response = await self.client.get(
            "/api/workflow/tasks/api%20task/evidence"
        )
        assert response.status == 400

    async def test_summary_returns_newest_line(self):
        response = await self.client.get(
            "/api/workflow/tasks/evidence-summary?ids=api-task,missing-task"
        )
        assert response.status == 200
        payload = await response.json()
        assert payload["count"] == 2
        assert payload["summaries"]["api-task"]["title"] == "hello from the api"
        assert payload["summaries"]["missing-task"] is None

    async def test_summary_requires_ids(self):
        response = await self.client.get("/api/workflow/tasks/evidence-summary")
        assert response.status == 400
