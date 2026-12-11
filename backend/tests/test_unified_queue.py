"""A07/C07 unified Queue: receipt contract, bucket mapping, mission rules."""
from __future__ import annotations

import pytest

from app.services import unified_queue as uq

M1 = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
M2 = "c14ccd83-4699-524d-b5a9-5e3ecb2fbb3d"


@pytest.mark.parametrize("raw,bucket", [
    ("queued", "queued"), ("pending", "queued"), ("running", "executing"),
    ("completed", "completed"), ("success", "completed"), ("cancelled", "cancelled"),
    ("cancelling", "cancelled"), ("interrupted", "needs_attention"),
    ("timed_out", "needs_attention"), ("failed", "needs_attention"),
])
def test_workflow_bucket_mapping(raw, bucket):
    receipt = uq.normalize_workflow_run({
        "run_id": "r-1", "workflow_id": "wf-1", "workflow_name": "W",
        "status": raw, "started_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "", "steps": [], "mission_id": M1,
    })
    assert receipt["bucket"] == bucket and receipt["raw_state"] == raw
    assert receipt["kind"] == "workflow" and receipt["source_id"] == "r-1"
    assert receipt["mission_id"] == M1 and receipt["auto_retry"] is False


@pytest.mark.parametrize("raw,bucket", [
    ("pending", "queued"), ("scraping", "executing"),
    ("summarising", "executing"), ("saving", "executing"),
    ("completed", "completed"), ("cancelled", "cancelled"),
    ("failed", "needs_attention"),
])
def test_research_bucket_mapping(raw, bucket):
    receipt = uq.normalize_research_job({
        "id": "j-1", "url": "https://example.com", "binder": "research",
        "state": raw, "progress": 10, "attempts": 0, "mission_id": M1,
    })
    assert receipt["bucket"] == bucket and receipt["raw_state"] == raw
    assert receipt["source_id"] == "j-1" and receipt["mission_id"] == M1
    assert receipt["auto_retry"] is False  # mutating save step never auto-retries


@pytest.mark.parametrize("raw,bucket", [
    ("queued", "queued"), ("researching", "executing"), ("creating", "executing"),
    ("reviewing", "executing"), ("completed", "completed"),
    ("cancelled", "cancelled"), ("failed", "needs_attention"),
])
def test_roundtable_bucket_mapping(raw, bucket):
    receipt = uq.normalize_roundtable({
        "id": "rt-1", "goal": "Plan", "title": "Roundtable: Plan",
        "state": raw, "progress": 40, "attempts": 1, "mission_id": M1,
        "model": "local:small", "purpose": "project",
    })
    assert receipt["bucket"] == bucket and receipt["raw_state"] == raw
    assert receipt["kind"] == "roundtable" and receipt["source_id"] == "rt-1"
    assert receipt["detail_url"] == "/system?tab=assistant"
    # Explicit retry only below the cap; never auto-retry a partial draft.
    assert receipt["retry_safe"] is (raw in ("failed", "cancelled"))
    assert receipt["auto_retry"] is False


def test_roundtable_retry_safe_respects_attempts_cap():
    capped = uq.normalize_roundtable({
        "id": "rt-2", "goal": "G", "state": "failed", "attempts": 3,
        "mission_id": None,
    })
    assert capped["retry_safe"] is False
    assert "roundtable" in uq.KINDS


@pytest.mark.parametrize("raw,bucket", [
    ("queued", "queued"), ("pulling", "executing"), ("verifying", "executing"),
    ("completed", "completed"), ("cancelled", "cancelled"),
    ("failed", "needs_attention"),
])
def test_model_bucket_mapping(raw, bucket):
    receipt = uq.normalize_model_download({
        "id": "md-1", "model_ref": "m:1b", "title": "Download m:1b",
        "state": raw, "progress_pct": 40, "attempts": 1, "mission_id": M1,
    })
    assert receipt["bucket"] == bucket and receipt["raw_state"] == raw
    assert receipt["kind"] == "model-download" and receipt["source_id"] == "md-1"


