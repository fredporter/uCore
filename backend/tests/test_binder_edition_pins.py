"""Binder editions pin their sources and output; older editions keep their own bytes."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.flow import binder_engine
from app.services import intake_service, reference_pins
from app.services.vault_history import VaultHistoryStore


@pytest.fixture
def env(tmp_path: Path, monkeypatch):
    vault = tmp_path / "Vault"
    vault.mkdir(parents=True)
    history = VaultHistoryStore(
        root=vault / "Memory" / "Archive" / "History",
        staging_root=tmp_path / "staging",
        index_path=tmp_path / "history.sqlite3",
        min_saving_bytes=32,
    )
    monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
    monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")
    monkeypatch.setattr(binder_engine, "HISTORY_STORE_FACTORY", lambda: history)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(intake_service, "VAULT_ROOT", vault)
    monkeypatch.setattr(intake_service, "ORIGINALS_ROOT", vault / "Originals")
    monkeypatch.setattr(intake_service, "DOCUMENTS_ROOT", vault / "Documents")
    return {"vault": vault, "history": history, "tmp": tmp_path}


def _binder(env, binder_id: str = "baby-shark") -> Path:
    binder_engine.create_binder(
        binder_id=binder_id,
        title="Baby Shark",
        outcome="Reproduce the archived counts and spend windows",
    )
    return env["vault"] / binder_id


def _attach(bdir: Path, binder_id: str, doc_id: str, name: str, payload: bytes) -> dict:
    meta = intake_service.intake_binder_source(
        binder_dir=bdir,
        file_name=name,
        content_bytes=payload,
        doc_id=doc_id,
    )
    return binder_engine.attach_source_to_binder(
        binder_id=binder_id,
        doc_id=meta["doc_id"],
        file_name=meta["file_name"],
        source_sha256=meta["source_sha256"],
        markdown_path=meta["markdown_path"],
        original_path=meta["original_path"],
    )


def _set_draft(binder_id: str, text: str) -> None:
    bdata = binder_engine.get_binder(binder_id)
    binder_engine.update_draft(binder_id, text, expected_base_hash=bdata["draft_sha256"])


def _write_sources(bdir: Path, mutate) -> None:
    path = bdir / "sources.json"
    sources = json.loads(path.read_text(encoding="utf-8"))
    mutate(sources)
    path.write_text(json.dumps(sources, indent=2), encoding="utf-8")


def _accept(binder_id: str, notes: str = "") -> dict:
    return binder_engine.accept_edition(binder_id, reviewer_notes=notes)


def test_accept_pins_sources_and_output(env):
    bdir = _binder(env, "pin-basic")
    _attach(bdir, "pin-basic", "src_tickets", "tickets.csv", b"ticket,spend\nT-1,1200\n")
    _set_draft("pin-basic", "# Baby Shark\n\nTickets: 1\nSpend: 1200 cents\n")

    manifest = _accept("pin-basic", "Approved for review")

    assert manifest["schema"] == binder_engine.EDITION_MANIFEST_SCHEMA
    assert manifest["schema_version"] == 2
    assert manifest["edition"] == 1
    assert manifest["pins_complete"] is True
    assert manifest["pin_digest"] == reference_pins.pin_digest(
        [*manifest["source_pins"], *manifest["output_pins"]]
    )
    assert reference_pins.pins_verified(
        [*manifest["source_pins"], *manifest["output_pins"]], manifest["pin_digest"]
    )
    kinds = sorted(pin["kind"] for pin in [*manifest["source_pins"], *manifest["output_pins"]])
    assert kinds == ["binder_source", "binder_source", "edition_output"]
    references = {pin["reference_id"] for pin in manifest["source_pins"]}
    assert references == {
        "binder_source:pin-basic:src_tickets",
        "binder_source:pin-basic:src_tickets:normalized",
    }

    resolved = reference_pins.resolve_pins(
        [*manifest["source_pins"], *manifest["output_pins"]], env["history"]
    )
    assert resolved["state"] == reference_pins.STATE_PINNED
    assert all(item["verified"] for item in resolved["pins"])


def test_manifest_keeps_the_legacy_fields(env):
    bdir = _binder(env, "pin-legacy")
    _attach(bdir, "pin-legacy", "src_one", "one.md", b"alpha\n")
    _set_draft("pin-legacy", "# Edition one\n")

    manifest = _accept("pin-legacy")

    for field in (
        "edition",
        "binder_id",
        "created_at",
        "sha256",
        "file_name",
        "reviewer_notes",
        "sources_count",
        "requirements_verified",
    ):
        assert field in manifest
    assert manifest["file_name"] == "edition_1.md"
    assert manifest["sources_count"] == 1
    assert manifest["reused"] is False


def test_edition_numbers_use_the_highest_existing(env):
    bdir = _binder(env, "pin-numbering")
    _set_draft("pin-numbering", "# First\n")
    assert _accept("pin-numbering")["edition"] == 1
    _set_draft("pin-numbering", "# Second\n")
    assert _accept("pin-numbering")["edition"] == 2
    (bdir / "editions" / "edition_1.md").unlink()
    (bdir / "editions" / "edition_1.manifest.json").unlink()
    _set_draft("pin-numbering", "# Third\n")
    assert _accept("pin-numbering")["edition"] == 3


def test_duplicate_accept_reuses_the_edition(env):
    bdir = _binder(env, "pin-repeat")
    _attach(bdir, "pin-repeat", "src_one", "one.md", b"alpha\n")
    _set_draft("pin-repeat", "# Stable edition\n")

    first = _accept("pin-repeat")
    second = _accept("pin-repeat")

    assert first["edition"] == second["edition"] == 1
    assert second["reused"] is True
    assert first["pin_digest"] == second["pin_digest"]
    assert len(list((bdir / "editions").glob("edition_*.manifest.json"))) == 1
    original_pin = next(
        pin for pin in first["source_pins"] if pin["reference_id"].endswith(":src_one")
    )
    assert len(env["history"].commits(original_pin["source_id"])) == 1


def test_accept_refuses_a_missing_source(env):
    bdir = _binder(env, "pin-missing")
    _attach(bdir, "pin-missing", "src_one", "one.md", b"alpha\n")
    _set_draft("pin-missing", "# Edition\n")
    for candidate in (bdir / "sources" / "src_one").iterdir():
        candidate.unlink()

    with pytest.raises(ValueError, match="missing from the Binder"):
        _accept("pin-missing")
    assert not (bdir / "editions" / "edition_1.manifest.json").exists()


def test_accept_refuses_a_source_changed_after_intake(env):
    bdir = _binder(env, "pin-changed")
    _attach(bdir, "pin-changed", "src_one", "one.md", b"alpha\n")
    _set_draft("pin-changed", "# Edition\n")
    original = bdir / "sources" / "src_one" / "one.md"
    original.write_bytes(b"rewritten without intake\n")

    with pytest.raises(ValueError, match="changed after intake"):
        _accept("pin-changed")
    assert not (bdir / "editions" / "edition_1.manifest.json").exists()


def test_revision_keeps_the_older_edition_and_its_bytes(env):
    bdir = _binder(env, "pin-revision")
    _attach(bdir, "pin-revision", "src_spend", "spend.csv", b"window,spend\nw1,1000\n")
    _set_draft("pin-revision", "# Baby Shark v1\n\nSpend: 1000\n")
    first = _accept("pin-revision", "First approval")
    first_manifest_bytes = (bdir / "editions" / "edition_1.manifest.json").read_bytes()
    first_edition_bytes = (bdir / "editions" / "edition_1.md").read_bytes()

    revised = intake_service.intake_binder_source(
        binder_dir=bdir,
        file_name="spend.csv",
        content_bytes=b"window,spend\nw1,1250\n",
        doc_id="src_spend",
    )
    _write_sources(
        bdir,
        lambda sources: sources[0].update(
            {
                "source_sha256": revised["source_sha256"],
                "markdown_path": revised["markdown_path"],
                "original_path": revised["original_path"],
                "file_name": revised["file_name"],
            }
        ),
    )
    _set_draft("pin-revision", "# Baby Shark v2\n\nSpend: 1250\n")
    second = _accept("pin-revision", "Second approval")

    assert second["edition"] == 2
    assert second["source_pins"][0]["revision"] != first["source_pins"][0]["revision"]
    assert (bdir / "editions" / "edition_1.manifest.json").read_bytes() == first_manifest_bytes
    assert (bdir / "editions" / "edition_1.md").read_bytes() == first_edition_bytes

    old = reference_pins.resolve_pin(first["source_pins"][0], env["history"])
    assert old["state"] == reference_pins.STATE_REVISED
    assert old["verified"] is True
    assert env["history"].payload_for(old["revision"]) == b"window,spend\nw1,1000\n"
    new = reference_pins.resolve_pin(second["source_pins"][0], env["history"])
    assert env["history"].payload_for(new["revision"]) == b"window,spend\nw1,1250\n"

    old_output = reference_pins.resolve_pin(first["output_pins"][0], env["history"])
    new_output = reference_pins.resolve_pin(second["output_pins"][0], env["history"])
    assert old_output["source_id"] == new_output["source_id"]
    assert old_output["revision"] != new_output["revision"]
    assert env["history"].payload_for(old_output["revision"]) == first_edition_bytes


def test_binder_metadata_records_the_accepted_pin_digest(env):
    bdir = _binder(env, "pin-meta")
    _attach(bdir, "pin-meta", "src_one", "one.md", b"alpha\n")
    _set_draft("pin-meta", "# Edition\n")
    manifest = _accept("pin-meta")

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    assert meta["state"] == "accepted"
    assert meta["latest_edition"] == 1
    assert meta["latest_edition_pin_digest"] == manifest["pin_digest"]
    assert hashlib.sha256((bdir / "editions" / "edition_1.md").read_bytes()).hexdigest() == (
        manifest["sha256"]
    )
