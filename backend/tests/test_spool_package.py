"""Portable SPOOL packages: complete/incremental, tamper and safe restore."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.spool_package import (
    CorruptPackage,
    MissingBase,
    PackageError,
    UnsafePath,
    export_package,
    import_package,
    load_manifest,
    manifest_digest,
    preview_restore,
    restore,
    verify_package,
)
from app.services.vault_history import VaultHistoryStore, canonical_json, sha256_bytes

TEXT = b"# Notes\n\n" + b"stable line\n" * 200
BINARY = bytes(range(256)) * 4


@pytest.fixture
def store(tmp_path: Path) -> VaultHistoryStore:
    return VaultHistoryStore(
        root=tmp_path / "History",
        staging_root=tmp_path / "staging",
        index_path=tmp_path / "index.sqlite3",
        min_saving_bytes=32,
    )


@pytest.fixture
def packages(tmp_path: Path) -> Path:
    folder = tmp_path / "packages"
    folder.mkdir()
    return folder


def _capture(store, source="spool-01"):
    store.capture(source, TEXT, path="notes/notes.md", provider="fixture")
    store.capture(source, BINARY, path="assets/image.bin", provider="fixture")
    return store.head(source)["head"]


def test_complete_package_round_trips_byte_exact(store, packages, tmp_path):
    _capture(store)
    receipt = export_package(store, "spool-01", packages)
    package = Path(receipt["package"])
    assert package.is_dir()
    assert receipt["package_kind"] == "complete"
    assert receipt["byte_accounting"]["object_count"] == 2
    assert receipt["byte_accounting"]["package_bytes"] > 0

    destination = tmp_path / "restored"
    result = restore(package, destination)
    assert (destination / "notes/notes.md").read_bytes() == TEXT
    assert (destination / "assets/image.bin").read_bytes() == BINARY
    assert result["verified_files"] == 2
    assert result["byte_accounting"]["logical_bytes"] == len(TEXT) + len(BINARY)


def test_complete_package_has_no_store_paths(store, packages):
    _capture(store)
    receipt = export_package(store, "spool-01", packages)
    manifest_text = (Path(receipt["package"]) / "manifest.json").read_text(encoding="utf-8")
    assert str(store.root) not in manifest_text
    assert manifest_text.count("notes/notes.md") >= 1


def test_incremental_package_declares_its_base(store, packages):
    first = store.capture("spool-02", b"v1", path="doc.md")
    second = store.capture("spool-02", b"v2", path="doc.md")
    receipt = export_package(
        store, "spool-02", packages, kind="incremental", since_commit=first["commit_id"]
    )
    manifest = load_manifest(receipt["package"])
    assert manifest["requires_bases"][0]["commit_id"] == first["commit_id"]
    assert [entry["commit"]["id"] for entry in manifest["commits"]] == [second["commit_id"]]
    report = verify_package(receipt["package"], store=store)
    assert report["ok"] is True
    assert report["missing_bases"] == []


def test_incremental_package_without_base_is_rejected(store, packages, tmp_path):
    first = store.capture("spool-03", b"v1", path="doc.md")
    store.capture("spool-03", b"v2", path="doc.md")
    receipt = export_package(
        store, "spool-03", packages, kind="incremental", since_commit=first["commit_id"]
    )
    report = verify_package(receipt["package"], store=None)
    assert report["ok"] is False
    assert report["missing_bases"]
    with pytest.raises(MissingBase):
        restore(receipt["package"], tmp_path / "restored-without-base")

    blank = VaultHistoryStore(
        root=tmp_path / "blank-history",
        staging_root=tmp_path / "blank-staging",
        index_path=tmp_path / "blank.sqlite3",
    )
    with pytest.raises(MissingBase):
        import_package(receipt["package"], blank, advance_head=True)


def test_incremental_package_restores_when_the_base_is_present(store, packages, tmp_path):
    first = store.capture("spool-04", b"v1", path="doc.md")
    store.capture("spool-04", b"v2", path="doc.md")
    receipt = export_package(
        store, "spool-04", packages, kind="incremental", since_commit=first["commit_id"]
    )
    destination = tmp_path / "restored"
    restore(receipt["package"], destination, store=store)
    assert (destination / "doc.md").read_bytes() == b"v2"


def test_incremental_package_omits_base_covered_payloads(store, packages, tmp_path):
    first = store.capture("spool-08", b"v1", path="doc.md")
    store.capture("spool-08", b"v2", path="doc.md")
    receipt = export_package(
        store, "spool-08", packages, kind="incremental", since_commit=first["commit_id"]
    )
    manifest = load_manifest(receipt["package"])
    assert manifest["totals"]["object_count"] == 1
    assert [entry["sha256"] for entry in manifest["objects"]] == [
        sha256_bytes(b"v2")
    ]
    with pytest.raises(MissingBase):
        restore(receipt["package"], tmp_path / "without-base")
    restore(receipt["package"], tmp_path / "with-base", store=store)
    assert (tmp_path / "with-base" / "doc.md").read_bytes() == b"v2"


def test_incremental_package_carries_no_payload_when_base_covers_it(
    store, packages, tmp_path
):
    first = store.capture("spool-09", b"v1", path="doc.md")
    store.revert("spool-09", first["commit_id"], reason="same bytes")
    receipt = export_package(
        store,
        "spool-09",
        packages,
        kind="incremental",
        since_commit=first["commit_id"],
    )
    manifest = load_manifest(receipt["package"])
    assert manifest["totals"]["object_count"] == 0
    assert manifest["totals"]["stored_bytes"] == 0
    restore(receipt["package"], tmp_path / "restored", store=store)
    assert (tmp_path / "restored" / "doc.md").read_bytes() == b"v1"


def test_tampered_object_is_refused_before_writing(store, packages, tmp_path):
    _capture(store)
    receipt = export_package(store, "spool-01", packages)
    package = Path(receipt["package"])
    object_path = next((package / "objects").iterdir())
    object_path.write_bytes(object_path.read_bytes() + b"tampered")
    with pytest.raises(CorruptPackage):
        verify_package(package)
    with pytest.raises(CorruptPackage):
        restore(package, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_manifest_digest_mismatch_is_detected(store, packages):
    _capture(store)
    package = Path(export_package(store, "spool-01", packages)["package"])
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    manifest["head"] = "0" * 36
    (package / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CorruptPackage):
        load_manifest(package)


def test_unsafe_manifest_paths_are_refused(store, packages, tmp_path):
    _capture(store)
    package = Path(export_package(store, "spool-01", packages)["package"])
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    tampered = manifest["commits"][0]["commit"]
    tampered["path"] = "../escape.md"
    manifest["commits"][0]["commit_sha256"] = sha256_bytes(canonical_json(tampered))
    manifest["manifest_sha256"] = manifest_digest(manifest)
    (package / "manifest.json").write_bytes(canonical_json(manifest) + b"\n")
    with pytest.raises(UnsafePath):
        verify_package(package)
    with pytest.raises(UnsafePath):
        restore(package, tmp_path / "restored")
def test_restore_from_independent_copy_when_primary_vault_is_gone(
    store, packages, tmp_path
):
    _capture(store)
    receipt = export_package(store, "spool-01", packages)

    # Independent media: a copy outside the Vault and outside the store.
    media = tmp_path / "removable"
    media.mkdir()
    independent = media / "copy.spool"
    import shutil as _shutil

    _shutil.copytree(receipt["package"], independent)

    # The primary history and the original source files are unavailable.
    _shutil.rmtree(store.root)
    assert not store.root.exists()
    assert not (tmp_path / "Vault" / "notes").exists()

    destination = tmp_path / "recovered"
    result = restore(independent, destination)
    assert (destination / "notes/notes.md").read_bytes() == TEXT
    assert (destination / "assets/image.bin").read_bytes() == BINARY
    assert result["verified_files"] == 2


def test_restore_refuses_a_non_empty_destination(store, packages, tmp_path):
    _capture(store)
    package = export_package(store, "spool-01", packages)["package"]
    destination = tmp_path / "occupied"
    destination.mkdir()
    (destination / "keep.md").write_text("keep", encoding="utf-8")
    with pytest.raises(PackageError):
        restore(package, destination)
    assert (destination / "keep.md").read_text(encoding="utf-8") == "keep"


def test_preview_lists_files_and_hashes(store, packages, tmp_path):
    _capture(store)
    package = export_package(store, "spool-01", packages)["package"]
    preview = preview_restore(package, tmp_path / "restored")
    assert preview["ok"] is True
    assert preview["file_count"] == 2
    assert {item["path"] for item in preview["files"]} == {
        "notes/notes.md",
        "assets/image.bin",
    }
    assert preview["logical_bytes"] == len(TEXT) + len(BINARY)


def test_import_advances_a_head_only_on_request(store, packages, tmp_path):
    _capture(store)
    package = export_package(store, "spool-01", packages)["package"]
    blank = VaultHistoryStore(
        root=tmp_path / "blank-history",
        staging_root=tmp_path / "blank-staging",
        index_path=tmp_path / "blank.sqlite3",
    )
    first = import_package(package, blank, advance_head=False)
    assert blank.head("spool-01") is None
    assert first["advanced_head"] is False
    assert first["byte_accounting"]["added_objects"] == 2

    second = import_package(package, blank, advance_head=True)
    assert second["advanced_head"] is True
    assert blank.head("spool-01")["head"] == load_manifest(package)["head"]
    assert second["byte_accounting"]["reused_objects"] == 2
    assert blank.payload_for(load_manifest(package)["head"]) == BINARY

    third = import_package(package, blank, advance_head=True)
    assert third["byte_accounting"]["added_objects"] == 0
    assert blank.verify_store()["status"] == "verified"

