"""Durable model-download jobs: enqueue→progress→complete, recovery, cancel, floors."""
from __future__ import annotations

import asyncio
import json
import sqlite3

import pytest

from app.services import local_assistant as service
from app.services.model_download_jobs import ModelDownloadQueue


@pytest.fixture()
def queue(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "free_disk_bytes", lambda path=None: 10**12)
    return ModelDownloadQueue(tmp_path / "downloads.db")


def mock_pull(monkeypatch, events_by_model=None, *, delay=0.0):
    async def pull_events(name):
        for event in (events_by_model or {}).get(name, [{"status": "success"}]):
            if delay:
                await asyncio.sleep(delay)
            yield json.dumps(event)

    monkeypatch.setattr(service, "pull_events", pull_events)


def mock_inventory(monkeypatch, rows):
    async def inventory():
        return {"models": rows}

    monkeypatch.setattr(service, "inventory", inventory)


@pytest.mark.asyncio
async def test_enqueue_progress_complete(queue, monkeypatch):
    mock_pull(monkeypatch, {"m:1b": [
        {"status": "downloading", "completed": 50, "total": 100},
        {"status": "success"},
    ]})
    mock_inventory(monkeypatch, [{"name": "m:1b", "digest": "deadbeef"}])

    job = await queue.enqueue("m:1b")
    assert job["state"] == "queued" and job["kind"] == "model-download"
    assert job["source_id"] == job["id"] and job["title"] == "Download m:1b"
    with pytest.raises(ValueError, match="already active"):
        await queue.enqueue("m:1b")

    done = await queue.process_next()
    assert done["state"] == "completed" and done["progress_pct"] == 100
    assert done["digest_after"] == "deadbeef" and done["bytes_done"] == 50


@pytest.mark.asyncio
async def test_restart_recovery_requeues_pulling_job(tmp_path, monkeypatch):
    db = tmp_path / "downloads.db"
    monkeypatch.setattr(service, "free_disk_bytes", lambda path=None: 10**12)
    first = ModelDownloadQueue(db)
    job = await first.enqueue("m:2b")
    first._conn.execute(
        "UPDATE model_download_jobs SET state='pulling', attempts=1 WHERE id=?", (job["id"],)
    )
    first._conn.commit()
    first._conn.close()

    mock_pull(monkeypatch, {"m:2b": [{"status": "success"}]})
    mock_inventory(monkeypatch, [{"name": "m:2b", "digest": "cafe"}])
    reopened = ModelDownloadQueue(db)
    await reopened.start()
    try:
        await asyncio.sleep(0.05)
        recovered = reopened.get(job["id"])
        assert recovered["state"] == "completed" and recovered["digest_after"] == "cafe"
        assert recovered["attempts"] == 2
    finally:
        await reopened.stop()


@pytest.mark.asyncio
async def test_cancel_marks_job_and_stops_pull(queue, monkeypatch):
    mock_pull(monkeypatch, {"m:3b": [
        {"status": "downloading", "completed": 10, "total": 100},
        {"status": "success"},
    ]}, delay=0.2)
    mock_inventory(monkeypatch, [{"name": "m:3b", "digest": "x"}])
    job = await queue.enqueue("m:3b")
    task = asyncio.create_task(queue.process_next())
    await asyncio.sleep(0.05)
    cancelled = await queue.cancel(job["id"])
    assert cancelled["state"] == "cancelled"
    await task
    assert queue.get(job["id"])["state"] == "cancelled"


@pytest.mark.asyncio
async def test_disk_floor_refuses_enqueue(queue, monkeypatch):
    monkeypatch.setattr(service, "free_disk_bytes", lambda path=None: 1024**3)
    monkeypatch.setattr(service, "model_policy", lambda: {"min_free_disk_gb": 20})
    with pytest.raises(ValueError, match="below the 20 GB floor"):
        await queue.enqueue("m:9b")


