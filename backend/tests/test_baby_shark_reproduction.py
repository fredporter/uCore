"""Baby Shark fixtures: reproduce the recorded mechanics and keep older references."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import baby_shark_fixture as bs  # noqa: E402 - test support module beside this file

from app.core.settings import settings  # noqa: E402
from app.flow import binder_engine
from app.services import intake_service, reference_catalogue, reference_pins
from app.services.spool_package import export_package, restore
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
        "tmp": tmp_path,
    }


def _attach(env, version: str) -> None:
    binder_id = "baby-shark"
    binder_engine.create_binder(
        binder_id=binder_id,
        title="Baby Shark",
        outcome="Reproduce the archived campaign counts and spend windows",
    )
    bdir = env["vault"] / binder_id
    for doc_id, name, payload in bs.files_for(version):
        meta = intake_service.intake_binder_source(
            binder_dir=bdir, file_name=name, content_bytes=payload, doc_id=doc_id
        )
        binder_engine.attach_source_to_binder(
            binder_id=binder_id,
            doc_id=meta["doc_id"],
            file_name=meta["file_name"],
            source_sha256=meta["source_sha256"],
            markdown_path=meta["markdown_path"],
            original_path=meta["original_path"],
        )
    _set_draft(version)


def _set_draft(version: str) -> None:
    bdata = binder_engine.get_binder("baby-shark")
    binder_engine.update_draft(
        "baby-shark", bs.load_version(version)["edition"], bdata["draft_sha256"]
    )


def _revise(env) -> None:
    bdir = env["vault"] / "baby-shark"
    sources_path = bdir / "sources.json"
    sources = json.loads(sources_path.read_text(encoding="utf-8"))
    by_doc = {source["doc_id"]: source for source in sources}
    for doc_id, name, payload in bs.files_for("v2"):
        meta = intake_service.intake_binder_source(
            binder_dir=bdir, file_name=name, content_bytes=payload, doc_id=doc_id
        )
        by_doc[doc_id].update(
            {
                "source_sha256": meta["source_sha256"],
                "markdown_path": meta["markdown_path"],
                "original_path": meta["original_path"],
                "file_name": meta["file_name"],
            }
        )
    sources_path.write_text(json.dumps(sources, indent=2), encoding="utf-8")
    _set_draft("v2")


def _rebuild(env, **kwargs) -> dict:
    return reference_catalogue.rebuild_catalogue(
        store=env["history"],
        db_path=env["db"],
        binders_root=env["vault"],
        nuggets_dir=env["home"] / "nuggets",
        public_root=env["public"],
        **kwargs,
    )


def _summarize_payloads(payloads: dict[str, bytes]) -> dict:
    return bs.summarize(
        {
            "tickets": [
                json.loads(line)
                for line in payloads["tickets"].decode("utf-8").splitlines()
                if line.strip()
            ],
            "windows": json.loads(payloads["spend"].decode("utf-8"))["windows"],
            "plan": json.loads(payloads["plan"].decode("utf-8")),
        }
    )


def _pinned_payloads(manifest: dict, store: VaultHistoryStore) -> dict[str, bytes]:
    payloads: dict[str, bytes] = {}
    for pin in manifest["source_pins"]:
        reference = pin["reference_id"]
        if reference.endswith(":normalized"):
            continue
        for key in ("src_tickets", "src_spend", "src_plan"):
            if reference.endswith(f":{key}"):
                payloads[key.replace("src_", "")] = store.payload_for(pin["revision"])
    return payloads


def test_fixture_manifest_is_honest_and_self_consistent():
    manifest = bs.load_manifest()
    assert "not recovered" in manifest["provenance"].lower()
    assert "derived" in manifest["provenance"].lower()
    for name, digest in manifest["files"].items():
        actual = hashlib.sha256((bs.FIXTURE_ROOT / name).read_bytes()).hexdigest()
        assert actual == digest, name


def test_both_versions_reproduce_their_recorded_goldens():
    expected = bs.load_expected()
    for version_name in bs.VERSIONS:
        version = bs.load_version(version_name)
        summary = bs.summarize(version)
        assert summary == expected[version_name]
        for figure in bs.edition_figures(summary):
            assert figure in version["edition"], figure


def test_archive_only_restore_reproduces_the_v1_output(env, tmp_path):
    _attach(env, "v1")
    manifest = binder_engine.accept_edition("baby-shark")
    receipt = binder_engine.publish_edition("baby-shark")
    assert _summarize_payloads(_pinned_payloads(manifest, env["history"])) == bs.load_expected()["v1"]

    packages = tmp_path / "packages"
    packages.mkdir()
    exported = []
    for doc_id, name, _payload in bs.files_for("v1"):
        source_id = reference_pins.source_id_for(
            env["vault"] / "baby-shark" / "sources" / doc_id / name,
            boundary="binder-source",
        )
        exported.append(Path(export_package(env["history"], source_id, packages)["package"]))

    # Archive-only recovery: the working Binder and its Vault history are gone.
    shutil.rmtree(env["vault"] / "baby-shark")
    shutil.rmtree(env["history"].root)

    restored = restore(exported[0], tmp_path / "unfurled-tickets")
    restored_files = [
        path for path in Path(restored["destination"]).rglob("tickets.jsonl") if path.is_file()
    ]
    assert len(restored_files) == 1
    assert restored_files[0].read_bytes() == (
        bs.FIXTURE_ROOT / "v1" / "tickets.jsonl"
    ).read_bytes()

    env["db"].unlink(missing_ok=True)
    result = reference_catalogue.rebuild_catalogue(
        store=env["history"],
        db_path=env["db"],
        binders_root=env["vault"],
        nuggets_dir=env["home"] / "nuggets",
        public_root=env["public"],
        packages=exported,
    )
    assert result["entries"] > 0
    hits = reference_catalogue.search_references(
        "tickets", db_path=env["db"], kind="binder_source"
    )
    assert hits
    resolved = reference_catalogue.resolve_reference(
        hits[0]["reference_id"], store=env["history"], db_path=env["db"]
    )
    assert resolved["state"] == reference_pins.STATE_PINNED
    assert resolved["verified"] is True

    # The pinned output still reproduces the archived edition that was distributed.
    published = env["public"] / "editions" / "baby-shark" / "edition-1"
    assert hashlib.sha256((published / "index.html").read_bytes()).hexdigest() == (
        receipt["output_sha256"]
    )
    assert receipt["edition_sha256"] == manifest["sha256"]


def test_older_reference_survives_revision_and_publication(env):
    _attach(env, "v1")
    first_manifest = binder_engine.accept_edition("baby-shark")
    first_receipt = binder_engine.publish_edition("baby-shark")
    first_outputs = {
        path.name: path.read_bytes()
        for path in (env["public"] / "editions" / "baby-shark" / "edition-1").iterdir()
    }
    first_manifest_bytes = (
        env["vault"] / "baby-shark" / "editions" / "edition_1.manifest.json"
    ).read_bytes()

    _revise(env)
    second_manifest = binder_engine.accept_edition("baby-shark")
    second_receipt = binder_engine.publish_edition("baby-shark")
    assert second_manifest["edition"] == 2

    # The earlier approved edition and its receipt are untouched.
    assert {
        path.name: path.read_bytes()
        for path in (env["public"] / "editions" / "baby-shark" / "edition-1").iterdir()
    } == first_outputs
    assert (
        env["vault"] / "baby-shark" / "editions" / "edition_1.manifest.json"
    ).read_bytes() == first_manifest_bytes
    assert first_receipt["edition_sha256"] != second_receipt["edition_sha256"]

    # The older citation still reproduces the v1 figures; the newer one the v2 figures.
    assert _summarize_payloads(_pinned_payloads(first_manifest, env["history"])) == (
        bs.load_expected()["v1"]
    )
    assert _summarize_payloads(_pinned_payloads(second_manifest, env["history"])) == (
        bs.load_expected()["v2"]
    )

    _rebuild(env)
    old_source = next(
        pin for pin in first_manifest["source_pins"] if pin["reference_id"].endswith(":src_tickets")
    )
    old_row = reference_catalogue.get_reference(
        f"history:{old_source['source_id']}:{old_source['revision']}", db_path=env["db"]
    )
    assert old_row is not None
    assert old_row["state"] == reference_pins.STATE_REVISED
    resolved = reference_catalogue.resolve_reference(
        old_row["reference_id"], store=env["history"], db_path=env["db"]
    )
    assert resolved["verified"] is True
    old_payload = env["history"].payload_for(resolved["revision"]).decode("utf-8")
    assert json.loads(old_payload.splitlines()[0])["ticket_id"] == "T-101"
    assert '"T-113"' not in old_payload

    pointer = (env["public"] / "editions" / "baby-shark" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "edition-2/index.html" in pointer
    assert "edition-1/index.html" not in pointer


def test_publishing_exposes_only_the_approved_edition(env):
    _attach(env, "v1")
    first_manifest = binder_engine.accept_edition("baby-shark")
    first_receipt = binder_engine.publish_edition("baby-shark")

    # An edit after acceptance is a draft, not a distributable edition.
    bdata = binder_engine.get_binder("baby-shark")
    binder_engine.update_draft(
        "baby-shark", bdata["draft"] + "\nUnapproved sentence\n", bdata["draft_sha256"]
    )
    with pytest.raises((FileNotFoundError, ValueError)):
        binder_engine.publish_edition("baby-shark", edition_num=2)
    first_page = (env["public"] / "editions" / "baby-shark" / "edition-1" / "index.html")
    assert "Unapproved sentence" not in first_page.read_text(encoding="utf-8")
    assert hashlib.sha256(first_page.read_bytes()).hexdigest() == first_receipt["output_sha256"]

    _revise(env)
    second_manifest = binder_engine.accept_edition("baby-shark")
    second_receipt = binder_engine.publish_edition("baby-shark")
    assert second_manifest["edition"] == 2

    editions = sorted(
        path.name
        for path in (env["public"] / "editions" / "baby-shark").iterdir()
        if path.is_dir()
    )
    assert editions == ["edition-1", "edition-2"]
    edition_two = (
        env["public"] / "editions" / "baby-shark" / "edition-2" / "index.html"
    ).read_text(encoding="utf-8")
    assert "Edition 2" in edition_two
    assert "Unapproved sentence" not in edition_two
    assert first_manifest["edition"] == 1
    assert second_receipt["previous_edition"] == 1

    _rebuild(env)
    catalogue_bytes = env["db"].read_bytes()
    assert b'"T-115"' not in catalogue_bytes
