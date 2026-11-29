"""Preservation gate: removal only with exact bytes and a verified restore."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.services.preservation_gate import (
    GateResult,
    PreservationDenied,
    authorize_removal,
    inventory,
    preserve_and_authorize,
    remove_verified,
    stable_source_id,
)
from app.services.vault_history import VaultHistoryStore, sha256_bytes


@pytest.fixture
def store(tmp_path: Path) -> VaultHistoryStore:
    return VaultHistoryStore(
        root=tmp_path / "History",
        staging_root=tmp_path / "staging",
        index_path=tmp_path / "index.sqlite3",
    )


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def test_verified_file_removal_after_byte_exact_preservation(store, workspace):
    source = workspace / "draft.md"
    source.write_bytes(b"exact bytes \x00\xff")
    result = preserve_and_authorize(source, store=store)
    assert result.allowed is True
    assert result.reason == "authorized"
    receipt = result.receipt
    assert receipt["kind"] == "preservation.verified"
    assert receipt["covers"] == [
        {"path": "draft.md", "sha256": sha256_bytes(source.read_bytes()), "size": 14, "kind": "file"}
    ]
    restored = Path(receipt["verified_restore"]["destination"]) / "draft.md"
    assert restored.read_bytes() == b"exact bytes \x00\xff"
    assert source.exists()

    removal = remove_verified(source, result, store=store)
    assert removal["removed_files"] == 1
    assert removal["reclaimed_bytes"] == 14
    assert not source.exists()


def test_directory_preservation_covers_every_file(store, workspace):
    (workspace / "nested").mkdir()
    (workspace / "nested" / "a.txt").write_bytes(b"alpha")
    (workspace / "b.bin").write_bytes(bytes(range(32)))
    result = preserve_and_authorize(workspace, store=store)
    assert result.allowed is True
    paths = sorted(item["path"] for item in result.receipt["covers"])
    assert paths == ["b.bin", "nested/a.txt"]
    removal = remove_verified(workspace, result, store=store)
    assert removal["removed_files"] == 2
    assert not workspace.exists()


def test_missing_receipt_is_refused(store, workspace):
    source = workspace / "draft.md"
    source.write_bytes(b"x")
    items = inventory(source)
    allowed, reason, _ = authorize_removal(items, None, store=store)
    assert allowed is False
    assert reason == "missing_preservation_receipt"


def test_feed_activity_receipt_never_authorizes_removal(store, workspace):
    source = workspace / "draft.md"
    source.write_bytes(b"x")
    items = inventory(source)
    receipt = {
        "schema": "ucore.preservation.receipt/1",
        "kind": "feed.activity",
        "store_root": str(store.root),
        "covers": [item.to_dict() for item in items],
    }
    allowed, reason, detail = authorize_removal(items, receipt, store=store)
    assert allowed is False
    assert reason == "receipt_kind_cannot_authorize_removal"
    assert detail["kind"] == "feed.activity"


def test_partial_coverage_is_refused(store, workspace):
    (workspace / "a.txt").write_bytes(b"a")
    (workspace / "b.txt").write_bytes(b"b")
    result = preserve_and_authorize(workspace, store=store)
    receipt = dict(result.receipt)
    receipt["covers"] = receipt["covers"][:1]
    allowed, reason, detail = authorize_removal(
        inventory(workspace), receipt, store=store, source_root=workspace
    )
    assert allowed is False
    assert reason == "receipt_coverage_mismatch"
    assert detail["missing"]


def test_contacts_are_never_deleted(store, workspace):
    folder = workspace / "contacts"
    folder.mkdir()
    (folder / "person.vcf").write_text("BEGIN:VCARD\nEND:VCARD\n", encoding="utf-8")
    result = preserve_and_authorize(folder, store=store, source_kind="contacts")
    assert result.allowed is False
    assert result.reason == "protected_source_class"
    assert not store.root.exists()
    assert (folder / "person.vcf").exists()


def test_symlinked_sources_are_refused(store, workspace, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = workspace / "link.txt"
    link.symlink_to(outside)
    result = preserve_and_authorize(link, store=store)
    assert result.allowed is False
    assert result.reason == "source_is_symlink"
    assert outside.exists()


def test_recovery_destination_inside_the_source_is_refused(store, workspace):
    source = workspace / "tree"
    source.mkdir()
    (source / "draft.md").write_bytes(b"x")
    result = preserve_and_authorize(source, store=store)
    receipt = dict(result.receipt)
    receipt["verified_restore"] = dict(receipt["verified_restore"])
    receipt["verified_restore"]["destination"] = str(source / "restore")
    allowed, reason, _ = authorize_removal(
        inventory(source), receipt, store=store, source_root=source
    )
    assert allowed is False
    assert reason == "recovery_inside_source"


def test_stale_recovery_evidence_is_refused(store, workspace):
    source = workspace / "draft.md"
    source.write_bytes(b"x")
    result = preserve_and_authorize(source, store=store, now=1000.0)
    allowed, reason, detail = authorize_removal(
        inventory(source),
        result.receipt,
        store=store,
        source_root=source,
        now=1000.0 + 24 * 60 * 60 + 1,
    )
    assert allowed is False
    assert reason == "recovery_evidence_stale"
    assert detail["max_age_seconds"] == 24 * 60 * 60

def test_tampered_payload_revokes_authorization(store, workspace):
    source = workspace / "draft.md"
    source.write_bytes(b"trusted")
    result = preserve_and_authorize(source, store=store)
    assert result.allowed is True
    commit_id = result.receipt["commit_ids"][0]
    commit = store.read_commit(commit_id)
    store._object_path(commit["payload_sha256"]).write_bytes(b"tampered")
    allowed, reason, _ = authorize_removal(
        inventory(source), result.receipt, store=store, source_root=source
    )
    assert allowed is False
    assert reason == "preserved_payload_unavailable"
    assert source.read_bytes() == b"trusted"


def test_source_changed_after_verification_blocks_removal(store, workspace):
    source = workspace / "draft.md"
    source.write_bytes(b"original")
    result = preserve_and_authorize(source, store=store)
    source.write_bytes(b"changed after verification")
    with pytest.raises(PreservationDenied) as caught:
        remove_verified(source, result, store=store)
    assert caught.value.reason == "source_changed_since_verification"
    assert source.read_bytes() == b"changed after verification"


def test_receipt_from_another_store_is_refused(store, workspace, tmp_path):
    source = workspace / "draft.md"
    source.write_bytes(b"x")
    result = preserve_and_authorize(source, store=store)
    other = VaultHistoryStore(
        root=tmp_path / "OtherHistory", staging_root=tmp_path / "other-staging"
    )
    allowed, reason, _ = authorize_removal(
        inventory(source), result.receipt, store=other, source_root=source
    )
    assert allowed is False
    assert reason == "receipt_from_another_store"


def test_source_ids_are_stable_and_path_scoped(tmp_path):
    first = tmp_path / "one" / "draft.md"
    first.parent.mkdir()
    first.write_bytes(b"x")
    second = tmp_path / "two" / "draft.md"
    second.parent.mkdir()
    second.write_bytes(b"x")
    assert stable_source_id(first) == stable_source_id(first)
    assert stable_source_id(first) != stable_source_id(second)
    assert stable_source_id(first, boundary="shared") != stable_source_id(first)
