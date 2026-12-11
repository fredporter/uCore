"""K06 subtask 4: browser exchange endpoints (profile+origin gated).

Mirrors test_standard_handoff_api.py: the real handlers in
``app.api.apps_api`` against a tmp CollectionStore, with project_feed
stubbed so the endpoint test stays hermetic. Endpoint shape unchanged.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.streams import StreamReader
from aiohttp.test_utils import make_mocked_request

import app.api.apps_api as apps_api
import app.api.connections_api as connections_api
from app.services.connections.engine import SyncEngine
from app.services.connections.store import CollectionStore

HTML = (
    '<DL><p><DT><H3 PERSONAL_TOOLBAR_FOLDER="true">Favorites</H3><DL><p>'
    '<DT><A HREF="https://example.com/">Example</A></DL><p>'
    '<DT><H3 ID="com.apple.ReadingList">Reading List</H3><DL><p>'
    '<DT><A HREF="https://example.org/read">Read me</A>'
    '<DT><A HREF="javascript:alert(1)">Unsafe</A></DL><p></DL>'
)


@pytest.fixture
def store(tmp_path, monkeypatch):
    db = CollectionStore(tmp_path / "browser-api.sqlite3")
    monkeypatch.setattr(apps_api, "CollectionStore", lambda: db)
    # project_feed touches the real feed store; keep the endpoint test hermetic.
    monkeypatch.setattr(SyncEngine, "project_feed", lambda self, profile: None)
    monkeypatch.setattr(
        "app.api.connections_api.get_full_identity",
        lambda: {"authenticated": True, "active_profile_id": "default"},
    )
    return db


def _request(body: bytes, *, method="POST", path="/api/snackbar/sync/browser/import", headers=None, client_max_size=64 * 1024 * 1024):
    request = make_mocked_request(
        method,
        path,
        headers=headers or {"Content-Type": "application/json"},
        client_max_size=client_max_size,
    )
    payload = StreamReader(request.protocol, limit=2**26)
    payload.feed_data(body)
    payload.feed_eof()
    request._payload = payload
    return request


def _import_request(payload):
    return _request(json.dumps(payload).encode())


@pytest.mark.asyncio
async def test_browser_import_endpoint_writes_profile_records(store):
    response = await apps_api.browser_import(
        _import_request({"html": HTML, "source": "safari"})
    )
    assert response.status == 200
    payload = json.loads(response.text)
    assert payload["imported"] == 2
    assert payload["matched"] == 2 and payload["skipped"] == 1
    assert payload["mode"] == "manual-file-exchange"
    assert payload["coordinator"] == "snackbar"
    assert sorted(r["kind"] for r in store.records("default")) == [
        "bookmarks",
        "reading_list",
    ]
    # Idempotent through the endpoint too.
    again = await apps_api.browser_import(_import_request({"html": HTML, "source": "safari"}))
    body = json.loads(again.text)
    assert body["imported"] == 0 and body["updated"] == 0


@pytest.mark.asyncio
async def test_browser_import_selection_is_backend_only(store):
    response = await apps_api.browser_import(
        _import_request({"html": HTML, "source": "safari", "selection": "bookmarks"})
    )
    assert response.status == 200
    assert [r["kind"] for r in store.records("default")] == ["bookmarks"]


@pytest.mark.asyncio
async def test_browser_import_rejects_bad_inputs_with_400(store):
    cases = [
        {"html": HTML, "source": "unknown"},
        {"html": HTML, "source": "safari", "selection": "bogus"},
        {"source": "safari"},  # missing html
        {"html": 42, "source": "safari"},
    ]
    for payload in cases:
        with pytest.raises(web.HTTPBadRequest):
            await apps_api.browser_import(_import_request(payload))
    # Non-dict JSON body is rejected before the service is called.
    with pytest.raises(web.HTTPBadRequest):
        await apps_api.browser_import(_request(b"[1, 2]"))
    assert store.records("default") == []


@pytest.mark.asyncio
async def test_browser_import_oversize_html_rejected_with_400(store):
    # Just over the 2 MB service cap. The mocked transport is created
    # with a larger client_max_size (aiohttp defaults to 1 MB) so the
    # JSON parses and the service ValueError governs -> handler 400.
    payload = {"html": ("x" * 2_000_001), "source": "safari"}
    with pytest.raises(web.HTTPBadRequest) as excinfo:
        await apps_api.browser_import(_import_request(payload))
    assert "under 2 MB" in excinfo.value.text
    assert store.records("default") == []


@pytest.mark.asyncio
async def test_browser_import_malformed_json_surfaces_as_is(store):
    # Pinned current behaviour: request.json() decoding errors are not
    # wrapped by the handler (only ValueError/TypeError from the service
    # become 400). Documented in the K06 handover; shape unchanged.
    with pytest.raises(json.JSONDecodeError):
        await apps_api.browser_import(_request(b"{oops"))


@pytest.mark.asyncio
async def test_browser_import_unauthenticated_and_bad_origin(store, monkeypatch):
    # Unauthenticated profile -> 401 (profile() gate).
    monkeypatch.setattr(
        "app.api.connections_api.get_full_identity",
        lambda: {"authenticated": False},
    )
    with pytest.raises(web.HTTPUnauthorized):
        await apps_api.browser_import(_import_request({"html": HTML, "source": "safari"}))
    with pytest.raises(web.HTTPUnauthorized):
        await apps_api.browser_export(
            _request(b"", method="GET", path="/api/snackbar/sync/browser/export", headers={})
        )
    # Authenticated but cross-origin mutation -> 403 (origin gate).
    monkeypatch.setattr(
        "app.api.connections_api.get_full_identity",
        lambda: {"authenticated": True, "active_profile_id": "default"},
    )
    request = _request(
        json.dumps({"html": HTML, "source": "safari"}).encode(),
        headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
    )
    with pytest.raises(web.HTTPForbidden):
        await apps_api.browser_import(request)
    assert store.records("default") == []


@pytest.mark.asyncio
async def test_browser_export_headers_and_own_profile_only(store):
    await apps_api.browser_import(_import_request({"html": HTML, "source": "safari"}))
    # Another profile's records must not leak into this profile's export.
    store.save(
        "other", "bookmarks",
        {"title": "Other profile", "url": "https://other.example/", "favourite": False, "body": ""},
    )
    response = await apps_api.browser_export(
        _request(b"", method="GET", path="/api/snackbar/sync/browser/export", headers={})
    )
    assert response.status == 200
    assert response.headers["Content-Security-Policy"] == "default-src 'none'"
    assert response.headers["Content-Disposition"] == 'attachment; filename="udos-bookmarks.html"'
    assert response.content_type == "text/html"
    assert "https://example.com/" in response.text
    assert "other.example" not in response.text
    assert "javascript:" not in response.text


@pytest.mark.asyncio
async def test_browser_sync_status_still_reports_manual_exchange(store):
    # The exchange stays labelled manual-file-exchange; bookmarks never
    # become a connection collection (see test_browser_library.py).
    payload = apps_api._sync_status_payload("default")
    assert payload["browser_mode"] == "manual-file-exchange"
    assert payload["coordinator"] == "snackbar"


@pytest.mark.asyncio
async def test_profiles_are_isolated_through_the_endpoint(store):
    # An import as this profile wrote only this profile's records.
    await apps_api.browser_import(_import_request({"html": HTML, "source": "safari"}))
    assert store.records("other") == []
    assert len(store.records("default")) == 2
    # connections_api import kept for the monkeypatch target documentation.
    assert connections_api.profile is not None
