"""The reference catalogue is a rebuildable view of pinned source and output revisions."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.core.settings import settings
from app.flow import binder_engine
from app.services import intake_service, reference_catalogue, reference_pins
from app.services.spool_package import export_package
from app.services.vault_history import VaultHistoryStore


@pytest.fixture
def env(tmp_path, monkeypatch):
    vault = tmp_path / "Vault"
    public = tmp_path / "Public"
    home = tmp_path / "udos"
    for folder in (vault, public, home):
        folder.mkdir(parents=True)
    history = VaultHistoryStore(
        root=vault / "Memory" / "Archive" / "History",
        staging_root=home / "staging",
        index_path=home / "history.sqlite3",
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
    monkeypatch.setattr(settings, "udos_home", home)
    monkeypatch.setattr(settings, "vault_root", vault)
    monkeypatch.setattr(settings, "public_vault_root", public)
    return {
        "vault": vault,
        "public": public,
        "home": home,
        "history": history,
        "db": tmp_path / "references.db",
    }


def _accept_and_publish(binder_id: str, payload: bytes, draft: str) -> dict:
    binder_engine.create_binder(
        binder_id=binder_id,
        title="Baby Shark",
        outcome="Reproduce the archived campaign counts",
    )
    bdir = binder_engine._existing_binder_dir(binder_id)
    meta = intake_service.intake_binder_source(
        binder_dir=bdir, file_name="tickets.csv", content_bytes=payload, doc_id="src_tickets"
    )
    binder_engine.attach_source_to_binder(
        binder_id=binder_id,
        doc_id=meta["doc_id"],
        file_name=meta["file_name"],
        source_sha256=meta["source_sha256"],
        markdown_path=meta["markdown_path"],
        original_path=meta["original_path"],
    )
    bdata = binder_engine.get_binder(binder_id)
    binder_engine.update_draft(binder_id, draft, expected_base_hash=bdata["draft_sha256"])
    manifest = binder_engine.accept_edition(binder_id)
    receipt = binder_engine.publish_edition(binder_id)
    return {"manifest": manifest, "receipt": receipt}


def _rebuild(env, **kwargs) -> dict:
    return reference_catalogue.rebuild_catalogue(
        store=env["history"],
        db_path=env["db"],
        binders_root=env["vault"],
        nuggets_dir=env["home"] / "nuggets",
        public_root=env["public"],
        **kwargs,
    )


def test_rebuild_indexes_history_editions_and_publications(env):
    receipt = _accept_and_publish(
        "baby-shark", b"ticket,spend\nT-1,1200\n", "# Baby Shark\n\nTickets: 1\n"
    )["receipt"]

    result = _rebuild(env)

    assert result["entries"] > 0
    assert result["db_bytes"] > 0
    assert result["kinds"]["edition_output"] >= 2
    assert result["kinds"]["publication"] == 1
    assert result["kinds"]["binder_source"] >= 2
    assert result["states"][reference_pins.STATE_PINNED] > 0

    stats = reference_catalogue.catalogue_stats(db_path=env["db"])
    assert stats["entries"] == result["entries"]
    assert stats["kinds"] == result["kinds"]

    published = reference_catalogue.get_reference(
        f"publication:baby-shark:1:{receipt['receipt_id']}", db_path=env["db"]
    )
    assert published is not None
    assert published["output_sha256"] == receipt["output_sha256"]
    assert published["binder_id"] == "baby-shark"
    assert published["edition"] == 1
    assert published["source_id"] == receipt["edition_source_id"]

    # Every row in a healthy scenario must verify, including the edition and
    # publication summaries that are not themselves pin rows.
    for reference_id in (
        "edition:baby-shark:1",
        f"publication:baby-shark:1:{receipt['receipt_id']}",
    ):
        resolved = reference_catalogue.resolve_reference(
            reference_id, store=env["history"], db_path=env["db"]
        )
        assert resolved["state"] == reference_pins.STATE_PINNED, reference_id
        assert resolved["verified"] is True, reference_id
    assert result["states"].get(reference_pins.STATE_UNAVAILABLE, 0) == 0


def test_search_returns_the_pinned_revision_and_resolves_it(env):
    _accept_and_publish("baby-shark", b"ticket,spend\nT-1,1200\n", "# Baby Shark\n\nTickets: 1\n")
    _rebuild(env)

    hits = reference_catalogue.search_references("baby shark", db_path=env["db"])
    assert hits
    edition_hit = next(hit for hit in hits if hit["kind"] == "edition_output")
    resolved = reference_catalogue.resolve_reference(
        edition_hit["reference_id"], store=env["history"], db_path=env["db"]
    )
    assert resolved["state"] == reference_pins.STATE_PINNED
    assert resolved["verified"] is True
    assert resolved["revision"] == edition_hit["revision"]

    by_kind = reference_catalogue.search_references(
        "tickets", db_path=env["db"], kind="binder_source"
    )
    assert by_kind
    assert {hit["kind"] for hit in by_kind} == {"binder_source"}


def test_binder_source_citations_keep_both_edition_revisions_after_rebuild(env):
    first = _accept_and_publish(
        "baby-shark", b"ticket,spend\nT-1,1200\n", "# Baby Shark\n\nTickets: 1\n"
    )["manifest"]
    _rebuild(env)
    bdir = binder_engine._existing_binder_dir("baby-shark")
    markdown = bdir / "sources" / "src_tickets" / "document.md"
    markdown.write_text("# Revised source notes\n", encoding="utf-8")
    second = binder_engine.accept_edition("baby-shark")
    reference_catalogue.refresh_binder_edition(
        bdir / "editions" / f"edition_{second['edition']}.manifest.json",
        store=env["history"], db_path=env["db"],
    )

    latest_pin = next(
        pin for pin in second["source_pins"] if pin["reference_id"].endswith(":normalized")
    )
    latest_reference = f"edition-source:{second['edition']}:{latest_pin['reference_id']}"
    for source_id in (None, latest_pin["source_id"]):
        assert reference_catalogue.latest_binder_source_reference(
            "baby-shark", source_id, db_path=env["db"]
        ) == latest_reference
    with pytest.raises(ValueError, match="No matching Markdown source"):
        reference_catalogue.latest_binder_source_reference(
            "baby-shark", "another-source", db_path=env["db"]
        )

    revisions = []
    markdown.unlink()
    for manifest in (first, second):
        pin = next(
            pin for pin in manifest["source_pins"] if pin["reference_id"].endswith(":normalized")
        )
        reference_id = f"edition-source:{manifest['edition']}:{pin['reference_id']}"
        entry = reference_catalogue.get_reference(reference_id, db_path=env["db"])
        assert entry["binder_id"] == "baby-shark"
        assert entry["edition"] == manifest["edition"]
        resolved = reference_catalogue.resolve_reference(
            reference_id, store=env["history"], db_path=env["db"]
        )
        assert resolved["verified"] is True
        assert resolved["revision"] == pin["revision"]
        assert resolved["payload_sha256"] == pin["payload_sha256"]
        excerpt, citation = reference_catalogue.read_binder_source_excerpt(
            "baby-shark", reference_id, store=env["history"], db_path=env["db"]
        )
        assert excerpt.encode("utf-8") == env["history"].payload_for(pin["revision"])
        assert citation["revision"] == pin["revision"]
        with pytest.raises(ValueError, match="specified Binder"):
            reference_catalogue.read_binder_source_excerpt(
                "another-binder", reference_id, store=env["history"], db_path=env["db"]
            )
        revisions.append(resolved["revision"])
    assert revisions[0] != revisions[1]


def test_rebuild_is_idempotent_and_rebuildable_from_archives(env):
    _accept_and_publish("baby-shark", b"ticket,spend\nT-1,1200\n", "# Baby Shark\n\nTickets: 1\n")
    first = _rebuild(env)
    ids_first = {
        row["reference_id"]
        for row in reference_catalogue.search_references("", db_path=env["db"], limit=500)
    }
    second = _rebuild(env)
    ids_second = {
        row["reference_id"]
        for row in reference_catalogue.search_references("", db_path=env["db"], limit=500)
    }
    assert first["entries"] == second["entries"]
    assert ids_first == ids_second

    env["db"].unlink()
    third = _rebuild(env)
    assert third["entries"] == first["entries"]
    assert reference_catalogue.catalogue_stats(db_path=env["db"])["entries"] == first["entries"]


def test_rebuild_from_a_verified_package_when_the_history_is_gone(env, tmp_path):
    _accept_and_publish("baby-shark", b"ticket,spend\nT-1,1200\n", "# Baby Shark\n\nTickets: 1\n")
    source_id = reference_pins.source_id_for(
        env["vault"] / "baby-shark" / "sources" / "src_tickets" / "tickets.csv",
        boundary="binder-source",
    )
    package = tmp_path / "packages"
    package.mkdir()
    exported = export_package(env["history"], source_id, package, kind="complete")
    package_path = Path(exported["package"])

    shutil.rmtree(env["history"].root)
    env["db"].unlink(missing_ok=True)

    result = reference_catalogue.rebuild_catalogue(
        store=env["history"],
        db_path=env["db"],
        binders_root=env["vault"],
        nuggets_dir=env["home"] / "nuggets",
        public_root=env["public"],
        packages=[package_path],
    )

    assert result["entries"] > 0
    assert result["kinds"]["binder_source"] >= 1
    spool_hits = [
        row
        for row in reference_catalogue.search_references("", db_path=env["db"], limit=500)
        if row["reference_id"].startswith("spool:")
    ]
    assert spool_hits
    resolved = reference_catalogue.resolve_reference(
        spool_hits[0]["reference_id"], store=env["history"], db_path=env["db"]
    )
    assert resolved["state"] == reference_pins.STATE_PINNED
    assert resolved["verified"] is True
    assert resolved["package"] == str(package_path)


def test_an_unverified_package_is_not_indexed(env, tmp_path):
    _accept_and_publish("baby-shark", b"ticket,spend\nT-1,1200\n", "# Baby Shark\n\nTickets: 1\n")
    source_id = reference_pins.source_id_for(
        env["vault"] / "baby-shark" / "sources" / "src_tickets" / "tickets.csv",
        boundary="binder-source",
    )
    package_dir = tmp_path / "packages"
    package_dir.mkdir()
    exported = export_package(env["history"], source_id, package_dir, kind="complete")
    package_path = Path(exported["package"])
    object_file = next((package_path / "objects").iterdir())
    object_file.write_bytes(b"tampered")

    result = _rebuild(env, packages=[package_path])

    assert result["packages"] == [str(package_path)]
    assert not [
        row
        for row in reference_catalogue.search_references("", db_path=env["db"], limit=500)
        if row["reference_id"].startswith("spool:")
    ]
    assert result["kinds"].get("edition_output")


def test_a_revision_is_marked_revised_and_the_older_reference_resolves(env):
    bdir = env["vault"] / "baby-shark"
    first = _accept_and_publish(
        "baby-shark", b"window,spend\nw1,1000\n", "# Baby Shark\n\nSpend: 1000\n"
    )
    revised = intake_service.intake_binder_source(
        binder_dir=bdir,
        file_name="tickets.csv",
        content_bytes=b"window,spend\nw1,1250\n",
        doc_id="src_tickets",
    )
    sources_path = bdir / "sources.json"
    sources = json.loads(sources_path.read_text(encoding="utf-8"))
    sources[0].update(
        {
            "source_sha256": revised["source_sha256"],
            "markdown_path": revised["markdown_path"],
            "original_path": revised["original_path"],
        }
    )
    sources_path.write_text(json.dumps(sources, indent=2), encoding="utf-8")
    bdata = binder_engine.get_binder("baby-shark")
    binder_engine.update_draft("baby-shark", "# Baby Shark\n\nSpend: 1250\n", bdata["draft_sha256"])
    binder_engine.accept_edition("baby-shark")

    _rebuild(env)

    old_source = first["manifest"]["source_pins"][0]
    old_row = reference_catalogue.get_reference(
        f"history:{old_source['source_id']}:{old_source['revision']}", db_path=env["db"]
    )
    assert old_row is not None
    assert old_row["state"] == reference_pins.STATE_REVISED
    resolved = reference_catalogue.resolve_reference(
        old_row["reference_id"], store=env["history"], db_path=env["db"]
    )
    assert resolved["verified"] is True
    assert env["history"].payload_for(resolved["revision"]) == b"window,spend\nw1,1000\n"

    edition_one = reference_catalogue.get_reference("edition:baby-shark:1", db_path=env["db"])
    edition_two = reference_catalogue.get_reference("edition:baby-shark:2", db_path=env["db"])
    assert edition_one and edition_two
    assert edition_one["revision"] != edition_two["revision"]


def test_scope_is_filtered_before_results(env):
    _accept_and_publish("baby-shark", b"ticket,spend\nT-1,1200\n", "# Baby Shark\n\nTickets: 1\n")
    _rebuild(env, scope="user")

    assert reference_catalogue.search_references("baby", db_path=env["db"], scope="user")
    assert not reference_catalogue.search_references("baby", db_path=env["db"], scope="shared")


def test_missing_catalogue_is_an_empty_read(env, tmp_path):
    absent = tmp_path / "absent.db"
    assert reference_catalogue.search_references("anything", db_path=absent) == []
    assert reference_catalogue.get_reference("edition:x:1", db_path=absent) is None
    assert reference_catalogue.resolve_reference(
        "edition:x:1", store=env["history"], db_path=absent
    )["state"] == "missing"
    assert reference_catalogue.catalogue_stats(db_path=absent)["entries"] == 0
