"""A05 durable roundtable jobs: stages persist per pass, cancel/retry/recovery.

Model calls are mocked at the ``run_passes`` seam (the Ollama HTTP surface is
covered by test_local_assistant.py); ``resolve_roundtable_model`` is mocked
to the installed set so enqueue/resume validation stays honest.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid

import pytest

from app.services import local_assistant as service
from app.services.roundtable_jobs import RoundtableQueue, _now

MISSION = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
MODELS = {"local:small", "local:other"}


@pytest.fixture()
def queue(tmp_path):
    return RoundtableQueue(tmp_path / "roundtable.db")


def mock_models(monkeypatch, installed=None):
    installed = MODELS if installed is None else installed

    async def resolve(model, purpose):
        resolved = model or "local:small"
        if resolved not in installed:
            raise ValueError(
                "Choose an installed local chat model; embedding and cloud "
                "models cannot run the roundtable"
            )
        return resolved

    monkeypatch.setattr(service, "resolve_roundtable_model", resolve)


def mock_passes(monkeypatch, *, delay=0.0, fail_role=None):
    """run_passes stand-in honouring on_pass/existing_outputs/deadline."""
    names = {"research": "Researcher", "create": "Creator", "review": "Reviewer"}

    async def run_passes(*, goal, purpose, model, sources, limits=None,
                         existing_outputs=None, on_pass=None, deadline=None):
        outputs = list(existing_outputs or [])
        done = {o["role"] for o in outputs}
        for role in ("research", "create", "review"):
            if role in done:
                continue
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError("Roundtable deadline exceeded before a pass")
            if delay:
                await asyncio.sleep(delay)
            if fail_role == role:
                raise RuntimeError(f"{names[role]} exploded")
            output = {
                "role": role, "name": names[role],
                "content": f"{names[role]} draft citing {[s['label'] for s in sources]}",
                "truncated": False,
                "tokens": {"prompt_eval_count": 3, "eval_count": 2},
            }
            outputs.append(output)
            if on_pass is not None:
                await on_pass(output)
        receipt = {
            "grounding": None,
            "citation_check": {"cited": [s["label"] for s in sources],
                               "unknown": [], "uncited_sources": []},
            "tokens": [o["tokens"] for o in outputs],
            "final_content": service.assemble_draft(outputs[-1]["content"], sources, outputs),
        }
        return outputs, receipt

    monkeypatch.setattr(service, "run_passes", run_passes)
    return run_passes


@pytest.mark.asyncio
async def test_enqueue_process_complete_persists_each_pass(queue, monkeypatch):
    mock_models(monkeypatch)
    mock_passes(monkeypatch)
    job = await queue.enqueue(goal="Plan a garden", material="soil notes",
                              model="local:small", mission_id=MISSION)
    assert job["state"] == "queued" and job["kind"] == "roundtable"
    assert job["model"] == "local:small" and job["mission_id"] == MISSION
    assert job["sources"] == [{"label": "Selected material", "kind": "material"}]
    assert job["saved"] is False and job["knowledge_layer"] == "personal-proposal"

    done = await queue.process_next()
    assert done["state"] == "completed" and done["progress"] == 100
    assert [o["role"] for o in done["outputs"]] == ["research", "create", "review"]
    assert "## Sources" in done["content"] and "## Uncertainties and gaps" in done["content"]
    assert done["citation_check"]["cited"] == ["Selected material"]
    assert done["tokens"] == [{"prompt_eval_count": 3, "eval_count": 2}] * 3
    assert queue.get(job["id"])["mission_id"] == MISSION


@pytest.mark.asyncio
async def test_cancel_mid_run_keeps_partial_outputs(queue, monkeypatch):
    mock_models(monkeypatch)
    mock_passes(monkeypatch, delay=0.3)
    job = await queue.enqueue(goal="Slow plan", material="notes", model="local:small")
    task = asyncio.create_task(queue.process_next())
    await asyncio.sleep(0.35)  # first pass persisted, second in flight
    cancelled = await queue.cancel(job["id"])
    await task
    assert cancelled["state"] == "cancelled"
    stored = queue.get(job["id"])
    assert stored["state"] == "cancelled"
    assert [o["role"] for o in stored["outputs"]] == ["research"]
    assert stored["content"] is None  # never auto-resumed, never fabricated


@pytest.mark.asyncio
async def test_restart_resumes_at_first_missing_pass(queue, monkeypatch):
    mock_models(monkeypatch)
    mock_passes(monkeypatch)
    job = await queue.enqueue(goal="Resume me", material="notes", model="local:small")
    queue._set(job["id"], state="creating", progress=33, outputs=json.dumps([
        {"role": "research", "name": "Researcher", "content": "evidence",
         "tokens": {"prompt_eval_count": None, "eval_count": None}},
    ]))
    queue._conn.close()

    calls = []

    async def run_passes(*, goal, purpose, model, sources, limits=None,
                         existing_outputs=None, on_pass=None, deadline=None):
        calls.append([o["role"] for o in existing_outputs or []])
        outputs = list(existing_outputs or [])
        for role, name in (("create", "Creator"), ("review", "Reviewer")):
            output = {"role": role, "name": name, "content": f"{name} text",
                      "tokens": {"prompt_eval_count": 1, "eval_count": 1}}
            outputs.append(output)
            if on_pass is not None:
                await on_pass(output)
        return outputs, {
            "grounding": None,
            "citation_check": {"cited": [], "unknown": [], "uncited_sources": []},
            "tokens": [o["tokens"] for o in outputs],
            "final_content": service.assemble_draft(outputs[-1]["content"], sources, outputs),
        }

    monkeypatch.setattr(service, "run_passes", run_passes)
    reopened = RoundtableQueue(queue.db_path)
    await reopened.start()
    try:
        await asyncio.sleep(0.1)
        done = reopened.get(job["id"])
        assert done["state"] == "completed"
        assert calls == [["research"]]  # resumed at first missing pass
        assert [o["role"] for o in done["outputs"]] == ["research", "create", "review"]
    finally:
        await reopened.stop()


@pytest.mark.asyncio
async def test_attempts_cap_fails_and_blocks_retry(queue, monkeypatch):
    mock_models(monkeypatch)
    mock_passes(monkeypatch, fail_role="research")
    job = await queue.enqueue(goal="Always fails", material="n", model="local:small")
    first = await queue.process_next()
    assert first["state"] == "failed" and "exploded" in first["error"]
    retried = await queue.retry(job["id"])
    assert retried["state"] == "queued"
    await queue.process_next()
    await queue.retry(job["id"])
    third = await queue.process_next()
    assert third["state"] == "failed" and third["attempts"] == 3
    with pytest.raises(ValueError, match="attempts cap"):
        await queue.retry(job["id"])


@pytest.mark.asyncio
async def test_model_gone_on_resume_fails_honestly(queue, monkeypatch):
    mock_models(monkeypatch, installed={"local:other"})
    mock_passes(monkeypatch)
    job_id = str(uuid.uuid4())
    now = _now()
    queue._conn.execute(
        "INSERT INTO roundtable_jobs (id,goal,purpose,model,sources,limits,created,updated) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (job_id, "Gone model", "project", "local:small", "[]", "{}", now, now),
    )
    queue._conn.commit()
    done = await queue.process_job(job_id)
    assert done["state"] == "failed"
    assert "installed local chat model" in done["error"]
    assert done["content"] is None


@pytest.mark.asyncio
async def test_queue_depth_cap_refuses_enqueue(queue, monkeypatch):
    mock_models(monkeypatch)
    for _ in range(20):
        await queue.enqueue(goal="Fill", material="n", model="local:small")
    with pytest.raises(ValueError, match="queue is full"):
        await queue.enqueue(goal="Overflow", material="n", model="local:small")


@pytest.mark.asyncio
async def test_deadline_breach_fails_with_partials(queue, monkeypatch):
    mock_models(monkeypatch)
    mock_passes(monkeypatch)
    await queue.enqueue(
        goal="Too slow", material="n", model="local:small",
        limits_override={"timeout_seconds": -1},
    )
    done = await queue.process_next()
    assert done["state"] == "failed" and "deadline" in done["error"]
    assert done["outputs"] == []


def _api_app(queue, monkeypatch, *, capability_ok=True):
    from aiohttp import web

    from app.api import local_assistant_api as api

    def guard(request, capability="local_models"):
        if not capability_ok:
            raise web.HTTPForbidden(text="Your active profile does not have this capability.")
        return "owner", {}

    monkeypatch.setattr(api, "active_assistant_profile", guard)
    monkeypatch.setattr(api.assistant_profile, "preferences",
                        lambda owner: {"chat_mode": "ollama", "verbose": False, "model": "local:small"})
    app = web.Application()
    app["roundtable_queue"] = queue
    api.register(app)
    return app


@pytest.mark.asyncio
async def test_roundtable_job_api_lifecycle(queue, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    mock_models(monkeypatch)
    mock_passes(monkeypatch)
    app = _api_app(queue, monkeypatch)
    async with TestClient(TestServer(app)) as client:
        bad = await client.post("/api/assistant/roundtable", json={
            "goal": "G", "material": "n", "mission_id": "not-a-uuid"})
        assert bad.status == 400
        created = await client.post("/api/assistant/roundtable", json={
            "goal": "Plan", "material": "notes", "model": "local:small",
            "mission_id": MISSION})
        assert created.status == 202
        body = await created.json()
        job_id = body["job_id"]
        assert body["id"] == job_id and body["mission_id"] == MISSION
        assert body["state"] == "queued" and body["kind"] == "roundtable"

        await queue.process_next()
        status = await (await client.get(f"/api/assistant/roundtable/{job_id}")).json()
        assert status["state"] == "completed" and "## Sources" in status["content"]
        listed = await (await client.get("/api/assistant/roundtable?active=1")).json()
        assert listed["jobs"] == []
        mission = await (await client.get(f"/api/assistant/roundtable?mission_id={MISSION}")).json()
        assert [j["id"] for j in mission["jobs"]] == [job_id]

        missing = await client.get("/api/assistant/roundtable/nope")
        assert missing.status == 404
        cancel_missing = await client.post("/api/assistant/roundtable/nope/cancel")
        assert cancel_missing.status == 404


@pytest.mark.asyncio
async def test_roundtable_api_guest_profile_forbidden(queue, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    app = _api_app(queue, monkeypatch, capability_ok=False)
    async with TestClient(TestServer(app)) as client:
        resp = await client.post("/api/assistant/roundtable", json={"goal": "G"})
        assert resp.status == 403


@pytest.mark.asyncio
async def test_roundtable_retry_endpoint(queue, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    mock_models(monkeypatch)
    mock_passes(monkeypatch, fail_role="review")
    app = _api_app(queue, monkeypatch)
    async with TestClient(TestServer(app)) as client:
        created = await client.post("/api/assistant/roundtable", json={
            "goal": "Partial", "material": "n", "model": "local:small"})
        job_id = (await created.json())["job_id"]
        await queue.process_next()
        failed = queue.get(job_id)
        assert failed["state"] == "failed"
        assert [o["role"] for o in failed["outputs"]] == ["research", "create"]
        retried = await client.post(f"/api/assistant/roundtable/{job_id}/retry")
        assert retried.status == 200
        assert (await retried.json())["state"] == "queued"



@pytest.mark.asyncio
async def test_research_source_lineage_survives_normalisation(queue, monkeypatch, tmp_path):
    """F10: _resolve_research_sources keeps the originating research job_id.

    The snapped source carries ``research_job_id`` (never the research job's
    mission); it survives ``validate_roundtable_inputs`` normalisation and
    ``job_dict`` (which strips only ``text``).
    """
    from app.services import roundtable_jobs

    capture = tmp_path / "capture.md"
    capture.write_text("evidence text", encoding="utf-8")
    result = {
        "file": str(capture), "title": "Guide", "uid": "web:abc",
        "source_revision": "rev1", "licence": "CC-BY-4.0",
    }

    class _FakeResearchQueue:
        async def status(self, job_id):
            return {"state": "completed", "url": "https://example.com/guide",
                    "result": json.dumps(result), "mission_id": "other-mission"}

    monkeypatch.setattr(
        "app.api.research_api.get_queue", lambda: _FakeResearchQueue())
    sources = await roundtable_jobs._resolve_research_sources(["job-42"])
    assert sources[0]["research_job_id"] == "job-42"
    assert "mission_id" not in sources[0]

    normalised = service.validate_roundtable_inputs(
        "Plan", "project", sources=sources)
    assert normalised[0]["research_job_id"] == "job-42"
    assert "mission_id" not in normalised[0]

    mock_models(monkeypatch)
    mock_passes(monkeypatch)
    job = await queue.enqueue(goal="Plan", model="local:small",
                              research_job_ids=["job-42"])
    assert job["sources"][0]["research_job_id"] == "job-42"
    assert "text" not in job["sources"][0]
    # The roundtable's own explicit mission governs; none was given here.
    assert job["mission_id"] is None
