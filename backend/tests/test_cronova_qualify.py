"""Cronova qualification contract: manifest lookup, digests and fixture DAG shape.

The live qualification needs the pinned Depot artifact, so these tests cover the
parts that must not drift: reading the id-keyed Depot manifest, refusing a digest
mismatch, and generating DAGs whose dependency edges are what the assertions expect.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

MODULE_PATH = Path(__file__).resolve().parents[2] / "scripts" / "cronova_qualify.py"
spec = importlib.util.spec_from_file_location("cronova_qualify", MODULE_PATH)
qualify_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(qualify_mod)


def test_manifest_lookup_reads_an_id_keyed_manifest(tmp_path):
    (tmp_path / "depot_manifest.json").write_text(json.dumps({
        "cronova-v0.5.0-darwin-arm64": {
            "kind": "tool",
            "version": "0.5.0",
            "relative_path": "cronova_darwin_arm64.tar.gz",
            "sha256": "be95b879",
        }
    }), encoding="utf-8")

    entry = qualify_mod.artifact_entry(tmp_path, "cronova-v0.5.0-darwin-arm64")

    assert entry["id"] == "cronova-v0.5.0-darwin-arm64"
    assert entry["relative_path"] == "cronova_darwin_arm64.tar.gz"


def test_manifest_lookup_accepts_a_list_manifest(tmp_path):
    (tmp_path / "depot_manifest.json").write_text(json.dumps(
        {"artifacts": [{"id": "example", "relative_path": "example.tgz"}]}
    ), encoding="utf-8")

    assert qualify_mod.artifact_entry(tmp_path, "example")["relative_path"] == "example.tgz"


def test_unknown_artifact_is_an_error(tmp_path):
    (tmp_path / "depot_manifest.json").write_text("{}", encoding="utf-8")

    with pytest.raises(qualify_mod.QualifyError):
        qualify_mod.artifact_entry(tmp_path, "absent")


def test_missing_manifest_is_an_error(tmp_path):
    with pytest.raises(qualify_mod.QualifyError):
        qualify_mod.artifact_entry(tmp_path, "anything")


def test_digest_mismatch_stops_qualification(tmp_path, monkeypatch):
    archive = tmp_path / "cronova_darwin_arm64.tar.gz"
    archive.write_bytes(b"not the pinned bytes")
    (tmp_path / "depot_manifest.json").write_text(json.dumps({
        "cronova-v0.5.0-darwin-arm64": {"relative_path": archive.name, "sha256": "0" * 64}
    }), encoding="utf-8")
    monkeypatch.setenv("SONIC_DEPOT_ROOT", str(tmp_path))

    with pytest.raises(qualify_mod.QualifyError, match="digest mismatch"):
        qualify_mod.qualify("cronova-v0.5.0-darwin-arm64")


def test_dependency_dag_declares_its_edge(tmp_path):
    dag = yaml.safe_load(qualify_mod.DEPENDENCY_DAG.format(out=tmp_path))

    assert dag["dag_id"] == "qualify_dependency"
    tasks = {task["id"]: task for task in dag["tasks"]}
    assert tasks["publish"]["deps"] == ["prepare"]
    assert tasks["prepare"].get("deps") is None


def test_blocked_dag_requires_all_success(tmp_path):
    dag = yaml.safe_load(qualify_mod.BLOCKED_DAG.format(out=tmp_path))

    tasks = {task["id"]: task for task in dag["tasks"]}
    assert tasks["dependent"]["deps"] == ["broken"]
    assert tasks["dependent"]["trigger_rule"] == "all_success"
    assert "exit 3" in tasks["broken"]["command"]
