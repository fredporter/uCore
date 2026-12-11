"""ac963 S1: durable Inbox store + API acceptance."""
from __future__ import annotations

import hashlib
import json

import pytest
from aiohttp.test_utils import make_mocked_request

from app.services import identity
from app.services.inbox_store import MAX_FILE_BYTES, InboxRejected, InboxStore


def test_two_files_persist_across_reopen(tmp_path):
    store = InboxStore(root=tmp_path)
    results = store.add_files("alice", [("one.md", b"# One"), ("two.txt", b"Two")])
    assert [r["status"] for r in results] == ["staged", "staged"]
    reopened = InboxStore(root=tmp_path)
    items = reopened.list_items("alice")
    assert {r["file_name"] for r in items} == {"one.md", "two.txt"}
    for record in items:
        assert reopened.verify_checksum(record)
        assert reopened.read_original(record)


def test_oversize_and_unsupported_rejected_per_file(tmp_path):
    store = InboxStore(root=tmp_path)
    with pytest.raises(InboxRejected) as oversize:
        store.add_item("alice", file_name="big.md", content_bytes=b"x" * (MAX_FILE_BYTES + 1))
    assert oversize.value.reason == "oversize"
    results = store.add_files("alice", [("ok.md", b"ok"), ("evil.exe", b"no"), ("empty.md", b"")])
    assert [r["status"] for r in results] == ["staged", "rejected", "rejected"]
    assert results[1]["reason"] == "unsupported_type"
    assert results[2]["reason"] == "empty_file"
    assert len(store.list_items("alice")) == 1


def test_checksum_verified_and_tamper_detected(tmp_path):
    store = InboxStore(root=tmp_path)
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"precise")
    assert record["sha256"] == hashlib.sha256(b"precise").hexdigest()
    assert store.verify_checksum(record)
    store.original_path(record).write_bytes(b"tampered")
    assert not store.verify_checksum(record)


def test_cross_profile_item_is_invisible(tmp_path):
    store = InboxStore(root=tmp_path)
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"mine")
    assert store.get_item("bob", record["item_id"]) is None
    assert store.list_items("bob") == []
    assert store.discard_item("bob", record["item_id"]) is False
    assert store.discard_item("alice", record["item_id"]) is True


def _mock_identity(monkeypatch, owner="alice"):
    monkeypatch.setattr(identity, "get_full_identity", lambda: {"authenticated": True, "active_profile_id": owner, "active_profile": {"id": owner, "role": "developer"}})


@pytest.mark.asyncio
async def test_attach_records_provenance_and_leaves_sibling(tmp_path, monkeypatch):
    from app.api import inbox_api
    from app.flow import binder_engine

    _mock_identity(monkeypatch)
    store = InboxStore(root=tmp_path / "inbox")
    monkeypatch.setattr(inbox_api, "_store", store)
    vault = tmp_path / "vault"
    binder_dir = vault / "garden"
    binder_dir.mkdir(parents=True)
    (binder_dir / "binder.json").write_text(json.dumps({"id": "garden", "title": "Garden", "state": "draft_brief", "attached_sources": 0}))
    (binder_dir / "sources.json").write_text("[]")
    monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
    monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")

    keep = store.add_item("alice", file_name="keep.md", content_bytes=b"keep")
    target = store.add_item("alice", file_name="target.md", content_bytes=b"attach me")

    import asyncio as _asyncio
    request = make_mocked_request("POST", f"/api/inbox/items/{target['item_id']}/attach", match_info={"item_id": target["item_id"]})
    request.json = lambda: _asyncio.sleep(0, result={"binder_id": "garden"})
    response = await inbox_api.handle_attach_item(request)
    assert response.status == 200
    payload = json.loads(response.text)
    assert payload["receipt"]["source_sha256"] == hashlib.sha256(b"attach me").hexdigest()
    assert payload["source"]["binder_id"] if "binder_id" in payload["source"] else payload["source"]["doc_id"]
    sibling = store.get_item("alice", keep["item_id"])
    assert sibling["binder_id"] is None and sibling["status"] == "staged"
    attached = store.get_item("alice", target["item_id"])
    assert attached["binder_id"] == "garden" and attached["binder_doc_id"] == payload["receipt"]["doc_id"]
    sources = json.loads((binder_dir / "sources.json").read_text())
    assert len(sources) == 1 and sources[0]["source_sha256"] == payload["receipt"]["source_sha256"]


@pytest.mark.asyncio
async def test_attach_cross_profile_is_404(tmp_path, monkeypatch):
    from app.api import inbox_api

    store = InboxStore(root=tmp_path)
    monkeypatch.setattr(inbox_api, "_store", store)
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"mine")
    _mock_identity(monkeypatch, owner="bob")
    import asyncio as _asyncio
    request = make_mocked_request("POST", f"/api/inbox/items/{record['item_id']}/attach", match_info={"item_id": record["item_id"]})
    request.json = lambda: _asyncio.sleep(0, result={"binder_id": "garden"})
    response = await inbox_api.handle_attach_item(request)
    assert response.status == 404
