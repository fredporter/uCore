"""K04 subtask 5: standards handoff endpoint (bounded raw body, profile-owned)."""

from __future__ import annotations

import json

import pytest
from aiohttp.streams import StreamReader
from aiohttp.test_utils import make_mocked_request

import app.api.apps_api as apps_api
from app.services.connections.store import CollectionStore
from app.services.standard_handoff import MAX_BYTES

VCARD = b"BEGIN:VCARD\nVERSION:3.0\nFN:Api Person\nEMAIL:api@example.invalid\nUID:api-1\nEND:VCARD\n"


@pytest.fixture
def store(tmp_path, monkeypatch):
    db = CollectionStore(tmp_path / "handoff-api.sqlite3")
    monkeypatch.setattr(apps_api, "CollectionStore", lambda: db)
    # project_feed touches the real feed store; keep the endpoint test hermetic.
    from app.services.connections.engine import SyncEngine

    monkeypatch.setattr(SyncEngine, "project_feed", lambda self, profile: None)
    monkeypatch.setattr(
        "app.services.identity.get_full_identity",
        lambda: {"authenticated": True, "active_profile_id": "default"},
    )
    return db


def _request(content: bytes, query: str = ""):
    request = make_mocked_request(
        "POST",
        f"/api/snackbar/sync/standard/import?{query}",
        headers={"Content-Length": str(len(content))},
    )
    payload = StreamReader(request.protocol, limit=2**26)
    payload.feed_data(content)
    payload.feed_eof()
    request._payload = payload
    return request


@pytest.mark.asyncio
async def test_standard_import_endpoint_writes_profile_records(store):
    response = await apps_api.standard_import(_request(VCARD))
    assert response.status == 200
    payload = json.loads(response.text)
    assert payload["imported"] == 1 and payload["mode"] == "standard-file-handoff"
    records = store.records("default", "contacts")
    assert len(records) == 1 and records[0]["data"]["title"] == "Api Person"
    # Idempotent through the endpoint too.
    again = await apps_api.standard_import(_request(VCARD))
    assert json.loads(again.text)["imported"] == 0


@pytest.mark.asyncio
async def test_standard_import_rejects_oversize_and_empty(store):
    big = b"x" * (MAX_BYTES + 1)
    response = await apps_api.standard_import(_request(big))
    assert response.status == 413
    empty = await apps_api.standard_import(_request(b""))
    assert empty.status == 400
    assert store.records("default") == []


@pytest.mark.asyncio
async def test_standard_import_rejects_malformed_with_400(store):
    response = await apps_api.standard_import(_request(b"BEGIN:VEVENT\nSUMMARY:No start\nEND:VEVENT\n"))
    assert response.status == 400
    assert "DTSTART" in json.loads(response.text)["error"]
