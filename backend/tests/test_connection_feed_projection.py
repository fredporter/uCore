"""Feed projection coverage: Reminders become tasks and activity, with contact attribution."""
from __future__ import annotations

import json

import pytest

from app.services.connections.engine import SyncEngine
from app.services.connections.store import CollectionStore


@pytest.fixture
def projection(tmp_path, monkeypatch):
    store = CollectionStore(tmp_path / "collection.sqlite3")
    monkeypatch.setattr(
        "app.services.feed_store.profile_feed_path", lambda profile: tmp_path / "activity.db"
    )
    engine = SyncEngine(store, {})
    contact = store.save(
        "tester",
        "contacts",
        {"title": "Alice", "emails": ["alice@example.com"], "phones": ["0400 000 000"]},
    )
    mail = store.save(
        "tester",
        "mail",
        {
            "title": "Quarterly report",
            "body": "Please review.",
            "sender": "Alice <alice@example.com>",
        },
    )
    task = store.save(
        "tester", "tasks", {"title": "Send the invoice", "body": "", "status": "todo"}
    )
    return {"engine": engine, "mail": mail, "task": task, "contact": contact, "tmp": tmp_path}


def activities(path):
    import sqlite3

    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute("SELECT * FROM user_activity")]
    finally:
        connection.close()


def test_reminders_and_mail_reach_the_feed(projection):
    projection["engine"].project_feed("tester")

    rows = activities(projection["tmp"] / "activity.db")
    sources = sorted(row["source"] for row in rows)
    assert sources == ["mail", "tasks"]


def test_mail_is_attributed_to_the_matching_contact(projection):
    projection["engine"].project_feed("tester")

    rows = {row["source"]: row for row in activities(projection["tmp"] / "activity.db")}
    metadata = json.loads(rows["mail"]["metadata"])
    assert metadata["contact_id"] == projection["contact"]["id"]
    assert metadata["contact"] == "Alice"
    assert metadata["kind"] == "mail"


def test_a_vip_contact_raises_the_activity_importance(projection):
    projection["engine"].store.save(
        "tester",
        "contacts",
        {"title": "Boss", "emails": ["boss@example.com"], "vip": True},
    )
    projection["engine"].store.save(
        "tester", "mail", {"title": "From the boss", "body": "hi", "sender": "Boss <boss@example.com>"}
    )

    projection["engine"].project_feed("tester")

    rows = {row["title"]: row for row in activities(projection["tmp"] / "activity.db")}
    boss = rows["From the boss"]
    metadata = json.loads(boss["metadata"])
    assert metadata["contact"] == "Boss"
    assert metadata["contact_vip"] is True
    assert boss["importance"] >= 0.9


def test_an_unmatched_activity_stays_unattributed(projection):
    projection["engine"].project_feed("tester")

    rows = {row["source"]: row for row in activities(projection["tmp"] / "activity.db")}
    metadata = json.loads(rows["tasks"]["metadata"])
    assert metadata["contact_id"] == ""
    assert metadata["contact"] == ""
    assert metadata["contact_vip"] is False
    assert metadata["sources"] == []


def test_an_activity_carries_the_provider_account_of_its_record(projection):
    connection = projection["engine"].store.configure("tester", "apple", {"collections": {}})
    projection["engine"].store.acknowledge(
        connection["id"], "mail:native-1", projection["mail"]["id"], {"title": "Quarterly report"}
    )

    projection["engine"].project_feed("tester")

    rows = {row["title"]: row for row in activities(projection["tmp"] / "activity.db")}
    metadata = json.loads(rows["Quarterly report"]["metadata"])
    assert metadata["sources"] == [
        {"provider": "apple", "account": "", "connection": connection["id"]}
    ]
