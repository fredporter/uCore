"""Contacts maintenance actions: search, merge, link, index, bulk delete."""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest
from aiohttp import web

from app.api import connections_api as api
from app.services import contacts_actions as actions
from app.services.connections.store import CollectionStore


@pytest.fixture
def store(tmp_path, monkeypatch):
    result = CollectionStore(tmp_path / "connections.sqlite3")
    monkeypatch.setattr("app.services.connections.store.CollectionStore", lambda: result)
    monkeypatch.setattr(actions.settings, "udos_home", tmp_path)
    monkeypatch.setattr(
        api, "get_full_identity", lambda: {"authenticated": True, "active_profile_id": "alice"}
    )
    return result


@pytest.fixture
def contacts(store):
    alice = store.save(
        "alice",
        "contacts",
        {"title": "Alice Smith", "emails": ["alice@example.com"], "phones": ["0400 111 222"]},
    )
    twin = store.save(
        "alice",
        "contacts",
        {
            "title": "A Smith",
            "emails": ["alice@example.com"],
            "phones": [],
            "links": [{"kind": "binder", "target": "binder-42"}],
        },
    )
    bob = store.save("alice", "contacts", {"title": "Bob Jones", "emails": ["bob@example.com"]})
    return {"alice": alice, "twin": twin, "bob": bob}


def test_duplicates_separate_strong_from_title_only(store, contacts):
    report = actions.duplicates("alice")

    assert report["contacts"] == 3
    assert report["strong_count"] >= 1
    assert any(
        pair["reason"] == "email" for pair in report["strong"]
    )
    assert all(pair["reason"] not in {"email", "phone"} for pair in report["weak"])


def test_search_matches_name_email_and_phone(store, contacts):
    by_email = actions.search("alice", "alice@example")
    by_phone = actions.search("alice", "0400 111")
    by_name = actions.search("alice", "bob")

    assert {item["title"] for item in by_email["results"]} == {"Alice Smith", "A Smith"}
    assert [item["title"] for item in by_phone["results"]] == ["Alice Smith"]
    assert [item["title"] for item in by_name["results"]] == ["Bob Jones"]


def test_merge_keeps_one_record_and_writes_a_receipt(store, contacts):
    actions.link("alice", contacts["alice"]["id"], "task", "task-1")
    receipt = actions.merge("alice", contacts["alice"]["id"], contacts["twin"]["id"])
    assert store.record("alice", receipt["keep"])["data"]["links"] == [
        {"kind": "task", "target": "task-1"},
        {"kind": "binder", "target": "binder-42"},
    ]

    assert receipt["schema"] == "ucore.contacts.action/1"
    assert receipt["keep"] == contacts["alice"]["id"]
    assert receipt["merged"] == contacts["twin"]["id"]
    stored = json.loads(open(receipt["receipt"], encoding="utf-8").read())
    assert stored["action"] == "merge"
    assert len(store.records("alice", kind="contacts")) == 3
    assert actions.duplicates("alice")["contacts"] == 2
    assert [card["id"] for card in actions.search("alice", "alice@example")["results"]] == [
        contacts["alice"]["id"]
    ]
    with pytest.raises(actions.ContactsActionError, match="no longer active"):
        actions.merge("alice", contacts["alice"]["id"], contacts["twin"]["id"])


def test_merge_refuses_the_same_record(store, contacts):
    with pytest.raises(actions.ContactsActionError, match="two different"):
        actions.merge("alice", contacts["alice"]["id"], contacts["alice"]["id"])


def test_link_adds_a_typed_reference_once(store, contacts):
    first = actions.link("alice", contacts["bob"]["id"], "binder", "binder-42")
    second = actions.link("alice", contacts["bob"]["id"], "binder", "binder-42")

    assert first["links"] == [{"kind": "binder", "target": "binder-42"}]
    assert second["links"] == first["links"]
    record = store.record("alice", contacts["bob"]["id"])
    assert record["data"]["links"] == [{"kind": "binder", "target": "binder-42"}]


def test_link_rejects_an_unknown_kind(store, contacts):
    with pytest.raises(actions.ContactsActionError, match="link kind"):
        actions.link("alice", contacts["bob"]["id"], "email", "x")


def test_index_writes_an_entry_with_a_hash(store, contacts):
    receipt = actions.index("alice", contacts["bob"]["id"])

    entry = json.loads(open(receipt["entry"], encoding="utf-8").read())
    assert entry["title"] == "Bob Jones"
    assert entry["emails"] == ["bob@example.com"]
    assert receipt["sha256"] == hashlib.sha256(open(receipt["entry"], "rb").read()).hexdigest()


def test_bulk_delete_requires_confirmation(store, contacts):
    with pytest.raises(actions.ContactsActionError, match="confirmation"):
        actions.bulk_delete("alice", [contacts["bob"]["id"]], confirm=False)


def test_bulk_delete_archives_then_deletes(store, contacts):
    receipt = actions.bulk_delete("alice", [contacts["bob"]["id"]], confirm=True)

    archived = json.loads(open(receipt["archive"], encoding="utf-8").read())
    assert archived[0]["data"]["title"] == "Bob Jones"
    assert receipt["sha256"] == hashlib.sha256(open(receipt["archive"], "rb").read()).hexdigest()
    assert len(store.records("alice", kind="contacts")) == 2


@pytest.mark.asyncio
async def test_search_handler_is_profile_scoped(store, contacts):
    request = SimpleNamespace(
        method="GET",
        headers={},
        query={"q": "bob"},
        body_exists=False,
        match_info={},
    )

    response = await api.contacts_search(request)

    assert response.status == 200
    assert json.loads(response.text)["results"][0]["title"] == "Bob Jones"


def test_unauthenticated_actions_are_refused(store, monkeypatch):
    monkeypatch.setattr(api, "get_full_identity", lambda: {"authenticated": False})
    request = SimpleNamespace(method="GET", headers={}, query={"q": "x"}, body_exists=False)
    with pytest.raises(web.HTTPUnauthorized):
        api.profile(request)
