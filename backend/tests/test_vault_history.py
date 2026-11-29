"""Vault history: UUIDv7 commits, dedup, compression and crash recovery."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from app.services.vault_history import (
    HistoryCorrupt,
    HistoryDivergence,
    PreservationRefusal,
    StorageAdmissionBlocked,
    VaultHistoryError,
    VaultHistoryStore,
    canonical_json,
    decode_object,
    encode_object,
    safe_relative_path,
    sha256_bytes,
    uuid7,
    uuid7_millis,
)


@pytest.fixture
def store(tmp_path: Path) -> VaultHistoryStore:
    return VaultHistoryStore(
        root=tmp_path / "History",
        staging_root=tmp_path / "staging",
        index_path=tmp_path / "index.sqlite3",
        min_saving_bytes=32,
    )


def test_uuid7_is_version_7_and_monotonic(monkeypatch):
    from app.services import vault_history

    # The generator's monotonic tail is process-global by design; reset it so
    # this test is deterministic regardless of which suite ran before it.
    monkeypatch.setattr(vault_history, "_UUID_STATE", {"ms": 0, "seq": 0})
    moment = 1_700_000_000_000
    values = [uuid7(moment) for _ in range(200)]
    assert len(set(values)) == len(values)
    assert all(uuid.UUID(value).version == 7 for value in values)
    assert all(uuid.UUID(value).variant == uuid.RFC_4122 for value in values)
    assert values == sorted(values)
    assert uuid7_millis(values[0]) == moment


def test_uuid7_never_regresses_when_the_clock_does(monkeypatch):
    from app.services import vault_history

    monkeypatch.setattr(vault_history, "_UUID_STATE", {"ms": 0, "seq": 0})
    first = uuid7(1_700_000_000_500)
    second = uuid7(1_700_000_000_100)
    # The clamp keeps the later-generated value at the last millisecond.
    assert uuid7_millis(first) == 1_700_000_000_500
    assert uuid7_millis(second) == 1_700_000_000_500
    assert second > first


@pytest.mark.parametrize(
    "value",
    ["", "/etc/passwd", "~/Vault/x", "../x", "a/../../b", "a\\b", "C:/x", "a\x00b"],
)
def test_unsafe_relative_paths_are_rejected(value):
    with pytest.raises(VaultHistoryError):
        safe_relative_path(value)


def test_safe_relative_path_normalises_dots():
    assert safe_relative_path("./a//b/./c.md") == "a/b/c.md"


def test_compression_only_when_it_saves_bytes():
    compressible = b"the same line of text\n" * 400
    packed, codec = encode_object(compressible, min_saving_bytes=32)
    assert codec == "zlib"
    assert len(packed) < len(compressible)
    data, decoded_codec = decode_object(packed)
    assert data == compressible and decoded_codec == "zlib"

    incompressible = bytes(range(256)) * 8
    packed_raw, codec_raw = encode_object(incompressible, min_saving_bytes=1 << 20)
    assert codec_raw == "raw"
    assert len(packed_raw) == len(incompressible) + 13
    assert decode_object(packed_raw)[0] == incompressible


def test_object_envelope_rejects_length_tampering():
    packed, _ = encode_object(b"hello world", min_saving_bytes=1)
    broken = packed[:5] + (999).to_bytes(8, "big") + packed[13:]
    with pytest.raises(HistoryCorrupt):
        decode_object(broken)


def test_capture_writes_commit_object_ref_and_receipt(store: VaultHistoryStore):
    data = b"# Field notes\n\nbyte-exact\n"
    receipt = store.capture("field-01", data, path="notes/field.md", provider="test")
    assert receipt["kind"] == "commit"
    assert receipt["byte_accounting"]["original_bytes"] == len(data)
    assert receipt["byte_accounting"]["added_bytes"] > len(data)
    ref = store.head("field-01")
    assert ref["head"] == receipt["commit_id"]
    assert ref["generation"] == 1
    assert store.payload_for(receipt["commit_id"]) == data
    assert list((store.root / "receipts").glob("*.json"))


@pytest.mark.parametrize(
    "data",
    [b"", b"\x89PNG\r\n\x1a\n\xff\xfe", "héllo — unicode ✅".encode("utf-8")],
)
def test_byte_exact_restore_for_binary_empty_and_unicode(store, data):
    receipt = store.capture("exact-01", data, path="files/item.bin")
    assert store.payload_for(receipt["commit_id"]) == data


def test_duplicate_payload_adds_no_object_bytes(store: VaultHistoryStore):
    data = b"same bytes" * 100
    first = store.capture("dup-01", data, path="a.bin")
    second = store.capture("dup-01", data, path="b.bin")
    assert second["byte_accounting"]["added_bytes"] == 0
    assert second["byte_accounting"]["reused_bytes"] > 0
    assert first["payload_sha256"] == second["payload_sha256"]
    objects = [p for p in (store.root / "objects" / "sha256").rglob("*") if p.is_file()]
    assert len(objects) == 1


def test_changed_revision_records_parent_and_new_bytes(store: VaultHistoryStore):
    first = store.capture("rev-01", b"v1", path="doc.md")
    second = store.capture("rev-01", b"v2", path="doc.md")
    commit = store.read_commit(second["commit_id"])
    assert commit["parents"] == [first["commit_id"]]
    assert second["byte_accounting"]["added_bytes"] > 0
    assert [c["id"] for c in store.commits("rev-01")] == [
        first["commit_id"],
        second["commit_id"],
    ]


def test_revert_reuses_the_earlier_payload(store: VaultHistoryStore):
    first = store.capture("rev-02", b"original", path="doc.md")
    store.capture("rev-02", b"changed", path="doc.md")
    receipt = store.revert("rev-02", first["commit_id"], reason="undo")
    commit = store.read_commit(receipt["commit_id"])
    assert commit["event"] == "revert"
    assert commit["reverted_from"] == first["commit_id"]
    assert commit["payload_sha256"] == first["payload_sha256"]
    assert receipt["byte_accounting"]["added_bytes"] == 0
    assert store.payload_for(receipt["commit_id"]) == b"original"
def test_stale_parent_is_refused_without_moving_the_head(store: VaultHistoryStore):
    first = store.capture("div-01", b"one", path="doc.md")
    with pytest.raises(HistoryDivergence) as caught:
        store.capture("div-01", b"two", path="doc.md", expected_head=None)
    assert caught.value.current == first["commit_id"]
    assert store.head("div-01")["head"] == first["commit_id"]


def test_divergence_resolution_is_explicit(store: VaultHistoryStore):
    first = store.capture("div-02", b"one", path="doc.md")
    store.capture("div-02", b"two", path="doc.md")
    record = store.resolve_divergence("div-02", first["commit_id"], reason="keep one")
    assert store.head("div-02")["head"] == first["commit_id"]
    assert record["previous_head"] != first["commit_id"]
    assert list((store.root / "divergences").glob("*.json"))


def test_crash_before_commit_leaves_no_head_and_retry_succeeds(store, monkeypatch):
    original = store._write_commit

    def boom(_commit):
        raise OSError("simulated crash while writing the commit")

    monkeypatch.setattr(store, "_write_commit", boom)
    with pytest.raises(OSError):
        store.capture("crash-01", b"payload", path="doc.md")
    assert store.head("crash-01") is None
    assert list((store.root / "commits").glob("*.json")) == []
    assert list((store.root / "objects" / "sha256").rglob("*"))

    monkeypatch.setattr(store, "_write_commit", original)
    receipt = store.capture("crash-01", b"payload", path="doc.md")
    assert store.head("crash-01")["head"] == receipt["commit_id"]
    assert store.verify_store()["status"] == "verified"


def test_crash_between_commit_and_ref_is_repaired_by_retry(store, monkeypatch):
    original = store._advance_ref

    def boom(*_args, **_kwargs):
        raise OSError("simulated crash before the ref advanced")

    monkeypatch.setattr(store, "_advance_ref", boom)
    with pytest.raises(OSError):
        store.capture("crash-02", b"payload", path="doc.md")
    assert store.head("crash-02") is None
    commits = list((store.root / "commits").glob("*.json"))
    assert len(commits) == 1

    monkeypatch.setattr(store, "_advance_ref", original)
    replay = store.capture("crash-02", b"payload", path="doc.md")
    assert replay["kind"] == "commit_replay"
    assert replay["byte_accounting"]["added_bytes"] == 0
    assert store.head("crash-02")["head"] == replay["commit_id"]
    assert len(list((store.root / "commits").glob("*.json"))) == 1


def test_tampered_object_is_detected_and_fixity_degrades(store: VaultHistoryStore):
    receipt = store.capture("tamper-01", b"trusted bytes", path="doc.bin")
    object_path = store._object_path(receipt["payload_sha256"])
    object_path.write_bytes(encode_object(b"other bytes", min_saving_bytes=1)[0])
    with pytest.raises(HistoryCorrupt):
        store.payload_for(receipt["commit_id"])
    report = store.verify_store()
    assert report["status"] == "degraded"
    assert report["errors"]

def test_index_is_rebuildable_from_commits(store: VaultHistoryStore):
    store.capture("idx-01", b"one", path="a.md")
    store.capture("idx-01", b"two", path="b.md")
    first = store.rebuild_index()
    assert first["rows"] == 2
    store.index_path.unlink()
    second = store.rebuild_index()
    assert second["rows"] == 2
    import sqlite3

    connection = sqlite3.connect(store.index_path)
    try:
        rows = connection.execute("SELECT path FROM commits ORDER BY path").fetchall()
    finally:
        connection.close()
    assert [row[0] for row in rows] == ["a.md", "b.md"]


def test_prune_refuses_pinned_history(store: VaultHistoryStore):
    first = store.capture("prune-01", b"one", path="doc.md")
    store.capture("prune-01", b"two", path="doc.md")
    with pytest.raises(PreservationRefusal):
        store.prune([first["commit_id"]])
    assert store.head("prune-01")
    assert store._commit_path(first["commit_id"]).is_file()


def _orphan_commit(store: VaultHistoryStore, data: bytes) -> dict:
    blob, codec = encode_object(data, min_saving_bytes=1)
    sha = sha256_bytes(data)
    store._object_path(sha).parent.mkdir(parents=True, exist_ok=True)
    store._object_path(sha).write_bytes(blob)
    commit = {
        "schema": "ucore.vault.commit/1",
        "id": uuid7(),
        "created_at": "2026-11-29T20:00:00+00:00",
        "source_id": "orphan-01",
        "parents": [],
        "payload_sha256": sha,
        "original_bytes": len(data),
        "stored_bytes": len(blob),
        "codec": codec,
        "path": "orphan.txt",
        "provider": "",
        "event": "capture",
        "reverted_from": None,
        "note": "",
    }
    store._write_commit(commit)
    return commit


def test_prune_allows_verified_orphans(store: VaultHistoryStore):
    orphan = _orphan_commit(store, b"orphan bytes")
    result = store.prune([orphan["id"]])
    assert result["deleted_commits"] == [orphan["id"]]
    assert result["reclaimed_bytes"] > 0
    assert not store._commit_path(orphan["id"]).exists()


def test_prune_refuses_a_required_recovery_copy(store: VaultHistoryStore):
    orphan = _orphan_commit(store, b"recovery bytes")
    store._write_receipt(
        {
            "schema": "ucore.preservation.receipt/1",
            "kind": "preservation.verified",
            "receipt_id": uuid7(),
            "commit_ids": [orphan["id"]],
            "covers": [],
        }
    )
    with pytest.raises(PreservationRefusal):
        store.prune([orphan["id"]])


def test_capture_is_blocked_by_storage_admission(monkeypatch, tmp_path, store):
    from app.core.settings import settings
    from app.services.storage_admission import StorageAdmission

    monkeypatch.setattr(settings, "storage_reserve_bytes", 100 * 1024 * 1024)
    admission = StorageAdmission(
        probe=lambda _path: (200 * 1024 * 1024, 50 * 1024 * 1024),
        reservations_path=tmp_path / "runtime" / "reservations.json",
    )
    store.admission = admission
    with pytest.raises(StorageAdmissionBlocked) as caught:
        store.capture("blocked-01", b"x" * 1000, path="doc.bin")
    assert caught.value.decision.allowed is False
    assert store.head("blocked-01") is None
    assert list((store.root / "commits").glob("*.json")) == []


def test_usage_reports_objects_commits_and_receipts(store: VaultHistoryStore):
    store.capture("usage-01", b"one", path="a.md")
    store.capture("usage-01", b"two", path="b.md")
    usage = store.usage()
    assert usage["object_count"] == 2
    assert usage["object_bytes"] > 0
    assert usage["commit_bytes"] > 0
    assert usage["total_bytes"] >= usage["object_bytes"]


def test_canonical_json_is_stable_for_commit_digests():
    value = {"b": 2, "a": [1, {"y": "z", "x": None}]}
    assert canonical_json(value) == canonical_json(dict(reversed(list(value.items()))))
    assert json.loads(canonical_json(value)) == value
