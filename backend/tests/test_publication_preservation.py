"""Publication preserves each approved edition and records what it distributed."""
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
    public = tmp_path / "Public"
    vault.mkdir(parents=True)
    public.mkdir(parents=True)
    history = VaultHistoryStore(
        root=vault / "Memory" / "Archive" / "History",
        staging_root=tmp_path / "staging",
        index_path=tmp_path / "history.sqlite3",
        min_saving_bytes=32,
    )
    monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
    monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")
    monkeypatch.setattr(binder_engine, "HISTORY_STORE_FACTORY", lambda: history)
    monkeypatch.setattr(binder_engine, "PUBLIC_ROOT", public)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(intake_service, "VAULT_ROOT", vault)
    monkeypatch.setattr(intake_service, "ORIGINALS_ROOT", vault / "Originals")
    monkeypatch.setattr(intake_service, "DOCUMENTS_ROOT", vault / "Documents")
    return {"vault": vault, "public": public, "history": history, "tmp": tmp_path}


def _binder(binder_id: str = "baby-shark") -> Path:
    binder_engine.create_binder(
        binder_id=binder_id,
        title="Baby Shark",
        outcome="Publish approved editions only",
    )
    return binder_engine._existing_binder_dir(binder_id)


def _attach(bdir: Path, binder_id: str, doc_id: str, payload: bytes) -> None:
    meta = intake_service.intake_binder_source(
        binder_dir=bdir, file_name=f"{doc_id}.md", content_bytes=payload, doc_id=doc_id
    )
    binder_engine.attach_source_to_binder(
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


def _accept_and_publish(binder_id: str, text: str) -> dict:
    _set_draft(binder_id, text)
    binder_engine.accept_edition(binder_id)
    return binder_engine.publish_edition(binder_id)


def test_publish_writes_a_pinned_edition_and_a_pointer(env):
    bdir = _binder("pub-basic")
    _attach(bdir, "pub-basic", "src_one", b"tickets: 12\n")
    receipt = _accept_and_publish("pub-basic", "# Baby Shark\n\nTickets: 12\n")

    edition_dir = env["public"] / "editions" / "pub-basic" / "edition-1"
    assert Path(receipt["output_path"]) == edition_dir / "index.html"
    assert Path(receipt["output_path"]).is_file()
    assert Path(receipt["markdown_export"]).is_file()
    assert (edition_dir / "receipt.json").is_file()
    assert receipt["output_sha256"] == hashlib.sha256(
        Path(receipt["output_path"]).read_bytes()
    ).hexdigest()
    assert receipt["markdown_sha256"] == hashlib.sha256(
        Path(receipt["markdown_export"]).read_bytes()
    ).hexdigest()
    assert receipt["edition_pin"]
    assert receipt["edition_pin_digest"]
    assert receipt["source_pins_digest"]
    assert receipt["pin_state"] == reference_pins.STATE_PINNED
    assert len(receipt["source_pin_revisions"]) == 2

    pointer = (env["public"] / "editions" / "pub-basic" / "index.html").read_text(encoding="utf-8")
    assert "edition-1/index.html" in pointer
    pointer_receipt = json.loads(
        (env["public"] / "editions" / "pub-basic" / "receipt.json").read_text(encoding="utf-8")
    )
    assert pointer_receipt["receipt_id"] == receipt["receipt_id"]

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    assert meta["state"] == "published"
    assert meta["latest_published_edition"] == 1
    assert meta["latest_receipt_id"] == receipt["receipt_id"]


def test_publishing_a_later_edition_keeps_the_earlier_one(env):
    bdir = _binder("pub-two")
    _attach(bdir, "pub-two", "src_one", b"tickets: 12\n")
    first = _accept_and_publish("pub-two", "# Baby Shark\n\nTickets: 12\n")
    first_files = {
        path.name: path.read_bytes()
        for path in (env["public"] / "editions" / "pub-two" / "edition-1").iterdir()
    }

    second = _accept_and_publish("pub-two", "# Baby Shark\n\nTickets: 15\n")

    assert second["edition"] == 2
    assert second["output_path"] != first["output_path"]
    assert second["previous_receipt_id"] == first["receipt_id"]
    assert second["previous_edition"] == 1
    assert {
        path.name: path.read_bytes()
        for path in (env["public"] / "editions" / "pub-two" / "edition-1").iterdir()
    } == first_files
    pointer = (env["public"] / "editions" / "pub-two" / "index.html").read_text(encoding="utf-8")
    assert "edition-2/index.html" in pointer
    assert "edition-1/index.html" not in pointer


def test_publish_refuses_a_draft_without_an_accepted_manifest(env):
    bdir = _binder("pub-draft")
    _set_draft("pub-draft", "# Unaccepted draft\n")
    (bdir / "editions" / "edition_1.md").write_text("# Unaccepted draft\n", encoding="utf-8")

    with pytest.raises(ValueError, match="was not accepted"):
        binder_engine.publish_edition("pub-draft", edition_num=1)
    assert not (env["public"] / "editions" / "pub-draft").exists()


def test_publish_refuses_a_tampered_edition_file(env):
    bdir = _binder("pub-tamper")
    _attach(bdir, "pub-tamper", "src_one", b"tickets: 12\n")
    _set_draft("pub-tamper", "# Baby Shark\n\nTickets: 12\n")
    binder_engine.accept_edition("pub-tamper")
    (bdir / "editions" / "edition_1.md").write_text("# Rewritten after acceptance\n", encoding="utf-8")

    with pytest.raises(ValueError, match="no longer matches its accepted manifest"):
        binder_engine.publish_edition("pub-tamper", edition_num=1)


def test_publish_refuses_an_edited_pin_set(env):
    bdir = _binder("pub-pins")
    _attach(bdir, "pub-pins", "src_one", b"tickets: 12\n")
    _set_draft("pub-pins", "# Baby Shark\n\nTickets: 12\n")
    manifest = binder_engine.accept_edition("pub-pins")
    manifest["source_pins"][0]["revision"] = "0" * 26
    (bdir / "editions" / "edition_1.manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="inconsistent pin set"):
        binder_engine.publish_edition("pub-pins", edition_num=1)


def test_publish_refuses_history_that_is_no_longer_verifiable(env):
    bdir = _binder("pub-unavailable")
    _attach(bdir, "pub-unavailable", "src_one", b"tickets: 12\n")
    _set_draft("pub-unavailable", "# Baby Shark\n\nTickets: 12\n")
    manifest = binder_engine.accept_edition("pub-unavailable")
    revision = manifest["source_pins"][0]["revision"]
    commit_path = env["history"].root / "commits" / f"{revision}.json"
    commit_path.unlink()
    assert manifest["pin_digest"]  # the manifest is intact; the history is not

    with pytest.raises(ValueError, match="no longer verifiable"):
        binder_engine.publish_edition("pub-unavailable", edition_num=1)


def test_legacy_manifest_without_pins_still_publishes(env):
    bdir = _binder("pub-legacy")
    _set_draft("pub-legacy", "# Legacy edition\n")
    edition_file = bdir / "editions" / "edition_1.md"
    edition_file.write_text("# Legacy edition\n", encoding="utf-8")
    legacy_manifest = {
        "edition": 1,
        "binder_id": "pub-legacy",
        "created_at": "2026-11-01T00:00:00+00:00",
        "sha256": hashlib.sha256(edition_file.read_bytes()).hexdigest(),
        "file_name": "edition_1.md",
        "reviewer_notes": "Accepted before pins existed",
        "sources_count": 0,
        "requirements_verified": False,
    }
    (bdir / "editions" / "edition_1.manifest.json").write_text(
        json.dumps(legacy_manifest, indent=2), encoding="utf-8"
    )

    receipt = binder_engine.publish_edition("pub-legacy", edition_num=1)

    assert receipt["pin_state"] == reference_pins.STATE_UNAVAILABLE
    assert receipt["source_pins_digest"] == ""
    assert receipt["edition_pin"] == ""
    assert Path(receipt["output_path"]).is_file()


def test_repeating_a_publication_keeps_every_receipt(env):
    bdir = _binder("pub-repeat")
    _attach(bdir, "pub-repeat", "src_one", b"tickets: 12\n")
    first = _accept_and_publish("pub-repeat", "# Baby Shark\n\nTickets: 12\n")
    second = binder_engine.publish_edition("pub-repeat", edition_num=1)

    assert first["receipt_id"] != second["receipt_id"]
    receipts = sorted(
        path.name
        for path in (bdir / "editions").glob("edition_1.pub_receipt.*.json")
        if path.name != "edition_1.pub_receipt.json"
    )
    assert len(receipts) == 2
    assert second["previous_receipt_id"] == first["receipt_id"]
    latest = json.loads(
        (bdir / "editions" / "edition_1.pub_receipt.json").read_text(encoding="utf-8")
    )
    assert latest["receipt_id"] == second["receipt_id"]