def test_research_pending_with_retry_at_is_auto_retry():
    receipt = uq.normalize_research_job({
        "id": "j-2", "url": "https://example.com", "binder": "",
        "state": "pending", "attempts": 1,
        "retry_at": "2026-01-01T01:00:00+00:00", "mission_id": None,
    })
    assert receipt["bucket"] == "queued" and receipt["auto_retry"] is True
    assert receipt["next_retry_at"] == "2026-01-01T01:00:00+00:00"
    assert receipt["mission_id"] is None


def test_model_requeued_after_transient_failure_is_auto_retry():
    receipt = uq.normalize_model_download({
        "id": "md-2", "model_ref": "m:1b", "state": "queued",
        "error": "connection reset", "attempts": 1, "mission_id": M1,
    })
    assert receipt["auto_retry"] is True and receipt["retry_safe"] is False


def test_app_attempt_and_sync_projections():
    assert uq.normalize_app_attempt("demo-app", None) is None
    app = uq.normalize_app_attempt("demo-app", {
        "id": "demo-app", "attempted_at": "2026-01-01T00:00:00+00:00",
        "failed_step": "verify", "error": "digest mismatch", "mission_id": M1,
    })
    assert app["kind"] == "app" and app["bucket"] == "needs_attention"
    assert app["mission_id"] == M1 and app["auto_retry"] is False
    assert app["result_ref"]["failed_step"] == "verify"

    sync = uq.normalize_connection({
        "id": "conn-1", "provider": "apple",
        "health": {"state": "error", "error": "offline", "failures": 2,
                   "next_attempt": "2026-01-01T02:00:00+00:00"},
    })
    assert sync["kind"] == "sync" and sync["mission_id"] is None
    assert sync["bucket"] == "needs_attention" and sync["auto_retry"] is True

    held = uq.normalize_maintenance_job({
        "skill_id": "backup",
        "last_result": {"state": "held-uncertain", "timestamp": "2026-01-01T03:00:00+00:00"},
    }, retry_safe=False)
    assert held["bucket"] == "blocked" and held["auto_retry"] is False
    assert uq.normalize_maintenance_job({"skill_id": "backup"}) is None


@pytest.mark.asyncio
async def test_collect_mission_filter_is_explicit_only():
    queue = uq.UnifiedQueue(providers={
        "workflow": lambda limit: [
            {"run_id": "r-1", "workflow_id": "wf", "workflow_name": "W",
             "status": "running", "started_at": "2026-01-02T00:00:00+00:00",
             "finished_at": "", "steps": [], "mission_id": M1},
            {"run_id": "r-2", "workflow_id": "wf", "workflow_name": "W2",
             "status": "completed", "started_at": "2026-01-01T00:00:00+00:00",
             "finished_at": "2026-01-01T01:00:00+00:00", "steps": [], "mission_id": None},
        ],
        "model-download": lambda limit: [
            {"id": "md-1", "model_ref": "m:1b", "title": "Download m:1b",
             "state": "queued", "progress_pct": 0, "attempts": 0, "mission_id": M1,
             "created": "2026-01-03T00:00:00+00:00"},
        ],
        "sync:connection": lambda limit: [
            {"id": "conn-1", "provider": "apple", "health": {"state": "connected"}},
        ],
    })
    mine = await queue.collect(mission_id=M1)
    assert {r["source_id"] for r in mine} == {"r-1", "md-1"}
    assert all(r["mission_id"] == M1 for r in mine)
    assert await queue.collect(mission_id=M2) == []
    everything = await queue.collect()
    assert {r["source_id"] for r in everything} == {"r-1", "r-2", "md-1", "conn-1"}
    active = await queue.collect(active_only=True)
    assert {r["source_id"] for r in active} == {"r-1", "md-1"}


@pytest.mark.asyncio
async def test_failing_provider_does_not_blank_queue():
    def boom(limit):
        raise RuntimeError("store down")

    queue = uq.UnifiedQueue(providers={
        "workflow": boom,
        "research": lambda limit: [{
            "id": "j-9", "url": "https://example.com", "binder": "",
            "state": "pending", "attempts": 0, "mission_id": M1,
        }],
    })
    receipts = await queue.collect(mission_id=M1)
    assert [r["source_id"] for r in receipts] == ["j-9"]


