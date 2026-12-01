"""Contacts dedupe: dump parsing, grouping, snapshot manifests and merge receipts."""
from __future__ import annotations

import hashlib
import json

import pytest

from app.services import contacts_dedupe as dedupe

GROUP_SEP = "\x1f"
DUMP = (
    "A\tAlice\tAcme\tEngineer\tmet at work\talice@example.com\t0400 111 222\tG1\n"
    "B\tAlice A\tAcme\t\tsame person\talice@example.com\t\t\n"
    "C\tBob\t\t\t\tbob@example.com\t0400 333 444\t\n"
    + GROUP_SEP
    + "G1\tFriends\n"
)


def test_parse_dump_reads_people_and_groups():
    parsed = dedupe.parse_dump(DUMP)

    assert len(parsed["people"]) == 3
    assert parsed["people"][0]["emails"] == ["alice@example.com"]
    assert parsed["people"][0]["company"] == "Acme"
    assert parsed["people"][0]["jobtitle"] == "Engineer"
    assert parsed["people"][0]["groups"] == ["G1"]
    assert parsed["groups"] == [{"id": "G1", "name": "Friends"}]


def test_report_groups_people_that_share_an_email():
    report = dedupe.report(runner=lambda script: DUMP)

    assert report["schema"] == "ucore.contacts.dedupe/1"
    assert report["people"] == 3
    assert report["groups"] == 1
    assert report["redundant"] == 1
    assert report["detail"][0]["keep"] == "A"
    assert report["detail"][0]["ids"] == ["A", "B"]


def test_report_groups_people_that_share_a_phone():
    dump = "X\tOne\t\t\t0400 555 666\t\nY\tTwo\t\t\t+61 400 555 666\t\n" + GROUP_SEP

    report = dedupe.report(runner=lambda script: dump)

    assert report["groups"] == 1
    assert report["detail"][0]["ids"] == ["X", "Y"]


def test_unrelated_people_are_not_grouped():
    report = dedupe.report(runner=lambda script: DUMP)

    assert "C" not in report["detail"][0]["ids"]


def test_snapshot_writes_json_and_a_verified_manifest(tmp_path):
    result = dedupe.snapshot(runner=lambda script: DUMP, archive=tmp_path)

    manifest = json.loads(open(result["manifest_path"], encoding="utf-8").read())
    dump = open(result["archive"] + "/contacts.json", "rb").read()
    assert manifest["people"] == 3
    assert manifest["groups"] == 1
    assert manifest["sha256"] == hashlib.sha256(dump).hexdigest()
    assert json.loads(dump)["groups"] == [{"id": "G1", "name": "Friends"}]


def test_merge_refuses_without_a_snapshot_manifest(tmp_path):
    with pytest.raises(dedupe.ContactsDedupeError, match="unreadable"):
        dedupe.merge_group(
            {"keep": "A", "ids": ["A", "B"]}, snapshot_manifest=tmp_path / "missing.json"
        )


def test_merge_refuses_a_foreign_manifest(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"schema": "other/1", "sha256": "x"}))

    with pytest.raises(dedupe.ContactsDedupeError, match="not a contacts dedupe snapshot"):
        dedupe.merge_group({"keep": "A", "ids": ["A", "B"]}, snapshot_manifest=manifest)


def test_merge_writes_a_receipt_naming_the_snapshot(tmp_path):
    snapshot = dedupe.snapshot(runner=lambda script: DUMP, archive=tmp_path / "archive")
    calls = []

    def runner(script):
        calls.append(script)
        return {"keep": "A", "merged": 1, "name": "Alice"}

    receipt = dedupe.merge_group(
        {"keep": "A", "ids": ["A", "B"], "names": ["Alice", "Alice A"]},
        snapshot_manifest=snapshot["manifest_path"],
        runner=runner,
        archive=tmp_path / "merge",
    )

    assert calls and '"duplicates": ["B"]' in calls[0]
    assert receipt["snapshot_sha256"] == snapshot["sha256"]
    assert receipt["merged"] == 1
    stored = json.loads(open(receipt["receipt"], encoding="utf-8").read())
    assert stored["actor"] == "contacts-dedupe"
    assert stored["keep"] == "A"


def test_store_report_is_empty_for_a_profile_without_contacts(tmp_path, monkeypatch):
    from app.services.connections.store import CollectionStore

    store = CollectionStore(tmp_path / "collection.sqlite3")
    monkeypatch.setattr("app.services.connections.store.CollectionStore", lambda: store)

    result = dedupe.store_report("tester")

    assert result["contacts"] == 0
    assert result["pairs"] == []


def test_import_apple_mirrors_rows_idempotently(tmp_path, monkeypatch):
    from app.services.connections.store import CollectionStore

    store = CollectionStore(tmp_path / "collection.sqlite3")
    connection = store.configure(
        "tester",
        "apple",
        {
            "enabled": True,
            "collections": {
                "contacts": {"lists": ["all"], "direction": "pull", "target": "all"}
            },
        },
    )
    monkeypatch.setattr("app.services.connections.store.CollectionStore", lambda: store)

    class Adapter:
        def pull(self, connection, kind, scope):
            return [
                {"id": "r1", "version": "1", "data": {"title": "Alice", "emails": ["a@x"]}},
                {"id": "r2", "version": "1", "data": {"title": "Bob", "emails": ["b@x"]}},
            ]

    first = dedupe.import_apple("tester", connection["id"], adapter=Adapter(), archive=tmp_path / "a")
    second = dedupe.import_apple("tester", connection["id"], adapter=Adapter(), archive=tmp_path / "a")

    assert first["created"] == 2 and first["updated"] == 0
    assert second["created"] == 0 and second["updated"] == 2
    assert len(store.records("tester", kind="contacts")) == 2
    assert store.replica(connection["id"], "contacts:r1") is not None



def test_import_apple_can_read_one_dump(tmp_path, monkeypatch):
    from app.services.connections.store import CollectionStore

    store = CollectionStore(tmp_path / "collection.sqlite3")
    connection = store.configure(
        "tester",
        "apple",
        {
            "enabled": True,
            "collections": {
                "contacts": {
                    "lists": ["all"],
                    "direction": "pull",
                    "target": "all",
                    "vip_group": "G1",
                }
            },
        },
    )
    monkeypatch.setattr("app.services.connections.store.CollectionStore", lambda: store)
    monkeypatch.setattr(dedupe, "run_text", lambda script, **kwargs: DUMP)

    result = dedupe.import_apple("tester", connection["id"], from_dump=True, archive=tmp_path / "a")

    assert result["created"] == 3
    records = store.records("tester", kind="contacts")
    alice = next(record for record in records if record["data"]["title"] == "Alice")
    assert alice["data"]["company"] == "Acme"
    assert alice["data"]["jobtitle"] == "Engineer"
    assert alice["data"]["emails"] == ["alice@example.com"]
    assert alice["data"]["groups"] == ["Friends"]
    assert alice["data"]["vip"] is True
    bob = next(record for record in records if record["data"]["title"] == "Bob")
    assert bob["data"]["vip"] is False

