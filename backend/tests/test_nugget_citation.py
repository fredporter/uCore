"""Nuggets cite an exact preserved revision, and refuse when they cannot."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from app.core.settings import settings


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    home = tmp_path / "udos"
    vault = tmp_path / "Vault"
    home.mkdir()
    vault.mkdir()
    monkeypatch.setattr(settings, "udos_home", home)
    monkeypatch.setattr(settings, "vault_root", vault)
    monkeypatch.setattr(settings, "data_dir", home / "data")

    from app.services.vault_history import VaultHistoryStore
    from app.skills.builtin import skill_nuggets_and_spool as module

    store = VaultHistoryStore(
        root=vault / "Memory" / "Archive" / "History",
        staging_root=home / "staging",
        index_path=home / "history.sqlite3",
        min_saving_bytes=32,
    )
    monkeypatch.setattr(module, "SPOOL_DIR", home / "logs")
    monkeypatch.setattr(module, "BACKUP_DIR", home / "backups")
    monkeypatch.setattr(module, "NUGGET_DIR", home / "nuggets")
    monkeypatch.setattr(module, "CITATION_STORE_FACTORY", lambda: store)
    return {"home": home, "vault": vault, "module": module, "store": store}


def _read_nugget(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


@pytest.mark.asyncio
async def test_file_nugget_cites_a_bounded_byte_span(runtime, tmp_path):
    source = tmp_path / "tickets.csv"
    payload = b"ticket,spend\nT-1,1200\nT-2,1250\n"
    source.write_bytes(payload)

    result = await runtime["module"].NuggetCreateSkill().run(
        component_id="baby-shark-tickets",
        component_type="legacy",
        version="1.0.0",
        source_path=str(source),
        description="Archived ticket extract",
    )

    assert result["success"] is True
    assert result["citation_status"] == "pinned"
    citation = result["citation"]
    assert citation["schema"] == "ucore.citation/1"
    assert citation["extract"]["kind"] == "bytes"
    assert citation["extract"]["byte_offset"] == 0
    assert citation["extract"]["byte_length"] == len(payload)
    assert citation["extract"]["text"].startswith("ticket,spend")
    stored = runtime["store"].payload_for(citation["revision"])
    assert stored[0 : citation["extract"]["byte_length"]] == payload

    record = _read_nugget(result["nugget_path"])
    assert record["citation"]["revision"] == citation["revision"]
    assert record["salvaged"]["source_summary"].startswith("ticket,spend")


@pytest.mark.asyncio
async def test_folder_nugget_cites_an_inventory_digest(runtime, tmp_path):
    folder = tmp_path / "campaign"
    folder.mkdir()
    (folder / "a.md").write_bytes(b"alpha\n")
    (folder / "nested").mkdir()
    (folder / "nested" / "b.md").write_bytes(b"beta\n")

    result = await runtime["module"].NuggetCreateSkill().run(
        component_id="baby-shark-campaign",
        source_path=str(folder),
    )

    assert result["success"] is True
    extract = result["citation"]["extract"]
    assert extract["kind"] == "inventory"
    assert extract["files"] == 2
    payload = runtime["store"].payload_for(result["citation"]["revision"])
    inventory = json.loads(payload)
    assert inventory["schema"] == "ucore.nugget.inventory/1"
    assert [item["path"] for item in inventory["files"]] == ["a.md", "nested/b.md"]


@pytest.mark.asyncio
async def test_citation_survives_a_source_revision(runtime, tmp_path):
    source = tmp_path / "spend.json"
    source.write_bytes(b'{"window":"w1","spend_cents":1000}\n')
    first = await runtime["module"].NuggetCreateSkill().run(
        component_id="baby-shark-spend",
        version="1.0.0",
        source_path=str(source),
    )

    source.write_bytes(b'{"window":"w1","spend_cents":1250}\n')
    second = await runtime["module"].NuggetCreateSkill().run(
        component_id="baby-shark-spend",
        version="2.0.0",
        source_path=str(source),
    )

    assert first["citation"]["source_id"] == second["citation"]["source_id"]
    assert first["citation"]["revision"] != second["citation"]["revision"]
    assert runtime["store"].payload_for(first["citation"]["revision"]).endswith(b"1000}\n")
    assert runtime["store"].payload_for(second["citation"]["revision"]).endswith(b"1250}\n")


@pytest.mark.asyncio
async def test_refuses_a_symlinked_source(runtime, tmp_path):
    real = tmp_path / "real.md"
    real.write_bytes(b"content\n")
    link = tmp_path / "link.md"
    link.symlink_to(real)

    result = await runtime["module"].NuggetCreateSkill().run(
        component_id="baby-shark-link",
        source_path=str(link),
    )

    assert result["success"] is False
    assert result["reason"] == "citation_unavailable"
    nugget_dir = runtime["module"].NUGGET_DIR
    assert not list(nugget_dir.glob("nugget_*.json.gz")) if nugget_dir.exists() else True


@pytest.mark.asyncio
async def test_refuses_when_the_store_cannot_be_written(runtime, tmp_path, monkeypatch):
    source = tmp_path / "tickets.csv"
    source.write_bytes(b"ticket,spend\n")
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")

    def blocked() -> object:
        from app.services.vault_history import VaultHistoryStore

        return VaultHistoryStore(
            root=blocker / "History",
            staging_root=blocker / "staging",
            index_path=blocker / "index.sqlite3",
        )

    monkeypatch.setattr(runtime["module"], "CITATION_STORE_FACTORY", blocked)
    result = await runtime["module"].NuggetCreateSkill().run(
        component_id="baby-shark-blocked",
        source_path=str(source),
    )

    assert result["success"] is False
    assert result["reason"] == "citation_unavailable"
    assert result["source_intact"] is True
    assert not list(runtime["module"].NUGGET_DIR.glob("nugget_*.json.gz"))


@pytest.mark.asyncio
async def test_list_reports_and_filters_pinned_nuggets(runtime, tmp_path):
    module = runtime["module"]
    source = tmp_path / "tickets.csv"
    source.write_bytes(b"ticket,spend\nT-1,1200\n")
    await module.NuggetCreateSkill().run(
        component_id="baby-shark-tickets",
        source_path=str(source),
    )
    legacy_record = module._build_spool_record(
        event="nugget",
        component_id="legacy-unpinned",
        component_type="legacy",
        version="0.0.0",
        metadata={"description": "created before citations existed"},
    )
    module._write_nugget_file(legacy_record)

    listed = await module.NuggetListSkill().run()
    assert listed["total"] == 2
    by_id = {item["component_id"]: item for item in listed["nuggets"]}
    assert by_id["baby-shark-tickets"]["pinned"] is True
    assert by_id["legacy-unpinned"]["pinned"] is False
    assert by_id["baby-shark-tickets"]["citation_revision"]

    filtered = await module.NuggetListSkill().run(pinned_only=True)
    assert filtered["total"] == 1
    assert filtered["nuggets"][0]["component_id"] == "baby-shark-tickets"
    assert filtered["filters"]["pinned_only"] is True