@pytest.mark.asyncio
async def test_research_result_ref_carries_saved_mission_link():
    queue = uq.UnifiedQueue(providers={
        "research": lambda limit: [{
            "id": "j-3", "url": "https://example.com", "binder": "garden",
            "state": "completed", "attempts": 1, "mission_id": M1,
            "result": '{"file": "/vault/garden/x.md", "binder": "garden", '
                      '"mission_id": "%s"}' % M1,
        }],
    })
    [receipt] = await queue.collect(mission_id=M1)
    assert receipt["result_ref"]["file"] == "/vault/garden/x.md"
    assert receipt["result_ref"]["mission_id"] == M1


@pytest.mark.asyncio
async def test_queue_endpoint_mission_fixture(tmp_path, monkeypatch):
    """One explicit mission across workflow+research+model -> one response."""
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    from app.api import local_assistant_api, queue_api
    from app.api.research_api import get_queue as _research_get_queue
    from app.services import identity
    from app.services import local_assistant as service
    from app.services.identity import get_full_identity
    from app.services.model_download_jobs import ModelDownloadQueue
    from app.services.research_queue import ResearchQueue

    monkeypatch.setattr(service, "free_disk_bytes", lambda path=None: 10**12)
    monkeypatch.setattr(identity, "get_full_identity", lambda: {
        "authenticated": True, "active_profile_id": "alice",
        "active_profile": {"id": "alice", "role": "developer"},
    })
    monkeypatch.setattr(
        local_assistant_api, "active_assistant_profile",
        lambda request, capability="edit_preferences": ("alice", {}),
    )

    from app.core.settings import settings
    from app.services.workflow_manager import WorkflowManager
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    manager = WorkflowManager()
    manager.create_workflow("wf-1", "Workflow", [], owner="alice")
    manager.start_run(run_id="run-q1", workflow_id="wf-1", workflow_name="Workflow",
                      started_at="2026-01-01T00:00:00+00:00", owner="alice", mission_id=M1)
    manager.start_run(run_id="run-other", workflow_id="wf-1", workflow_name="Workflow",
                      started_at="2026-01-01T01:00:00+00:00", owner="alice")

    research = ResearchQueue(tmp_path / "research_queue.db")
    await research.enqueue(url="https://example.com", mission_id=M1)

    models = ModelDownloadQueue(tmp_path / "downloads.db")
    await models.enqueue("m:1b", mission_id=M1)

    app = web.Application()
    app["model_download_queue"] = models
    queue_api.register_queue_routes(app)
    # Research provider falls back to the API singleton; point it at our store.
    from app.api import research_api as _ra
    monkeypatch.setattr(_ra, "_queue", research)
    async with TestClient(TestServer(app)) as client:
        payload = await (await client.get(f"/api/queue?mission_id={M1}")).json()
        by_id = {job["source_id"]: job for job in payload["jobs"]}
        assert set(by_id) == {"run-q1", models.list_jobs()[0]["id"]} | {
            j["id"] for j in await research.list_jobs(mission_id=M1)
        }
        assert all(job["mission_id"] == M1 for job in payload["jobs"])
        assert {job["kind"] for job in payload["jobs"]} == {"workflow", "research", "model-download"}
        kinds = await (await client.get("/api/queue?kind=bogus")).json()
        assert "error" in kinds
        bad_limit = await client.get("/api/queue?limit=abc")
        assert bad_limit.status == 400
        bad_mission = await client.get("/api/queue?mission_id=not-a-uuid")
        assert bad_mission.status == 400
        everything = await (await client.get("/api/queue")).json()
        assert everything["count"] >= 3

@pytest.mark.parametrize("raw,bucket", [
    ("queued", "queued"), ("preparing", "executing"), ("running", "executing"),
    ("cancelling", "executing"), ("completed", "completed"), ("cancelled", "cancelled"),
    ("failed", "needs_attention"), ("timed_out", "needs_attention"),
])
def test_app_run_bucket_mapping(raw, bucket):
    receipt = uq.normalize_app_run({
        "id": "run-1", "app_id": "demo-app", "title": "Run Demo App",
        "state": raw, "attempts": 1, "mission_id": M1, "image": "example.test/demo@sha256:" + "a" * 64,
        "network": "none", "credentials": ["DEMO_TOKEN"], "container_name": "ucore-apprun-run-1",
        "created": "2026-01-01T00:00:00+00:00", "receipt": {"log_truncated": False, "outputs": [{"path": "result.txt"}]},
    })
    assert receipt["bucket"] == bucket and receipt["raw_state"] == raw
    assert receipt["kind"] == "app-run" and receipt["source_id"] == "run-1"
    assert receipt["mission_id"] == M1 and receipt["auto_retry"] is False
    assert receipt["result_ref"]["app_id"] == "demo-app"
    assert receipt["result_ref"]["credentials"] == ["DEMO_TOKEN"]
    assert "app-run" in uq.KINDS


