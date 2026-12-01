"""Contact taxonomy: timeline attribution, ambiguity and the rebuildable index."""
from __future__ import annotations

import hashlib
import json
import sqlite3

import pytest

from app.services import contact_taxonomy as taxonomy
from app.services.connections.store import CollectionStore
from app.services.feed_store import FeedServer


@pytest.fixture
def world(tmp_path, monkeypatch):
    pod = tmp_path / "activity.db"
    FeedServer(str(pod)).close()
    tasker = tmp_path / "tasks"
    tasker.mkdir()
    home = tmp_path / "home"
    home.mkdir()

    store = CollectionStore(tmp_path / "connections.sqlite3")
    alice = store.save("alice", "contacts", {"title": "Alice Smith", "emails": ["alice@example.com"]})
    sam_one = store.save("alice", "contacts", {"title": "Sam", "emails": ["sam1@example.com"]})
    sam_two = store.save("alice", "contacts", {"title": "Sam", "emails": ["sam2@example.com"]})
    bob = store.save("alice", "contacts", {"title": "Bob Jones", "emails": ["bob@example.com"]})

    monkeypatch.setattr("app.services.feed_store.profile_feed_path", lambda profile: pod)
    monkeypatch.setattr("app.flow.task_store.default_tasker_dir", lambda: tasker)
    monkeypatch.setattr("app.services.connections.store.CollectionStore", lambda: store)
    monkeypatch.setattr(taxonomy.settings, "udos_home", home)

    def add_activity(title, metadata, source="mail"):
        connection = sqlite3.connect(pod)
        cursor = connection.execute(
            "INSERT INTO user_activity (source, type, title, content, metadata) VALUES (?,?,?,?,?)",
            (source, source, title, "", json.dumps(metadata)),
        )
        connection.commit()
        activity_id = cursor.lastrowid
        connection.close()
        return activity_id

    def add_task(title, binder):
        path = tasker / "sandbox" / f"todo-{title.lower().replace(' ', '-')}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "---\n"
            f"id: {title.lower().replace(' ', '-')}\n"
            "board: sandbox\nstatus: todo\npriority: medium\nsource: manual\n"
            f"source_id: {title.lower().replace(' ', '-')}\ncreated: '2026-11-30T00:00:00Z'\n"
            f"updated: '2026-11-30T00:00:00Z'\nbinder: {binder}\ntags: user\nprofile: default\n"
            "---\n\n"
            f"# {title}\n\n## Summary\nDo the thing.\n",
            encoding="utf-8",
        )
        return title.lower().replace(" ", "-")

    def link_task(task_id, activity_id):
        connection = sqlite3.connect(pod)
        connection.execute(
            "INSERT INTO task_activity_links (task_id, activity_id) VALUES (?, ?)",
            (task_id, activity_id),
        )
        connection.commit()
        connection.close()

    return {
        "store": store,
        "alice": alice["id"],
        "sam_one": sam_one["id"],
        "sam_two": sam_two["id"],
        "bob": bob["id"],
        "pod": pod,
        "home": home,
        "add_activity": add_activity,
        "add_task": add_task,
        "link_task": link_task,
    }


def test_timeline_attributes_by_id_then_by_unique_name(world):
    by_id = world["add_activity"]("Invoice", {"contact_id": world["alice"], "contact": "Alice Smith", "kind": "mail"})
    by_name = world["add_activity"]("Meeting", {"contact": "Alice Smith", "kind": "calendar"})
    world["add_activity"]("Newsletter", {"contact": "Someone Else", "kind": "mail"})

    report = taxonomy.timeline("alice", world["alice"])

    ids = [item["id"] for item in report["activities"]]
    assert ids == [by_name, by_id]
    assert report["counts"]["activities"] == 2
    assert report["name_attribution"] == "id"


def test_timeline_never_guesses_an_ambiguous_name(world):
    world["add_activity"]("Sam one note", {"contact": "Sam", "kind": "mail"})
    mine = world["add_activity"]("Sam two by id", {"contact_id": world["sam_two"], "kind": "mail"})

    report = taxonomy.timeline("alice", world["sam_two"])

    assert [item["id"] for item in report["activities"]] == [mine]
    assert report["name_attribution"] == "id-only (ambiguous name)"


def test_timeline_carries_linked_tasks_and_binders(world):
    activity_id = world["add_activity"]("Shared invoice", {"contact_id": world["alice"], "kind": "mail"})
    task_id = world["add_task"]("Pay invoice", "Project X")
    world["link_task"](task_id, activity_id)

    report = taxonomy.timeline("alice", world["alice"])

    assert [task["title"] for task in report["tasks"]] == ["Pay invoice"]
    assert report["binders"] == [{"binder": "Project X", "tasks": [task_id]}]
    assert report["counts"] == {"activities": 1, "tasks": 1, "binders": 1}


def test_rebuild_index_writes_entries_and_a_hashed_receipt(world):
    world["add_activity"]("Invoice", {"contact_id": world["alice"], "kind": "mail"})

    receipt = taxonomy.rebuild_index("alice")

    index = json.loads(open(receipt["index"], encoding="utf-8").read())
    assert index["contacts"] == 4
    assert receipt["sha256"] == hashlib.sha256(open(receipt["index"], "rb").read()).hexdigest()
    alice_entry = next(item for item in index["entries"] if item["id"] == world["alice"])
    assert alice_entry["activities"] == 1
    stored = json.loads(open(alice_entry["file"], encoding="utf-8").read())
    assert stored["emails"] == ["alice@example.com"]
    assert "body" not in stored


def test_timeline_refuses_an_unknown_contact(world):
    with pytest.raises(taxonomy.TaxonomyError, match="not found"):
        taxonomy.timeline("alice", "missing")
