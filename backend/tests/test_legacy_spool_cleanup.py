"""Legacy SPOOL cleanup must fail closed and UNFURL must restore exact bytes."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from app.core.settings import settings


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    """Disposable UDOS_HOME/Vault plus patched module-level constants."""
    home = tmp_path / "udos"
    vault = tmp_path / "Vault"
    home.mkdir()
    vault.mkdir()
    monkeypatch.setattr(settings, "udos_home", home)
    monkeypatch.setattr(settings, "vault_root", vault)
    monkeypatch.setattr(settings, "data_dir", home / "data")

    from app.services.vault_history import VaultHistoryStore
    from app.skills.builtin import skill_nuggets_and_spool as module

    monkeypatch.setattr(module, "SPOOL_DIR", home / "logs")
    monkeypatch.setattr(module, "BACKUP_DIR", home / "backups")
    monkeypatch.setattr(module, "NUGGET_DIR", home / "nuggets")

    # Nugget citations use an injected store so a test that makes the Vault root
    # unusable still exercises the removal gate rather than the citation path.
    citation_store = VaultHistoryStore(
        root=vault / "Memory" / "Archive" / "History",
        staging_root=home / "staging",
        index_path=home / "history.sqlite3",
        min_saving_bytes=32,
    )
    monkeypatch.setattr(module, "CITATION_STORE_FACTORY", lambda: citation_store)
    return {"home": home, "vault": vault, "module": module, "citation_store": citation_store}


@pytest.fixture
def source(tmp_path) -> Path:
    folder = tmp_path / "source"
    folder.mkdir()
    (folder / "draft.md").write_bytes(b"exact legacy bytes \x00\xff")
    (folder / "nested").mkdir()
    (folder / "nested" / "note.txt").write_bytes(b"nested")
    return folder


@pytest.mark.asyncio
async def test_archive_refuses_removal_when_preservation_is_unavailable(
    runtime, source, tmp_path, monkeypatch
):
    # An unusable Vault root models an unmounted volume: the gate cannot
    # produce a verified receipt, so the source must survive.
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(settings, "vault_root", blocker)

    result = await runtime["module"].SpoolArchiveSkill().run(
        component_id="legacy-01",
        source_path=str(source),
        remove_source=True,
    )
    assert result["success"] is False
    assert result["source_removed"] is False
    assert result["source_intact"] is True
    assert result["blocked_reason"]
    assert (source / "draft.md").exists()
    record = json.loads(gzip.open(result["spool_path"], "rt", encoding="utf-8").read())
    assert "preservation" not in record


@pytest.mark.asyncio
async def test_archive_removes_only_after_verified_preservation(runtime, source):
    result = await runtime["module"].SpoolArchiveSkill().run(
        component_id="legacy-02",
        source_path=str(source),
        remove_source=True,
    )
    assert result["success"] is True
    assert result["source_removed"] is True
    assert not source.exists()
    receipt = result["preservation_receipt"]
    assert receipt["kind"] == "preservation.verified"
    assert len(receipt["commit_ids"]) == 2
    restored = Path(receipt["verified_restore"]["destination"])
    assert (restored / "draft.md").read_bytes() == b"exact legacy bytes \x00\xff"
    assert (restored / "nested" / "note.txt").read_bytes() == b"nested"

    record = json.loads(gzip.open(result["spool_path"], "rt", encoding="utf-8").read())
    assert record["preservation"]["kind"] == "preservation.verified"


@pytest.mark.asyncio
async def test_archive_without_removal_keeps_source(runtime, source):
    result = await runtime["module"].SpoolArchiveSkill().run(
        component_id="legacy-03",
        source_path=str(source),
    )
    assert result["success"] is True
    assert result["source_removed"] is False
    assert (source / "draft.md").exists()

@pytest.mark.asyncio
async def test_unfurl_refuses_a_legacy_summary_record(runtime, tmp_path):
    module = runtime["module"]
    record = module._build_spool_record(
        event="archive",
        component_id="legacy-04",
        component_type="legacy",
        version="0.0.0",
        metadata={"source_path": "/tmp/old"},
        salvaged={"source_summary": "only an excerpt"},
    )
    spool_path = module._write_spool_file(record)
    target = tmp_path / "should-not-exist"
    result = await module.SpoolUnfurlSkill().run(
        spool_path=spool_path, target_path=str(target)
    )
    assert result["success"] is False
    assert result["reason"] == "legacy_spool_has_no_payload"
    assert not target.exists()


@pytest.mark.asyncio
async def test_unfurl_restores_verified_bytes(runtime, source, tmp_path):
    module = runtime["module"]
    archived = await module.SpoolArchiveSkill().run(
        component_id="legacy-05",
        source_path=str(source),
        remove_source=True,
    )
    assert archived["success"] is True

    preview = await module.SpoolUnfurlSkill().run(
        spool_path=archived["spool_path"],
        target_path=str(tmp_path / "preview"),
        dry_run=True,
    )
    assert preview["success"] is True
    assert preview["reconstruction"]["verified_bytes"] == len(
        b"exact legacy bytes \x00\xff"
    ) + len(b"nested")

    destination = tmp_path / "restored"
    result = await module.SpoolUnfurlSkill().run(
        spool_path=archived["spool_path"], target_path=str(destination)
    )
    assert result["success"] is True
    assert result["byte_exact"] is True
    assert (destination / "draft.md").read_bytes() == b"exact legacy bytes \x00\xff"
    assert (destination / "nested" / "note.txt").read_bytes() == b"nested"


@pytest.mark.asyncio
async def test_destroy_refuses_removal_without_preservation(
    runtime, source, tmp_path, monkeypatch
):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(settings, "vault_root", blocker)

    result = await runtime["module"].SpoolDestroySkill().run(
        component_id="legacy-06",
        source_path=str(source),
        dry_run=False,
    )
    destroy_step = next(step for step in result["steps"] if step["step"] == "destroy")
    assert destroy_step["status"] == "blocked"
    assert result["success"] is False
    assert (source / "draft.md").exists()


@pytest.mark.asyncio
async def test_nugget_create_refuses_removal_without_preservation(
    runtime, source, tmp_path, monkeypatch
):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(settings, "vault_root", blocker)

    result = await runtime["module"].NuggetCreateSkill().run(
        component_id="legacy-07",
        source_path=str(source),
        remove_source=True,
    )
    assert result["success"] is False
    assert result["source_removed"] is False
    assert result["source_intact"] is True
    assert (source / "draft.md").exists()
