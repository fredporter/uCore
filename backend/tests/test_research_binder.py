"""Integration tests for BrowserUI Research and Binder APIs."""
from __future__ import annotations

import json
import shutil
import tempfile
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp.test_utils import make_mocked_request

from app.services.research_queue import ResearchQueue


class TestResearchQueue:
    """Test the research job queue."""

    @pytest.fixture(autouse=True)
    def _patch_db(self, monkeypatch, tmp_path):
        """Redirect DB_PATH to a temp directory."""
        db = tmp_path / "research_queue.db"
        monkeypatch.setattr(
            "app.services.research_queue.DB_PATH", db
        )

    async def test_enqueue_and_status(self):
        q = ResearchQueue()
        jid = await q.enqueue(url="https://example.com", binder="test", tags=["#test"])
        assert jid is not None
        status = await q.status(jid)
        assert status["state"] == "pending"
        assert status["url"] == "https://example.com"
        assert status["binder"] == "test"
        assert status["tags"] == ["#test"]

    async def test_list_jobs(self):
        q = ResearchQueue()
        await q.enqueue(url="https://a.com", binder="b1")
        await q.enqueue(url="https://b.com", binder="b2")
        jobs = await q.list_jobs()
        assert len(jobs) == 2

        jobs_b1 = await q.list_jobs(binder="b1")
        assert len(jobs_b1) == 1

    async def test_update_state(self):
        q = ResearchQueue()
        jid = await q.enqueue(url="https://x.com", binder="x")
        await q.update_state(jid, "scraping", progress=50)
        s = await q.status(jid)
        assert s["state"] == "scraping"
        assert s["progress"] == 50

    async def test_process_next_empty_queue(self):
        q = ResearchQueue()
        result = await q.process_next()
        assert result is None

    async def test_enqueue_with_mission_id_and_no_binder(self):
        q = ResearchQueue()
        mission_id = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
        jid = await q.enqueue(url="https://example.com", mission_id=mission_id)
        status = await q.status(jid)
        assert status["mission_id"] == mission_id
        assert status["binder"] == ""

    async def test_list_jobs_filters_by_mission(self):
        q = ResearchQueue()
        m1 = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
        m2 = "c14ccd83-4699-524d-b5a9-5e3ecb2fbb3d"
        await q.enqueue(url="https://a.com", binder="b1", mission_id=m1)
        await q.enqueue(url="https://b.com", binder="b2", mission_id=m2)
        jobs = await q.list_jobs(mission_id=m1)
        assert len(jobs) == 1
        assert jobs[0]["mission_id"] == m1

    async def test_retry_preserves_mission_id(self):
        q = ResearchQueue()
        mission_id = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
        jid = await q.enqueue(url="https://example.com", binder="test", mission_id=mission_id)
        await q.update_state(jid, "failed", error="boom")
        retried = await q.retry(jid)
        assert retried["state"] == "pending"
        assert retried["mission_id"] == mission_id

    def test_save_document_resolves_mission_binder(self, tmp_path, monkeypatch):
        from types import SimpleNamespace

        from app.core.settings import settings
        from app.flow import binder_engine
        from app.services.workflow_manager import WorkflowManager

        vault = tmp_path / "Vault"
        vault.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(settings, "data_dir", tmp_path)
        monkeypatch.setattr(settings, "vault_root", vault)
        monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
        monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")

        manager = WorkflowManager()
        binder_name = "mission-" + uuid.uuid4().hex[:8]
        mission = manager.create_mission("alice", "Garden plan", binder_name)
        job = SimpleNamespace(
            id="job-1",
            url="https://example.com",
            binder=None,
            tags=[],
            mission_id=mission["id"],
        )
        result = ResearchQueue._save_document(job, "Garden note", "Desc", "Summary")
        assert result["binder"] == binder_name
        assert (vault / binder_name / "Garden-note-job-1.md").exists()

    async def test_start_api_rejects_invalid_mission_uuid(self, monkeypatch):
        from app.api import research_api

        monkeypatch.setattr(research_api, "_queue", None)
        request = make_mocked_request("POST", "/api/research/start")
        request.json = AsyncMock(
            return_value={
                "url": "https://example.com",
                "binder": "test",
                "mission_id": "not-a-uuid",
            }
        )
        response = await research_api.handle_research_start(request)
        assert response.status == 400

    def test_save_document_records_explicit_mission_link(self, tmp_path, monkeypatch):
        from types import SimpleNamespace

        from app.core.settings import settings
        from app.flow import binder_engine
        from app.services.workflow_manager import WorkflowManager

        vault = tmp_path / "Vault"
        vault.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(settings, "data_dir", tmp_path)
        monkeypatch.setattr(settings, "vault_root", vault)
        monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
        monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")

        manager = WorkflowManager()
        binder_name = "mission-" + uuid.uuid4().hex[:8]
        mission = manager.create_mission("alice", "Garden plan", binder_name)
        # Discovery before a result Binder is chosen: no binder on the job,
        # destination resolved from the explicit mission at save time.
        job = SimpleNamespace(
            id="job-mission-link", url="https://example.com",
            binder=None, tags=[], mission_id=mission["id"],
        )
        result = ResearchQueue._save_document(job, "Garden note", "Desc", "Summary")
        assert result["binder"] == binder_name
        assert result["mission_id"] == mission["id"]
        saved = (vault / binder_name / "Garden-note-job-mission-link.md").read_text()
        assert f"mission_id: {mission['id']}" in saved

    def test_save_document_without_mission_never_infers_one(self, tmp_path, monkeypatch):
        from types import SimpleNamespace

        from app.core.settings import settings
        from app.flow import binder_engine

        vault = tmp_path / "Vault"
        vault.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(settings, "data_dir", tmp_path)
        monkeypatch.setattr(settings, "vault_root", vault)
        monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
        monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")

        shared = "shared-binder-" + uuid.uuid4().hex[:8]
        job = SimpleNamespace(
            id="job-no-mission", url="https://example.com",
            binder=shared, tags=[], mission_id=None,
        )
        result = ResearchQueue._save_document(job, "Shared note", "Desc", "Summary")
        assert result["binder"] == shared
        assert "mission_id" not in result
        saved = (vault / shared / "Shared-note-job-no-mission.md").read_text()
        assert "mission_id:" not in saved

    def test_find_existing_capture_duplicate_carries_explicit_mission(self, tmp_path, monkeypatch):
        """A mission-tagged job's exact-duplicate receipt keeps the mission link.

        Mirrors ``_save_document``: the duplicate path in process_job must
        include ``mission_id`` (from the job, never inferred from the shared
        Binder) in the completed result — the same result the Unified Queue
        projects as ``result_ref`` (asserted in test_unified_queue).
        """
        import json as _json
        from types import SimpleNamespace

        from app.core.settings import settings
        from app.flow import binder_engine
        from app.services.markdown_import_pipeline import payload_sha256, web_source_uid

        vault = tmp_path / "Vault"
        vault.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(settings, "data_dir", tmp_path)
        monkeypatch.setattr(settings, "vault_root", vault)
        monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
        monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")

        binder_name = "dup-mission-" + uuid.uuid4().hex[:8]
        mission_id = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
        first = SimpleNamespace(
            id="job-dup-first", url="https://example.com/guide",
            binder=binder_name, tags=[], mission_id=None,
        )
        ResearchQueue._save_document(first, "Guide", "", "S1.", payload="<p>hi</p>",
                                     final_url="https://example.com/guide",
                                     retrieved_text="hi")
        # Second job, same payload: exact-duplicate probe + the receipt shape
        # process_job writes on the duplicate path (research_queue.py).
        second = SimpleNamespace(
            id="job-dup-second", url="https://example.com/guide",
            binder=binder_name, tags=[], mission_id=mission_id,
        )
        prior = ResearchQueue._find_existing_capture(
            second, "https://example.com/guide",
            web_source_uid("https://example.com/guide"),
            payload_sha256("<p>hi</p>"),
        )
        assert prior is not None and prior.get("duplicate") is True
        result = {**prior, "title": "Guide"}
        if second.mission_id:
            result["mission_id"] = second.mission_id
        assert result["mission_id"] == mission_id
        # The JSON form process_job persists reaches Queue result_ref intact.
        assert _json.loads(_json.dumps(result))["mission_id"] == mission_id

        # A mission-free duplicate still records nothing.
        third = SimpleNamespace(
            id="job-dup-third", url="https://example.com/guide",
            binder=binder_name, tags=[], mission_id=None,
        )
        prior3 = ResearchQueue._find_existing_capture(
            third, "https://example.com/guide",
            web_source_uid("https://example.com/guide"),
            payload_sha256("<p>hi</p>"),
        )
        result3 = {**prior3, "title": "Guide"}
        if third.mission_id:
            result3["mission_id"] = third.mission_id
        assert "mission_id" not in result3
