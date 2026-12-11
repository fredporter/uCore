"""K10 S2 durable curation queue: per-stage persistence, resume, cancel.

Roots point at a ``tmp_path`` mini-vault; a ``stage_hook`` seam simulates
slow stages deterministically (no wall-clock races).
"""
from __future__ import annotations

import asyncio
import json
import uuid

import pytest

from app.services.curation_pipeline import CurationQueue, CurationRefused

MISSION = "b03bbc72-3588-413c-a398-4d2da1efaa2c"


@pytest.fixture()
def vaults(tmp_path):
    user = tmp_path / "vault"
    shared = tmp_path / "shared"
    user.mkdir()
    shared.mkdir()
    (user / "a.md").write_text("---\ntitle: A\nlicence: CC-BY-4.0\n---\n\n# A\n\nBody.\n", encoding="utf-8")
    (user / "b.md").write_text("# B\n\nNo frontmatter licence.\n", encoding="utf-8")
    return {"user": user, "shared": shared}


REFS = [{"root": "user", "path": "a.md"}, {"root": "user", "path": "b.md"}]


@pytest.fixture()
def queue(tmp_path, vaults):
    return CurationQueue(tmp_path / "curation.db", roots=vaults)


@pytest.mark.asyncio
async def test_enqueue_process_completes(queue):
    job = await queue.enqueue(REFS, mission_id=MISSION)
    assert job["state"] == "queued" and job["kind"] == "curation"
    uuid.UUID(job["id"])
    assert job["dry_run"] is True and job["mission_id"] == MISSION
    assert job["saved"] is False and job["knowledge_layer"] == "personal-proposal"
    done = await queue.process_next()
    assert done["state"] == "completed" and done["progress"] == 100
    assert done["stages_completed"] == ["inventory", "normalize", "classify", "reconcile", "validate"]
    assert done["report"]["schema"] == "ucore.curation/1"
    assert done["report"]["summary"]["items"] == 2
    assert done["diff"]
    assert queue.get(job["id"])["mission_id"] == MISSION


@pytest.mark.asyncio
async def test_dry_run_false_refused(queue):
    with pytest.raises(CurationRefused, match="dry-run only"):
        await queue.enqueue(REFS, dry_run=False)
    assert queue.list_jobs() == []


@pytest.mark.asyncio
async def test_enqueue_refuses_unsafe_refs(queue):
    with pytest.raises(CurationRefused, match="traversal"):
        await queue.enqueue([{"root": "user", "path": "../x.md"}])
    assert queue.list_jobs() == []


@pytest.mark.asyncio
async def test_invalid_mission_refused(queue):
    with pytest.raises(ValueError, match="Invalid mission"):
        await queue.enqueue(REFS, mission_id="not-a-uuid")


@pytest.mark.asyncio
async def test_cancel_mid_batch_keeps_partial_stages(tmp_path, vaults):
    release = asyncio.Event()
    entered = asyncio.Event()

    async def hook(stage, job_id):
        if stage == "classify":
            entered.set()
            await release.wait()

    queue = CurationQueue(tmp_path / "cur.db", roots=vaults, stage_hook=hook)
    job = await queue.enqueue(REFS)
    task = asyncio.create_task(queue.process_next())
    await asyncio.wait_for(entered.wait(), timeout=5)
    cancelled = await queue.cancel(job["id"])
    release.set()
    await task
    assert cancelled["state"] == "cancelled"
    stored = queue.get(job["id"])
    assert stored["state"] == "cancelled"
    assert stored["stages_completed"] == ["inventory", "normalize"]
    assert stored["report"] is None


@pytest.mark.asyncio
async def test_kill_reopen_resumes_at_first_missing_stage(tmp_path, vaults):
    db = tmp_path / "cur.db"
    queue = CurationQueue(db, roots=vaults)
    job = await queue.enqueue(REFS, mission_id=MISSION)
    # Simulate a kill after inventory+normalize were persisted.
    from app.services.curation_pipeline import stage_inventory, stage_normalize, _now
    outputs = {"inventory": stage_inventory(REFS, roots=vaults),
               "normalize": stage_normalize(REFS, roots=vaults)}
    queue._set(job["id"], state="normalizing", progress=40, stage_outputs=json.dumps(outputs))
    queue._conn.close()

    seen = []

    async def hook(stage, job_id):
        seen.append(stage)

    reopened = CurationQueue(db, roots=vaults, stage_hook=hook)
    await reopened.start()
    try:
        await asyncio.sleep(0.3)
        done = reopened.get(job["id"])
        assert done["state"] == "completed"
        assert seen == ["classify", "reconcile", "validate"]  # no redo of persisted stages
        assert done["mission_id"] == MISSION
    finally:
        await reopened.stop()


@pytest.mark.asyncio
async def test_deleted_source_fails_honestly_on_resume(tmp_path, vaults):
    queue = CurationQueue(tmp_path / "cur.db", roots=vaults)
    job = await queue.enqueue(REFS)
    (vaults["user"] / "b.md").unlink()
    done = await queue.process_next()
    assert done["state"] == "failed"
    assert "not an existing file" in done["error"]
    assert done["report"] is None


@pytest.mark.asyncio
async def test_attempts_cap_blocks_retry(queue):
    job = await queue.enqueue(REFS)
    queue._set(job["id"], state="failed", attempts=3, error="boom")
    with pytest.raises(ValueError, match="attempts cap"):
        await queue.retry(job["id"])


@pytest.mark.asyncio
async def test_retry_requeues_failed_job(queue):
    job = await queue.enqueue(REFS)
    queue._set(job["id"], state="cancelled", error="Cancelled")
    retried = await queue.retry(job["id"])
    assert retried["state"] == "queued"
    done = await queue.process_next()
    assert done["state"] == "completed"


@pytest.mark.asyncio
async def test_queue_depth_cap_refuses_enqueue(queue):
    for _ in range(20):
        await queue.enqueue(REFS)
    with pytest.raises(ValueError, match="queue is full"):
        await queue.enqueue(REFS)


@pytest.mark.asyncio
async def test_worker_completes_enqueued_job(tmp_path, vaults):
    queue = CurationQueue(tmp_path / "cur.db", roots=vaults)
    await queue.start()
    try:
        job = await queue.enqueue(REFS)
        await asyncio.sleep(0.3)
        done = queue.get(job["id"])
        assert done["state"] == "completed"
    finally:
        await queue.stop()

