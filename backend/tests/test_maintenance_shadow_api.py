import json

import pytest
from aiohttp.test_utils import make_mocked_request

from app.api import metadata
from app.services import maintenance_shadow as shadow


@pytest.mark.asyncio
async def test_shadow_endpoint_projects_and_writes_a_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    request = make_mocked_request("POST", "/api/system/maintenance/shadow")

    response = await metadata.maintenance_shadow_handler(request)

    body = json.loads(response.text)
    assert response.status == 200
    assert body["admitted"] == 0
    assert body["jobs"] >= 1
    assert body["receipt"].endswith(".jsonl")


@pytest.mark.asyncio
async def test_shadow_receipts_endpoint_summarises(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    shadow.record(shadow.project((), state={}))
    request = make_mocked_request("GET", "/api/system/maintenance/shadow?days=7")

    response = await metadata.maintenance_shadow_receipts_handler(request)

    body = json.loads(response.text)
    assert response.status == 200
    assert body["days"] == 1


@pytest.mark.asyncio
async def test_drone_role_marks_session_jobs_ineligible(tmp_path, monkeypatch):
    """UCORE_HOST_ROLE=drone is how the same build behaves on CMMint."""
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    monkeypatch.setenv("UCORE_HOST_ROLE", "drone")
    request = make_mocked_request("POST", "/api/system/maintenance/shadow")

    response = await metadata.maintenance_shadow_handler(request)

    body = json.loads(response.text)
    assert body["session"] is False
    counts = body["counts"]
    assert counts.get(shadow.VERDICT_INELIGIBLE) == 1
    assert body["disagreements"] == []


@pytest.mark.asyncio
async def test_ops_summary_is_one_read_only_view(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    monkeypatch.setattr(metadata.settings, "udos_home", tmp_path)
    request = make_mocked_request("GET", "/api/system/ops")

    response = await metadata.ops_summary_handler(request)

    body = json.loads(response.text)
    assert response.status == 200
    assert body["schema"] == "ucore.ops/1"
    assert body["loopback_only"] is True
    assert body["installation"]["install_id"]
    assert body["installation"]["role"] in {"laptop", "drone"}
    assert body["maintenance"]["admitted"] == 0
    assert body["supervisor"]["status"] == "not-configured"
    assert set(body["receipts"]) >= {"days", "clean"}


@pytest.mark.asyncio
async def test_ops_summary_carries_ownership_keys_per_installation(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    monkeypatch.setattr(metadata.settings, "udos_home", tmp_path)
    request = make_mocked_request("GET", "/api/system/ops")

    body = json.loads((await metadata.ops_summary_handler(request)).text)

    uid = body["installation"]["install_id"]
    keys = [item["owner_key"] for item in body["maintenance"]["evaluations"]]
    assert keys and all(key.startswith(f"{uid}:") for key in keys)
    assert len(set(keys)) == len(keys)


@pytest.mark.asyncio
async def test_ops_summary_reports_the_drone_role(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    monkeypatch.setattr(metadata.settings, "udos_home", tmp_path)
    monkeypatch.setenv("UCORE_HOST_ROLE", "drone")
    request = make_mocked_request("GET", "/api/system/ops")

    body = json.loads((await metadata.ops_summary_handler(request)).text)

    assert body["installation"]["role"] == "drone"
    assert body["maintenance"]["session"] is False
    assert body["maintenance"]["counts"].get(shadow.VERDICT_INELIGIBLE) == 1


@pytest.mark.asyncio
async def test_shadow_receipts_rejects_a_bad_window():
    request = make_mocked_request("GET", "/api/system/maintenance/shadow?days=week")

    response = await metadata.maintenance_shadow_receipts_handler(request)

    assert response.status == 400


@pytest.mark.asyncio
async def test_shadow_endpoint_refuses_an_unauthenticated_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")

    import app.services.execution_authority as authority

    monkeypatch.setattr(authority, "active_identity", lambda: {"authenticated": False})
    request = make_mocked_request("POST", "/api/system/maintenance/shadow")

    response = await metadata.maintenance_shadow_handler(request)

    assert response.status == 403
    assert not (tmp_path / "shadow").exists()
