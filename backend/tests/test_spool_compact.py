"""Spool compact: duplicate archives, index, receipts and dangling references."""
from __future__ import annotations

import gzip
import hashlib
import json

import pytest

from app.services import spool_compact


@pytest.fixture
def spool(tmp_path, monkeypatch):
    logs = tmp_path / "logs"
    logs.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(spool_compact.settings, "logs_dir", logs)
    monkeypatch.setattr(spool_compact.settings, "udos_home", home)
    return {"logs": logs, "home": home}


def write_archive(spool, name, *, component="demo", version="1", event="archive",
                  salvaged=None, backup=None, timestamp="2026-11-30T00:00:00+00:00"):
    record = {
        "event": event,
        "timestamp": timestamp,
        "component": {"id": component, "type": "plate", "version": version},
        "salvaged": salvaged or {"payload": "same"},
        "lessons": ["keep it"],
        "backup": backup,
        "errors": [],
        "schema": {},
    }
    path = spool["logs"] / name
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        json.dump(record, handle)
    return path


def test_plan_groups_identical_essence(spool):
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00")
    write_archive(spool, "spool_demo_c.json.gz", timestamp="2026-11-30T02:00:00+00:00")
    write_archive(spool, "spool_demo_other.json.gz", version="2", timestamp="2026-11-30T03:00:00+00:00")

    report = spool_compact.plan()

    assert report["archives"] == 4
    assert report["groups"] == 1
    assert report["duplicates"] == 2
    assert report["merges"][0]["keep"] == "spool_demo_a.json.gz"


def test_plan_ignores_timestamps_but_not_versions(spool):
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T05:00:00+00:00")

    assert spool_compact.plan()["groups"] == 1

    write_archive(spool, "spool_demo_v2.json.gz", version="2", timestamp="2026-11-30T06:00:00+00:00")
    assert spool_compact.plan()["groups"] == 1


def test_plan_reports_a_dangling_backup(spool):
    write_archive(spool, "spool_demo_a.json.gz", backup=str(spool["logs"] / "missing.bak"))

    report = spool_compact.plan()

    assert report["dangling"] == [
        {"archive": "spool_demo_a.json.gz", "backup": str(spool["logs"] / "missing.bak")}
    ]


def test_apply_moves_duplicates_and_indexes_them(spool):
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    duplicate = write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00")
    original = duplicate.read_bytes()

    report = spool_compact.apply()

    remaining = sorted(path.name for path in (spool["logs"]).glob("spool_*.json.gz"))
    assert remaining == ["spool_demo_a.json.gz"]
    assert report["archived"] == 1
    assert report["before"] == 2
    assert report["after"] == 1

    manifest = json.loads(open(str(spool["home"] / "flow" / "archive" / report["archive"].split("/")[-1] / "manifest.json")).read())
    entry = manifest["archived"][0]
    moved = spool["home"] / "flow" / "archive" / report["archive"].split("/")[-1] / entry["archive"]
    assert moved.read_bytes() == original
    assert entry["sha256"] == hashlib.sha256(moved.read_bytes()).hexdigest()

    index = json.loads(open(report["index"], encoding="utf-8").read())
    group = next(iter(index["groups"].values()))
    assert group["canonical"] == "spool_demo_a.json.gz"
    assert group["superseded"] == ["spool_demo_b.json.gz"]


def test_apply_is_idempotent(spool):
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00")

    spool_compact.apply()
    second = spool_compact.apply()

    assert second["archived"] == 0
    assert second["archive"] == ""


def test_detangle_reports_a_missing_canonical(spool):
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00")
    spool_compact.apply()
    (spool["logs"] / "spool_demo_a.json.gz").unlink()

    report = spool_compact.detangle()

    assert report["missing_canonical"] and report["missing_canonical"][0]["canonical"] == "spool_demo_a.json.gz"
