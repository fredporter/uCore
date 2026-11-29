"""Reference pins: exact revisions, stable digests and fail-closed resolution."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.services.reference_pins import (
    PIN_SCHEMA,
    STATE_PINNED,
    STATE_REVISED,
    STATE_UNAVAILABLE,
    PinError,
    PinUnavailable,
    binder_source_reference,
    capture_pin,
    edition_reference,
    make_pin,
    nugget_reference,
    pin_digest,
    pins_complete,
    pins_verified,
    project_pin,
    publication_reference,
    require_pinned,
    resolve_pin,
    resolve_pins,
    sha256_file,
    source_id_for,
    summarize_pins,
)
from app.services.vault_history import (
    VaultHistoryStore,
    encode_object,
    sha256_bytes,
)

SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


@pytest.fixture
def store(tmp_path: Path) -> VaultHistoryStore:
    return VaultHistoryStore(
        root=tmp_path / "History",
        staging_root=tmp_path / "staging",
        index_path=tmp_path / "index.sqlite3",
        min_saving_bytes=32,
    )


@pytest.fixture
def source_file(tmp_path: Path) -> Path:
    path = tmp_path / "working" / "baby shark tickets.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"ticket_id,spend_cents\nT-1,1200\n")
    return path


def _pin_bytes(store: VaultHistoryStore, data: bytes, *, reference_id: str = "ref-1", path="sources/a.md"):
    return capture_pin(
        store,
        data,
        kind="binder_source",
        reference_id=reference_id,
        source_id="binder-source-a",
        path=path,
        provider="converter.test/1",
    )


def test_sha256_file_matches_the_file_bytes(tmp_path):
    payload = (b"baby shark " * 5000) + bytes(range(256))
    path = tmp_path / "fixture.bin"
    path.write_bytes(payload)
    assert sha256_file(path) == sha256_bytes(payload)


def test_reference_identifiers_are_typed_and_validated(source_file):
    assert binder_source_reference("proj-alpha", "src_1") == "binder_source:proj-alpha:src_1"
    assert edition_reference("proj-alpha", 2) == "edition_output:proj-alpha:2"
    assert nugget_reference("ticket-count", "1.0.0") == "nugget:ticket-count:1.0.0"
    assert publication_reference("proj-alpha", 2, "r-1") == "publication:proj-alpha:2:r-1"
    with pytest.raises(PinError):
        edition_reference("proj-alpha", 0)
    with pytest.raises(PinError):
        edition_reference("proj-alpha", True)
    with pytest.raises(PinError):
        binder_source_reference("", "src_1")
    with pytest.raises(PinError):
        nugget_reference("ticket-count", "1.0.0\ninjected")


def test_source_id_is_path_stable_and_valid(source_file):
    first = source_id_for(source_file, boundary="binder-source")
    second = source_id_for(source_file, boundary="binder-source")
    other_boundary = source_id_for(source_file, boundary="binder-edition")
    assert first == second
    assert first != other_boundary
    assert SOURCE_ID_RE.match(first)
    assert first.startswith("baby-shark-tickets")


def test_capture_pin_commits_and_resolves_pinned(store):
    pin = _pin_bytes(store, b"# Baby Shark\n\nTickets: 42\n")
    assert pin["schema"] == PIN_SCHEMA
    assert pin["reused_revision"] is False
    assert pin["size"] == 26
    assert len(store.commits("binder-source-a")) == 1
    resolved = resolve_pin(pin, store)
    assert resolved["state"] == STATE_PINNED
    assert resolved["verified"] is True
    assert resolved["revision"] == pin["revision"]
    assert resolved["head"] == pin["revision"]


def test_capture_pin_reuses_the_head_for_identical_bytes(store):
    first = _pin_bytes(store, b"same bytes\n")
    second = _pin_bytes(store, b"same bytes\n", reference_id="ref-2")
    assert first["revision"] == second["revision"]
    assert second["reused_revision"] is True
    assert len(store.commits("binder-source-a")) == 1


def test_revision_keeps_the_older_pin_on_its_own_bytes(store):
    first = _pin_bytes(store, b"spend=1000\n")
    second = _pin_bytes(store, b"spend=1250\n", reference_id="ref-2")
    assert first["revision"] != second["revision"]
    assert len(store.commits("binder-source-a")) == 2

    old = resolve_pin(first, store)
    assert old["state"] == STATE_REVISED
    assert old["verified"] is True
    assert store.payload_for(old["revision"]) == b"spend=1000\n"
    assert resolve_pin(second, store)["state"] == STATE_PINNED


def test_pin_digest_is_order_independent(store):
    a = _pin_bytes(store, b"alpha\n")
    b = capture_pin(
        store,
        b"beta\n",
        kind="edition_output",
        reference_id="edition_output:proj:1",
        source_id="binder-edition-proj",
        path="proj/editions/edition_1.md",
    )
    assert pin_digest([a, b]) == pin_digest([b, a])
    assert pins_verified([b, a], pin_digest([a, b])) is True


def test_pin_digest_changes_when_a_pin_changes(store):
    pin = _pin_bytes(store, b"one\n")
    digest = pin_digest([pin])
    changed = dict(pin, output_sha256=sha256_bytes(b"different output"))
    assert pin_digest([changed]) != digest
    assert pins_verified([changed], digest) is False
    assert pins_verified([pin], None) is False
    assert pins_verified([pin], "") is False


def test_summarize_pins_counts_kinds_and_completeness(store):
    source = _pin_bytes(store, b"source\n")
    output = capture_pin(
        store,
        b"edition\n",
        kind="edition_output",
        reference_id="edition_output:proj:1",
        source_id="binder-edition-proj",
        path="proj/editions/edition_1.md",
    )
    summary = summarize_pins([source, output])
    assert summary["count"] == 2
    assert summary["kinds"] == {"binder_source": 1, "edition_output": 1}
    assert summary["complete"] is True
    assert summary["digest"] == pin_digest([source, output])
    assert summarize_pins([])["digest"] == ""
    assert pins_complete([]) is True


def test_project_pin_drops_unknown_fields_and_rejects_bad_shapes(store):
    pin = _pin_bytes(store, b"payload\n")
    projected = project_pin(dict(pin, unexpected="ignored", size="12"))
    assert "unexpected" not in projected
    assert projected["size"] == 12
    with pytest.raises(PinError):
        project_pin(dict(pin, kind="not-a-kind"))
    with pytest.raises(PinError):
        project_pin(dict(pin, revision=""))
    with pytest.raises(PinError):
        make_pin(kind="binder_source", reference_id="r", source_id="s", commit={})


def test_resolve_pin_refuses_a_missing_commit(store):
    pin = _pin_bytes(store, b"payload\n")
    missing = dict(pin, revision="not-a-commit")
    resolved = resolve_pin(missing, store)
    assert resolved["state"] == STATE_UNAVAILABLE
    assert resolved["verified"] is False
    assert resolved["reason"].startswith("commit_unavailable")


def test_resolve_pin_refuses_a_tampered_object(store):
    pin = _pin_bytes(store, b"original bytes\n")
    object_path = (
        store.root / "objects" / "sha256" / pin["payload_sha256"][:2] / pin["payload_sha256"]
    )
    blob, _codec = encode_object(b"replaced bytes\n", min_saving_bytes=0)
    object_path.write_bytes(blob)
    resolved = resolve_pin(pin, store)
    assert resolved["state"] == STATE_UNAVAILABLE
    assert resolved["reason"].startswith("payload_unavailable")


def test_resolve_pin_refuses_a_source_mismatch(store):
    pin = _pin_bytes(store, b"payload\n")
    resolved = resolve_pin(dict(pin, source_id="someone-else"), store)
    assert resolved["state"] == STATE_UNAVAILABLE
    assert resolved["reason"] == "source_mismatch"


def test_resolve_pin_refuses_a_payload_digest_mismatch(store):
    pin = _pin_bytes(store, b"payload\n")
    resolved = resolve_pin(dict(pin, payload_sha256=sha256_bytes(b"other")), store)
    assert resolved["state"] == STATE_UNAVAILABLE
    assert resolved["reason"] == "payload_digest_mismatch"


def test_resolve_pins_reports_the_worst_state(store):
    good = _pin_bytes(store, b"good\n")
    unavailable = dict(good, revision="missing-commit")
    resolved = resolve_pins([good, unavailable], store)
    assert resolved["state"] == STATE_UNAVAILABLE
    assert resolved["count"] == 2
    assert resolve_pins([good], store)["state"] == STATE_PINNED
    assert resolve_pins([], store)["state"] == STATE_UNAVAILABLE


def test_require_pinned_refuses_unavailable_pins(store):
    pin = _pin_bytes(store, b"payload\n")
    assert require_pinned(pin, store)["state"] == STATE_PINNED
    with pytest.raises(PinUnavailable):
        require_pinned(dict(pin, revision="missing-commit"), store)
