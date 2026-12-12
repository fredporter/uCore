"""Spool compact: duplicate archives, index, receipts and dangling references."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.services import spool_compact

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI = REPO_ROOT / "scripts" / "spool_compact.py"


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


def _tree_hashes(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _run_cli(spool, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "UDOS_HOME": str(spool["home"]),
        "UCORE_LOGS_DIR": str(spool["logs"]),
        "PYTHONPATH": str(REPO_ROOT / "backend"),
    }
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(REPO_ROOT),
        check=False,
    )


def test_plan_tie_breaks_equal_timestamps_by_filename(spool):
    stamp = "2026-11-30T00:00:00+00:00"
    for name in ("spool_demo_c.json.gz", "spool_demo_a.json.gz", "spool_demo_b.json.gz"):
        write_archive(spool, name, timestamp=stamp)

    report = spool_compact.plan()

    assert report["merges"][0]["keep"] == "spool_demo_a.json.gz"
    assert report["merges"][0]["duplicates"] == [
        "spool_demo_b.json.gz",
        "spool_demo_c.json.gz",
    ]


def test_apply_unions_superseded_across_runs(spool):
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00")
    spool_compact.apply()

    write_archive(spool, "spool_demo_c.json.gz", timestamp="2026-11-30T02:00:00+00:00")
    spool_compact.apply()

    index = json.loads(spool_compact.index_path().read_text(encoding="utf-8"))
    group = next(iter(index["groups"].values()))
    assert group["canonical"] == "spool_demo_a.json.gz"
    assert group["superseded"] == ["spool_demo_b.json.gz", "spool_demo_c.json.gz"]


def test_detangle_reports_missing_superseded_archive(spool):
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00")
    report = spool_compact.apply()
    archived = (
        spool["home"]
        / "flow"
        / "archive"
        / Path(report["archive"]).name
        / "spool_demo_b.json.gz"
    )
    assert archived.exists()
    archived.unlink()

    detangled = spool_compact.detangle()

    assert detangled["missing_archives"] == [
        {
            "essence_sha256": detangled["missing_archives"][0]["essence_sha256"],
            "superseded": "spool_demo_b.json.gz",
            "archive_path": str(archived),
        }
    ]


def test_every_removal_carries_hash_and_archive_path(spool):
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    duplicate = write_archive(
        spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00"
    )
    original_hash = hashlib.sha256(duplicate.read_bytes()).hexdigest()

    report = spool_compact.apply()
    archive_dir = Path(report["archive"])
    manifest = json.loads((archive_dir / "manifest.json").read_text(encoding="utf-8"))
    receipt = json.loads((archive_dir / "receipt.json").read_text(encoding="utf-8"))
    index = json.loads(spool_compact.index_path().read_text(encoding="utf-8"))
    group = next(iter(index["groups"].values()))

    for entry in (manifest["archived"][0], receipt["archived"][0]):
        assert entry["sha256"] == original_hash
        assert entry["archive"] == "spool_demo_b.json.gz"
        assert entry["archive_path"] == str(archive_dir / "spool_demo_b.json.gz")

    assert group["archive_path"] == str(archive_dir / "spool_demo_b.json.gz")
    assert group["sha256"] == original_hash
    assert group["archives"] == [
        {
            "superseded": "spool_demo_b.json.gz",
            "archive_path": str(archive_dir / "spool_demo_b.json.gz"),
            "sha256": original_hash,
        }
    ]


def test_cli_check_changes_nothing(spool):
    assert CLI.exists(), "scripts/spool_compact.py --check is required by 01a69"
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00")
    before = _tree_hashes(spool["home"].parent)

    checked = _run_cli(spool, "--check", "--json")

    assert checked.returncode == 0, checked.stderr
    payload = json.loads(checked.stdout)
    assert payload["plan"]["duplicates"] == 1
    assert payload["detangle"]["action"] == "detangle"
    assert _tree_hashes(spool["home"].parent) == before


def test_cli_apply_produces_manifest_receipt_and_index(spool):
    assert CLI.exists(), "scripts/spool_compact.py --apply is required by 01a69"
    write_archive(spool, "spool_demo_a.json.gz", timestamp="2026-11-30T00:00:00+00:00")
    write_archive(spool, "spool_demo_b.json.gz", timestamp="2026-11-30T01:00:00+00:00")

    applied = _run_cli(spool, "--apply", "--json")

    assert applied.returncode == 0, applied.stderr
    payload = json.loads(applied.stdout)
    assert payload["archived"] == 1
    assert spool_compact.index_path().exists()
    assert Path(payload["receipt"]).exists()
    assert Path(payload["receipt"]).with_name("manifest.json").exists()
