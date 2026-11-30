"""Feed activity collapse: windowing, link repointing, archive and receipts."""
from __future__ import annotations

import hashlib
import json
import sqlite3

import pytest

from app.services import activity_prune
from app.services.feed_store import FeedServer


def make_pod(tmp_path) -> sqlite3.Connection:
    path = tmp_path / "activity.db"
    FeedServer(str(path)).close()
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def add(connection, *, title="Action from Eve", content="Please update the docs.",
        ts=None, source="bitchat", kind="message", external_id=None):
    connection.execute(
        """INSERT INTO user_activity (source, external_id, type, title, content, timestamp)
           VALUES (?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP))""",
        (source, external_id, kind, title, content, ts),
    )
    connection.commit()
    return connection.execute("SELECT max(id) AS id FROM user_activity").fetchone()["id"]


def test_plan_groups_identical_recent_activities(tmp_path):
    connection = make_pod(tmp_path)
    for _ in range(3):
        add(connection)

    report = activity_prune.plan(tmp_path / "activity.db")

    assert report["activities"] == 3
    assert report["groups"] == 1
    assert report["duplicates"] == 2


def test_plan_keeps_different_content_apart(tmp_path):
    connection = make_pod(tmp_path)
    add(connection, content="First subject.")
    add(connection, content="Second subject.")

    assert activity_prune.plan(tmp_path / "activity.db")["groups"] == 0


def test_plan_respects_the_window(tmp_path):
    connection = make_pod(tmp_path)
    add(connection)
    add(connection, ts="2026-11-20 09:00:00")

    assert activity_prune.plan(tmp_path / "activity.db")["groups"] == 0
    assert activity_prune.plan(tmp_path / "activity.db", all_time=True)["groups"] == 1


def test_apply_keeps_the_earliest_and_archives_the_rest(tmp_path):
    connection = make_pod(tmp_path)
    keeper = add(connection)
    first = add(connection)
    add(connection)
    connection.execute(
        "INSERT INTO task_activity_links (task_id, activity_id) VALUES ('task-1', ?)", (first,)
    )
    connection.commit()
    connection.close()
    archive = tmp_path / "archive"

    report = activity_prune.apply(tmp_path / "activity.db", archive=archive)

    assert report["removed"] == 2
    assert report["before"] == 3
    assert report["after"] == 1
    check = sqlite3.connect(tmp_path / "activity.db")
    assert [row[0] for row in check.execute("SELECT id FROM user_activity")] == [keeper]
    assert [row[0] for row in check.execute("SELECT activity_id FROM task_activity_links")] == [keeper]
    metadata = json.loads(check.execute("SELECT metadata FROM user_activity").fetchone()[0])
    assert metadata["duplicates_collapsed"] == 2
    check.close()

    receipt = json.loads(open(report["receipt"], encoding="utf-8").read())
    assert receipt["schema"] == "ucore.activity.prune/1"
    assert receipt["actor"] == "activity-prune"
    manifest = json.loads(open(receipt["manifest"], encoding="utf-8").read())
    dump = open(report["archive"] + "/" + manifest["file"], "rb").read()
    assert hashlib.sha256(dump).hexdigest() == manifest["sha256"]
    assert len(dump.decode("utf-8").strip().splitlines()) == 2


def test_apply_is_idempotent(tmp_path):
    connection = make_pod(tmp_path)
    add(connection)
    add(connection)
    connection.close()
    archive = tmp_path / "archive"

    activity_prune.apply(tmp_path / "activity.db", archive=archive)
    second = activity_prune.apply(tmp_path / "activity.db", archive=archive)

    assert second["removed"] == 0
    assert second["archive"] == ""
    assert len(list(archive.iterdir())) == 1


def test_missing_pod_is_refused(tmp_path):
    with pytest.raises(activity_prune.ActivityPruneError, match="does not exist"):
        activity_prune.plan(tmp_path / "missing.db")


def test_ingest_suppresses_a_repeat_inside_the_window(tmp_path):
    server = FeedServer(str(tmp_path / "activity.db"))
    try:
        first = server.ingest_activity_sync(source="bitchat", type="message", title="Eve", content="Same.")
        repeat = server.ingest_activity_sync(source="bitchat", type="message", title="Eve", content="Same.")
        other = server.ingest_activity_sync(source="bitchat", type="message", title="Eve", content="Different.")
    finally:
        server.close()

    assert repeat["deduplicated"] is True
    assert repeat["id"] == first["id"]
    assert other["id"] != first["id"]
