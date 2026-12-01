"""Depot reconcile: every file declared, or ignored with a reason."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("depot_reconcile", SCRIPTS / "depot_reconcile.py")
reconcile_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(reconcile_mod)


def depot(tmp_path: Path, *, manifest=None, ignore=None) -> Path:
    root = tmp_path / "Depot"
    (root / "artifacts").mkdir(parents=True)
    (root / "artifacts" / "thing.tar.gz").write_bytes(b"thing")
    (root / "depot_manifest.json").write_text(
        json.dumps(manifest if manifest is not None else {
            "thing": {"id": "thing", "kind": "package", "relative_path": "artifacts/thing.tar.gz",
                      "sha256": "0" * 64},
        }), encoding="utf-8")
    if ignore is not None:
        (root / "depot_ignore.json").write_text(json.dumps({"ignored": ignore}), encoding="utf-8")
    return root


def test_a_declared_file_is_covered(tmp_path):
    report = reconcile_mod.reconcile(depot(tmp_path))

    assert "artifacts/thing.tar.gz" not in report["undeclared"]


def test_an_undeclared_file_is_an_error(tmp_path):
    root = depot(tmp_path)
    (root / "artifacts" / "stray.bin").write_bytes(b"stray")

    report = reconcile_mod.reconcile(root)

    assert report["undeclared"] == ["artifacts/stray.bin"]
    assert report["ok"] is False


def test_a_bundle_directory_covers_its_files(tmp_path):
    root = depot(tmp_path, manifest={
        "fonts": {"id": "fonts", "kind": "bundle", "relative_path": "artifacts/fonts",
                  "sha256": "0" * 64, "files": 1},
    })
    (root / "artifacts" / "thing.tar.gz").unlink()  # this manifest declares only the bundle
    (root / "artifacts" / "fonts").mkdir()
    (root / "artifacts" / "fonts" / "a.ttf").write_bytes(b"font")

    report = reconcile_mod.reconcile(root)

    assert report["ok"] is True
    assert report["bundles"] == ["artifacts/fonts"]


def test_an_ignore_prefix_covers_generated_receipts(tmp_path):
    root = depot(tmp_path, ignore=[{"path": "receipts/", "reason": "audit only"}])
    (root / "receipts").mkdir()
    (root / "receipts" / "another.json").write_text("{}", encoding="utf-8")

    report = reconcile_mod.reconcile(root)

    assert report["ok"] is True
    reasons = {item["reason"] for item in report["ignored"]}
    assert reasons == {"audit only"}


def test_an_ignore_entry_without_a_reason_still_reports_empty(tmp_path):
    root = depot(tmp_path, ignore=[{"path": "receipts/"}])
    (root / "receipts").mkdir()
    (root / "receipts" / "another.json").write_text("{}", encoding="utf-8")

    report = reconcile_mod.reconcile(root)

    assert report["ok"] is True
    assert report["ignored"][0]["reason"] == ""


def test_ds_store_and_bookkeeping_are_never_artifacts(tmp_path):
    root = depot(tmp_path)
    (root / ".DS_Store").write_bytes(b"junk")
    (root / "README.md").write_text("# Depot", encoding="utf-8")

    report = reconcile_mod.reconcile(root)

    assert report["undeclared"] == []