def test_app_run_retry_safe_respects_attempts_cap():
    capped = uq.normalize_app_run({"id": "run-2", "app_id": "demo-app", "state": "failed", "attempts": 3, "mission_id": None})
    assert capped["retry_safe"] is False


@pytest.mark.asyncio
async def test_app_run_mission_filter_is_explicit_only():
    queue = uq.UnifiedQueue(providers={
        "app-run": lambda limit: [
            {"id": "run-mine", "app_id": "demo-app", "state": "running", "attempts": 1, "mission_id": M1},
            {"id": "run-other", "app_id": "demo-app", "state": "failed", "attempts": 1, "mission_id": None},
        ],
        "app": lambda limit: [
            {"app_id": "demo-app", "attempt": {"id": "demo-app", "attempted_at": "2026-01-01T00:00:00+00:00", "failed_step": "verify", "error": "digest mismatch", "mission_id": M1}, "install_root": "/tmp/apps/demo-app"},
        ],
    })
    mine = await queue.collect(mission_id=M1)
    assert {r["source_id"] for r in mine} == {"run-mine", "demo-app"}
    assert {r["kind"] for r in mine} == {"app-run", "app"}
    by_kind = await queue.collect(kind="app-run")
    assert {r["source_id"] for r in by_kind} == {"run-mine", "run-other"}


@pytest.mark.parametrize("raw,bucket", [
    ("queued", "queued"), ("inventoring", "executing"), ("normalizing", "executing"),
    ("classifying", "executing"), ("reconciling", "executing"), ("validating", "executing"),
    ("completed", "completed"), ("cancelled", "cancelled"), ("failed", "needs_attention"),
])
def test_curation_bucket_mapping(raw, bucket):
    receipt = uq.normalize_curation({
        "id": "cur-1", "title": "Curation: 2 item(s)", "state": raw,
        "attempts": 1, "mission_id": M1, "dry_run": True, "items": 2,
        "stages_completed": ["inventory"], "report": {"digest": "d" * 64},
        "created": "2026-01-01T00:00:00+00:00",
    })
    assert receipt["bucket"] == bucket and receipt["raw_state"] == raw
    assert receipt["kind"] == "curation" and receipt["source_id"] == "cur-1"
    assert receipt["mission_id"] == M1 and receipt["auto_retry"] is False
    assert receipt["result_ref"]["dry_run"] is True
    assert receipt["result_ref"]["stages_completed"] == 1
    assert receipt["result_ref"]["digest"] == "d" * 64
    assert "curation" in uq.KINDS


def test_curation_retry_safe_respects_attempts_cap():
    capped = uq.normalize_curation({"id": "cur-2", "state": "failed", "attempts": 3, "mission_id": None})
    assert capped["retry_safe"] is False
    retryable = uq.normalize_curation({"id": "cur-3", "state": "cancelled", "attempts": 1, "mission_id": None})
    assert retryable["retry_safe"] is True and retryable["auto_retry"] is False


@pytest.mark.asyncio
async def test_curation_mission_filter_is_explicit_only():
    queue = uq.UnifiedQueue(curation_provider=lambda limit: [
        {"id": "cur-mine", "state": "validating", "attempts": 1, "mission_id": M1},
        {"id": "cur-other", "state": "failed", "attempts": 1, "mission_id": None},
    ])
    mine = await queue.collect(mission_id=M1)
    assert [r["source_id"] for r in mine] == ["cur-mine"]
    by_kind = await queue.collect(kind="curation")
    assert {r["source_id"] for r in by_kind} == {"cur-mine", "cur-other"}