@pytest.mark.asyncio
async def test_verify_absent_after_success_fails_after_retries(queue, monkeypatch):
    mock_pull(monkeypatch, {"m:4b": [{"status": "success"}]})
    mock_inventory(monkeypatch, [])
    job = await queue.enqueue("m:4b")
    first = await queue.process_next()
    assert first["state"] == "queued"
    second = await queue.process_next()
    assert second["state"] == "queued"
    third = await queue.process_next()
    assert third["state"] == "failed" and "did not appear" in third["error"]


@pytest.mark.asyncio
async def test_pull_job_api_survives_without_stream(queue, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    from app.api import local_assistant_api as api

    mock_pull(monkeypatch, {"m:5b": [{"status": "success"}]})
    mock_inventory(monkeypatch, [{"name": "m:5b", "digest": "beef"}])
    monkeypatch.setattr(api, "active_assistant_profile", lambda request, capability="edit_preferences": ("owner", {}))

    app = web.Application()
    app["model_download_queue"] = queue
    api.register(app)
    async with TestClient(TestServer(app)) as client:
        created = await client.post(
            "/api/assistant/models/pull", json={"model": "m:5b", "confirm": True}
        )
        assert created.status == 202
        job_id = (await created.json())["job_id"]
        await queue.process_next()  # panel disconnect would not matter: job is durable
        status = await (await client.get(f"/api/assistant/models/pull/{job_id}")).json()
        assert status["state"] == "completed" and status["digest_after"] == "beef"
        active = await (await client.get("/api/assistant/models/pull?active=1")).json()
        assert active["jobs"] == []
        assert sqlite3.connect(str(queue.db_path)).execute(
            "SELECT count(*) FROM model_download_jobs WHERE state='completed'"
        ).fetchone()[0] == 1


MISSION = "b03bbc72-3588-413c-a398-4d2da1efaa2c"


@pytest.mark.asyncio
async def test_mission_id_preserved_through_retry_cancel_and_restart(queue, tmp_path, monkeypatch):
    mock_pull(monkeypatch, {"m:2b": [{"status": "success"}]})
    mock_inventory(monkeypatch, [])  # verify-absent -> transient retry, stays queued
    job = await queue.enqueue("m:2b", mission_id=MISSION)
    assert job["mission_id"] == MISSION and job["state"] == "queued"
    retried = await queue.process_next()
    assert retried["state"] == "queued" and retried["mission_id"] == MISSION
    assert [j["id"] for j in queue.list_jobs(mission_id=MISSION)] == [job["id"]]
    assert queue.list_jobs(mission_id="c14ccd83-4699-524d-b5a9-5e3ecb2fbb3d") == []
    cancelled = await queue.cancel(job["id"])
    assert cancelled["state"] == "cancelled" and cancelled["mission_id"] == MISSION
    # Restart recovery over the same DB keeps the explicit mission.
    reopened = ModelDownloadQueue(queue.db_path)
    assert reopened.get(job["id"])["mission_id"] == MISSION


@pytest.mark.asyncio
async def test_pull_job_api_validates_mission_id(queue, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    from app.api import local_assistant_api as api

    monkeypatch.setattr(api, "active_assistant_profile", lambda request, capability="edit_preferences": ("owner", {}))
    app = web.Application()
    app["model_download_queue"] = queue
    api.register(app)
    async with TestClient(TestServer(app)) as client:
        bad = await client.post("/api/assistant/models/pull", json={
            "model": "m:3b", "confirm": True, "mission_id": "not-a-uuid",
        })
        assert bad.status == 400
        ok = await client.post("/api/assistant/models/pull", json={
            "model": "m:3b", "confirm": True, "mission_id": MISSION,
        })
        assert ok.status == 202
        assert (await ok.json())["mission_id"] == MISSION
        listed = await (await client.get(f"/api/assistant/models/pull?mission_id={MISSION}")).json()
        assert [j["mission_id"] for j in listed["jobs"]] == [MISSION]
