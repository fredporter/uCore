"""Depot adoption: an untracked file becomes a manifest entry and a catalogue capsule."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("depot_adopt", SCRIPTS / "depot_adopt.py")
adopt_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(adopt_mod)


def depot(tmp_path: Path, payload: bytes = b"BBC BASIC") -> Path:
    root = tmp_path / "Depot"
    (root / "artifacts" / "asset").mkdir(parents=True)
    (root / "artifacts" / "asset" / "thing.zip").write_bytes(payload)
    (root / "depot_manifest.json").write_text("{}\n", encoding="utf-8")
    return root


def catalogue() -> dict:
    return {"schema": "sonic.catalogue/1", "titles": [], "managed_lanes": []}


def test_adoption_writes_a_manifest_entry_and_a_capsule(tmp_path):
    root = depot(tmp_path)
    data = catalogue()

    summary = adopt_mod.adopt(
        root, data,
        relative_path="artifacts/asset/thing.zip",
        artifact_id="thing-runtime", kind="package", version="1",
        title="Thing", licence="MIT",
    )

    manifest = json.loads((root / "depot_manifest.json").read_text(encoding="utf-8"))
    entry = manifest["thing-runtime"]
    assert entry["sha256"] == summary["sha256"]
    assert entry["size_bytes"] == len(b"BBC BASIC")
    assert entry["relative_path"] == "artifacts/asset/thing.zip"

    capsules = data["titles"][0]["editions"][0]["capsules"]
    assert capsules[0]["id"] == "thing-runtime"
    assert capsules[0]["sha256"] == entry["sha256"]


def test_repointing_an_id_at_different_bytes_is_refused(tmp_path):
    """An id that names two different things is worse than no id at all."""
    root = depot(tmp_path, payload=b"one")
    adopt_mod.adopt(root, catalogue(), relative_path="artifacts/asset/thing.zip",
                    artifact_id="thing-runtime", kind="package", version="1",
                    title="Thing", licence="")
    (root / "artifacts" / "asset" / "thing.zip").write_bytes(b"two")

    try:
        adopt_mod.adopt(root, catalogue(), relative_path="artifacts/asset/thing.zip",
                        artifact_id="thing-runtime", kind="package", version="2",
                        title="Thing", licence="")
    except SystemExit as error:
        assert "different digest" in str(error)
    else:  # pragma: no cover
        raise AssertionError("silently repointing an id must fail")


def test_a_missing_file_is_refused(tmp_path):
    root = depot(tmp_path)

    try:
        adopt_mod.adopt(root, catalogue(), relative_path="artifacts/asset/nope.zip",
                        artifact_id="nope", kind="package", version="1",
                        title="Nope", licence="")
    except SystemExit as error:
        assert "does not exist" in str(error)
    else:  # pragma: no cover
        raise AssertionError("adopting a missing file must fail")


def test_a_path_outside_the_depot_is_refused(tmp_path):
    root = depot(tmp_path)
    (tmp_path / "outside.zip").write_bytes(b"x")

    try:
        adopt_mod.adopt(root, catalogue(), relative_path="../outside.zip",
                        artifact_id="outside", kind="package", version="1",
                        title="Outside", licence="")
    except SystemExit as error:
        assert "outside the Depot" in str(error)
    else:  # pragma: no cover
        raise AssertionError("a file outside the Depot is not a Depot artifact")


def test_re_adopting_the_same_bytes_is_idempotent(tmp_path):
    root = depot(tmp_path)
    data = catalogue()
    kwargs = dict(relative_path="artifacts/asset/thing.zip", artifact_id="thing-runtime",
                  kind="package", version="1", title="Thing", licence="")

    adopt_mod.adopt(root, data, **kwargs)
    adopt_mod.adopt(root, data, **kwargs)

    manifest = json.loads((root / "depot_manifest.json").read_text(encoding="utf-8"))
    assert list(manifest) == ["thing-runtime"]
    assert len(data["titles"][0]["editions"]) == 1


def test_the_title_is_the_artifact_id(tmp_path):
    """Trimming the last segment produced titles called "retro" and "sonic-font"."""
    root = depot(tmp_path)
    data = catalogue()

    adopt_mod.adopt(root, data, relative_path="artifacts/asset/thing.zip",
                    artifact_id="basic-runtime", kind="package", version="1",
                    title="Basic", licence="")

    assert data["titles"][0]["id"] == "basic-runtime"
    assert data["titles"][0]["title"] == "Basic"
