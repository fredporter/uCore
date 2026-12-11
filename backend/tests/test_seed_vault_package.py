"""K11 S1: digest-pinned seed package over the K10 content contract.

Fixtures are synthetic plates in ``tmp_path``; the committed plate/manifest
pair is verified against each other (drift between plate and manifest must
fail loudly, never silently install stale bytes).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from app.services import seed_vault as sv


def _plate(tmp_path: Path, *, version: str = "3.1.0", licence: str = "CC0-1.0",
           files: list[tuple[str, str]] | None = None) -> Path:
    if files is None:
        files = [
            ("Sandbox/README.md", "# Welcome\n\nStart here.\n"),
            ("Memory/README.md", "# Memory\n\nDurable notes.\n"),
        ]
    document = {
        "plate": {
            "id": "vault.user_vault_seed",
            "version": version,
            "domain": "vault",
            "seed_files": [{"path": path, "content": content} for path, content in files],
        },
        "seed_package": {
            "schema": sv.PACKAGE_SCHEMA,
            "seed_id": "vault.user_vault_seed",
            "licence": licence,
            "provenance": {"source": "builtin", "upstream": "uCore"},
        },
    }
    path = tmp_path / "plate.yaml"
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    return path


def test_builder_is_deterministic(tmp_path):
    plate = _plate(tmp_path)
    first, contents_a = sv.build_package(plate)
    second, contents_b = sv.build_package(plate)
    assert first["digest"] == second["digest"]
    assert contents_a == contents_b
    assert first["schema"] == "ucore-seed-vault/1"
    assert first["licence"] == "CC0-1.0"
    assert first["provenance"] == {"source": "builtin", "upstream": "uCore"}
    assert [row["path"] for row in first["files"]] == [
        "Memory/README.md", "Sandbox/README.md",
    ]
    for row in first["files"]:
        data = contents_a[row["path"]]
        assert row["sha256"] == hashlib.sha256(data).hexdigest()
        assert row["size"] == len(data)
        assert row["label"] == "seed"
        assert data.startswith(b"---\n")
        assert b"licence: CC0-1.0" in data
    assert sv.manifest_digest(first) == first["digest"]
    sv.validate_manifest(first)


def test_unknown_licence_fails_build_by_name(tmp_path):
    plate = _plate(tmp_path, licence="GPL-3.0")
    with pytest.raises(sv.SeedPackageError, match="allow-list"):
        sv.build_package(plate)


def test_credential_pattern_fails_build_by_name(tmp_path):
    plate = _plate(tmp_path, files=[
        ("Sandbox/README.md", "# Welcome\n\nToken sk-1234567890abcdefghijKL inside.\n"),
        ("Memory/README.md", "# Memory\n\nDurable notes.\n"),
    ])
    with pytest.raises(sv.SeedPackageError, match="Sandbox/README.md"):
        sv.build_package(plate)


def test_duplicate_content_fails_build(tmp_path):
    # Same body in the same parent folder: the per-folder titles then match
    # too, so the full bytes (frontmatter included) are true duplicates.
    plate = _plate(tmp_path, files=[
        ("Sandbox/one.md", "# Same\n\nBody.\n"),
        ("Sandbox/two.md", "# Same\n\nBody.\n"),
    ])
    with pytest.raises(sv.SeedPackageError, match="duplicate"):
        sv.build_package(plate)


def test_duplicate_path_fails_build(tmp_path):
    plate = _plate(tmp_path, files=[
        ("Sandbox/README.md", "# One\n"),
        ("Sandbox/README.md", "# Two\n"),
    ])
    with pytest.raises(sv.SeedPackageError, match="Duplicate seed file path"):
        sv.build_package(plate)


def test_traversal_path_fails_build(tmp_path):
    plate = _plate(tmp_path, files=[("../escape.md", "# Escape\n")])
    with pytest.raises(sv.SeedPackageError, match="Unsafe seed file path"):
        sv.build_package(plate)


def test_missing_seed_package_block_fails(tmp_path):
    plate = _plate(tmp_path)
    document = yaml.safe_load(plate.read_text(encoding="utf-8"))
    del document["seed_package"]
    plate.write_text(yaml.safe_dump(document), encoding="utf-8")
    with pytest.raises(sv.SeedPackageError, match="seed_package"):
        sv.build_package(plate)


def test_tampered_manifest_digest_refused(tmp_path):
    plate = _plate(tmp_path)
    manifest, _contents = sv.build_package(plate)
    tampered = dict(manifest, digest="0" * 64)
    with pytest.raises(sv.SeedPackageError, match="digest"):
        sv.validate_manifest(tampered)


def test_committed_plate_and_manifest_agree():
    manifest, contents = sv.load_package()
    assert manifest["schema"] == "ucore-seed-vault/1"
    assert manifest["seed_id"] == "vault.user_vault_seed"
    assert manifest["version"] == "3.1.0"
    assert manifest["licence"] == "CC0-1.0"
    assert manifest["licence"] in {"CC0-1.0", "public-domain", "CC-BY-4.0"}
    assert len(manifest["files"]) == 2
    for row in manifest["files"]:
        assert hashlib.sha256(contents[row["path"]]).hexdigest() == row["sha256"]
    committed = json.loads(sv.MANIFEST_PATH.read_text(encoding="utf-8"))
    assert committed["digest"] == manifest["digest"]
