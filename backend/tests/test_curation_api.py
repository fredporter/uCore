"""K10 S3/S4 curation API + optional-AI seam.

The identity gate is monkeypatched at the ``get_full_identity`` seam (the
same predicate shape ``local_assistant_api`` tests use); the queue runs on
a ``tmp_path`` mini-vault via the ``curation_queue`` app key.
"""
from __future__ import annotations

import pytest

from app.services.curation_pipeline import CurationQueue

MISSION = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
REFS = [{"root": "user", "path": "a.md"}]


def _identity(role="user", authenticated=True, profile_id="default"):
    return {
        "authenticated": authenticated,
        "active_profile_id": profile_id,
        "active_profile": {"role": role} if profile_id else None,
    }


@pytest.fixture()
def vaults(tmp_path):
    user = tmp_path / "vault"
    shared = tmp_path / "shared"
    user.mkdir()
    shared.mkdir()
    (user / "a.md").write_text("---\ntitle: A\nlicence: CC-BY-4.0\n---\n\n# A\n\nBody.\n", encoding="utf-8")
    return {"user": user, "shared": shared}


@pytest.fixture()
def queue(tmp_path, vaults):
    return CurationQueue(tmp_path / "curation.db", roots=vaults)


def _api_app(queue, monkeypatch, *, identity=None):
    from aiohttp import web

    from app.api import curation_api as api

    monkeypatch.setattr(
        "app.services.identity.get_full_identity",
        lambda: identity if identity is not None else _identity())
    app = web.Application()
    app["curation_queue"] = queue
    api.register_curation_routes(app)
    return app


@pytest.mark.asyncio
async def test_curation_job_api_lifecycle(queue, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    app = _api_app(queue, monkeypatch)
    async with TestClient(TestServer(app)) as client:
        bad_mission = await client.post("/api/curation", json={"refs": REFS, "mission_id": "nope"})
        assert bad_mission.status == 400
        created = await client.post("/api/curation", json={"refs": REFS, "mission_id": MISSION})
        assert created.status == 202
        body = await created.json()
        job_id = body["job_id"]
        assert body["id"] == job_id and body["mission_id"] == MISSION
        assert body["state"] == "queued" and body["kind"] == "curation"
        assert body["dry_run"] is True

        await queue.process_next()
        status = await (await client.get(f"/api/curation/{job_id}")).json()
        assert status["state"] == "completed"
        assert status["report"]["digest"]
        diff = await (await client.get(f"/api/curation/{job_id}/diff")).json()
        assert diff["job_id"] == job_id and diff["dry_run"] is True
        assert diff["report_digest"] == status["report"]["digest"]
        listed = await (await client.get("/api/curation?active=1")).json()
        assert listed["jobs"] == []
        mission = await (await client.get(f"/api/curation?mission_id={MISSION}")).json()
        assert [j["id"] for j in mission["jobs"]] == [job_id]

        missing = await client.get("/api/curation/nope")
        assert missing.status == 404
        cancel_missing = await client.post("/api/curation/nope/cancel")
        assert cancel_missing.status == 404


@pytest.mark.asyncio
async def test_curation_api_guest_forbidden(queue, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    app = _api_app(queue, monkeypatch, identity=_identity(role="guest"))
    async with TestClient(TestServer(app)) as client:
        resp = await client.post("/api/curation", json={"refs": REFS})
        assert resp.status == 403
        listed = await client.get("/api/curation")
        assert listed.status == 403


@pytest.mark.asyncio
async def test_curation_api_unauthenticated_forbidden(queue, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    app = _api_app(queue, monkeypatch, identity=_identity(authenticated=False, profile_id=""))
    async with TestClient(TestServer(app)) as client:
        resp = await client.post("/api/curation", json={"refs": REFS})
        assert resp.status == 403


@pytest.mark.asyncio
async def test_curation_api_dry_run_false_refused(queue, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    app = _api_app(queue, monkeypatch)
    async with TestClient(TestServer(app)) as client:
        resp = await client.post("/api/curation", json={"refs": REFS, "dry_run": False})
        assert resp.status == 400
        assert queue.list_jobs() == []


@pytest.mark.asyncio
async def test_curation_api_retry_endpoint(queue, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    app = _api_app(queue, monkeypatch)
    async with TestClient(TestServer(app)) as client:
        created = await client.post("/api/curation", json={"refs": REFS})
        job_id = (await created.json())["job_id"]
        queue._set(job_id, state="failed", error="boom")
        retried = await client.post(f"/api/curation/{job_id}/retry")
        assert retried.status == 200
        assert (await retried.json())["state"] == "queued"


def test_ai_seam_off_vs_fake_on_same_digest(vaults):
    """S4: adviser is trace-only; content digest must not move."""
    from app.services import curation_pipeline as cur

    refs = REFS

    def fake_adviser(items):
        return [{"ref": items[0]["ref"], "suggestion": "rename title", "applied": True}]

    off = cur.run_pipeline(refs, roots=vaults)
    on = cur.run_pipeline(refs, roots=vaults, adviser=fake_adviser)
    assert off["digest"] == on["digest"]
    assert off["items"] == on["items"]
    assert off["ai"]["enabled"] is False and off["ai"]["status"] == "not-run"
    assert on["ai"]["enabled"] is True and on["ai"]["status"] == "ok"
    assert on["ai"]["applied"] is False and on["ai"]["output_kind"] == "draft"
    suggestion = on["ai"]["suggestions"][0]
    assert suggestion["applied"] is False and suggestion["output_kind"] == "draft"
    assert suggestion["suggestion"] == "rename title"
