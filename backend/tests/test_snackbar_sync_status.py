"""K04 subtask 3: Snackbar sync status surfaces plans without building an adapter."""

from __future__ import annotations

import json

import pytest

import app.api.apps_api as apps_api
from app.services.connections.store import CollectionStore


@pytest.fixture
def store(tmp_path, monkeypatch):
    db = CollectionStore(tmp_path / "snackbar-status.sqlite3")
    monkeypatch.setattr(apps_api, "CollectionStore", lambda: db)
    return db


def _apple(store):
    return store.configure(
        "default", "apple",
        {
            "enabled": True,
            "interval": 600,
            "collections": {
                "tasks": {"lists": ["list-1"], "direction": "both", "target": "list-1"},
                "contacts": {"lists": ["group-1"], "direction": "pull"},
            },
        },
    )


def _google(store):
    return store.configure(
        "default", "google",
        {
            "enabled": False,
            "collections": {
                "tasks": {"lists": ["list-9"], "direction": "pull"}
            },
        },
    )


def test_sync_status_includes_plans_capabilities_and_counts(store, monkeypatch):
    apple = _apple(store)
    google = _google(store)
    monkeypatch.setattr(
        "app.services.connections.engine.SyncEngine.__init__",
        lambda self, *a, **kw: (_ for _ in ()).throw(AssertionError("adapter built")),
    )
    payload = apps_api._sync_status_payload("default")
    assert payload["coordinator"] == "snackbar"
    assert payload["browser_mode"] == "manual-file-exchange"
    assert {c["id"] for c in payload["connections"]} == {apple["id"], google["id"]}
    # Plans match connections_api.state shape: local state only.
    assert payload["plans"][apple["id"]]["tasks"] == {
        "direction": "both", "lists": ["list-1"], "selection": "all",
        "records_selected": 0, "linked": 0, "outbound": 0,
    }
    assert payload["plans"][apple["id"]]["contacts"]["direction"] == "pull"
    assert payload["plans"][google["id"]]["tasks"]["lists"] == ["list-9"]
    # Capability summaries: declared contract, never qualified.
    assert set(payload["capabilities"]) == {"apple", "google"}
    for caps in payload["capabilities"].values():
        assert caps["qualified"] is False
    assert payload["capabilities"]["apple"]["mode"] == "local-apps"
    assert payload["capabilities"]["google"]["mode"] == "direct-cloud"
    assert payload["capabilities"]["apple"]["collections"]["tasks"]["limitations"]
    assert payload["counts"] == {
        "tasks": 0, "contacts": 0, "notes": 0, "calendar": 0, "mail": 0,
    }
    assert payload["conflicts"] == 0 and payload["pending_exports"] == 0


def test_sync_status_is_profile_scoped(store):
    _apple(store)
    store.configure(
        "other", "apple",
        {"enabled": True, "collections": {"tasks": {"lists": ["x"], "direction": "pull"}}},
    )
    payload = apps_api._sync_status_payload("default")
    assert len(payload["connections"]) == 1
    assert payload["connections"][0]["provider"] == "apple"


def test_sync_status_surfaces_conflicts_and_pending_counts(store):
    apple = _apple(store)
    record = store.save("default", "tasks", {"title": "T", "status": "todo"})
    store.conflict(apple["id"], "tasks:rem-1", record["id"], {"title": "Incoming"}, "v1")
    pending_record = store.save("default", "tasks", {"title": "P", "status": "todo"})
    store.begin_export(apple["id"], pending_record["id"], "tasks")
    payload = apps_api._sync_status_payload("default")
    assert payload["conflicts"] == 1
    assert payload["pending_exports"] == 1
    assert payload["counts"]["tasks"] == 2
    # Payload stays JSON-serialisable for the async handler.
    assert isinstance(json.dumps(payload), str)


async def test_sync_status_handler_returns_payload(store):
    from aiohttp.test_utils import make_mocked_request

    _apple(store)
    request = make_mocked_request("GET", "/api/snackbar/sync")
    response = await apps_api.sync_status(request)
    assert response.status == 200
    body = json.loads(response.text)
    assert body["plans"] and body["capabilities"]
