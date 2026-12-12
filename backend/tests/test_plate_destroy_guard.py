"""The user-Vault destroy path deletes only after its backup is verified."""
from __future__ import annotations

import gzip
import json
import tarfile
from pathlib import Path

import pytest

from app.core.settings import settings


@pytest.fixture
def vault(tmp_path, monkeypatch):
    home = tmp_path / "udos"
    user_vault = tmp_path / "Vault"
    home.mkdir()
    (user_vault / "Binder").mkdir(parents=True)
    (user_vault / "Binder" / "brief.md").write_bytes(b"brief")
    (user_vault / "doc.md").write_bytes(b"document \x00\xff")
    monkeypatch.setattr(settings, "vault_root", user_vault)
    monkeypatch.setattr(settings, "udos_home", home)
    monkeypatch.setattr(settings, "logs_dir", home / "logs")

    from plate_refresh import refresh as module

    monkeypatch.setattr(module, "BACKUP_ROOT", home / "backups")
    return user_vault


def _archive(source: Path, destination: Path) -> str:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(destination, "w:gz") as tar:
        tar.add(source, arcname="Vault")
    return str(destination)


def test_verified_backup_matches_every_file(vault, tmp_path):
    from plate_refresh.refresh import verify_archive_backup

    archive = _archive(vault, tmp_path / "backups" / "vault.tar.gz")
    report = verify_archive_backup(archive, vault)
    assert report["ok"] is True
    assert report["checked"] == 2
    assert report["missing"] == []


def test_backup_with_missing_file_is_not_recovery_evidence(vault, tmp_path):
    from plate_refresh.refresh import verify_archive_backup

    archive = tmp_path / "backups" / "partial.tar.gz"
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(vault / "doc.md", arcname="Vault/doc.md")
    report = verify_archive_backup(str(archive), vault)
    assert report["ok"] is False
    assert report["missing"] == ["Binder/brief.md"]


def test_backup_with_changed_bytes_is_rejected(vault, tmp_path):
    from plate_refresh.refresh import verify_archive_backup

    changed = tmp_path / "changed"
    (changed / "Binder").mkdir(parents=True)
    (changed / "Binder" / "brief.md").write_bytes(b"tampered")
    (changed / "doc.md").write_bytes(b"document \x00\xff")
    archive = _archive(changed, tmp_path / "backups" / "changed.tar.gz")
    report = verify_archive_backup(archive, vault)
    assert report["ok"] is False
    assert report["mismatched"] == ["Binder/brief.md"]


def test_symlinked_vault_is_refused(vault, tmp_path):
    from plate_refresh.refresh import verify_archive_backup

    (vault / "link.md").symlink_to(vault / "doc.md")
    archive = _archive(vault, tmp_path / "backups" / "vault.tar.gz")
    report = verify_archive_backup(archive, vault)
    assert report["ok"] is False
    assert any("symbolic link" in error for error in report["errors"])


def test_destroy_deletes_only_after_verification(vault):
    from plate_refresh.refresh import _destroy_user_vault

    result = _destroy_user_vault()
    assert result.success is True
    assert result.backup_path
    assert (Path(result.backup_path)).is_file()
    assert not any(vault.iterdir())
    assert vault.exists()

    spool = Path(settings.logs_dir) / "vault_user_test.spool.json.gz"
    records = list(Path(settings.logs_dir).glob("vault_user_*.spool.json.gz"))
    assert records
    record = json.loads(gzip.open(records[0], "rt", encoding="utf-8").read())
    assert record["backup_verified"]["ok"] is True
    assert spool  # keep the path referenced for readability


def test_discovery_resolves_configured_roots_not_legacy_literals(vault, tmp_path, monkeypatch):
    """DESTROY discovery reports settings roots; the legacy home layout never appears."""
    from plate_refresh import refresh as module

    personal = tmp_path / "Personal"
    shared = tmp_path / "Community"
    public = tmp_path / "Reference"
    for root, marker in ((personal, "note.md"), (shared, "team.md")):
        root.mkdir(parents=True)
        (root / marker).write_bytes(b"x")
    monkeypatch.setattr(settings, "shared_vault_root", shared)
    monkeypatch.setattr(settings, "public_vault_root", public)

    paths = module.vault_paths()
    assert paths["user"] == vault
    assert paths["shared"] == shared
    assert paths["global"] == public / "global-knowledge"
    assert paths["public"] == public / "doc-sites"
    assert paths["code"] == settings.udos_root

    discovery = module._discover_vaults()
    assert discovery["vaults"]["user"]["path"] == str(vault)
    assert discovery["vaults"]["user"]["files"] == 2
    assert discovery["vaults"]["shared"]["files"] == 1
    legacy = {str(Path.home() / "Vault"), str(Path.home() / "Shared")}
    assert legacy.isdisjoint({stats["path"] for stats in discovery["vaults"].values()})


def test_destroy_keeps_the_vault_when_verification_fails(vault, monkeypatch):
    from plate_refresh import refresh as module

    monkeypatch.setattr(
        module,
        "verify_archive_backup",
        lambda *_args, **_kwargs: {
            "ok": False,
            "checked": 0,
            "missing": ["doc.md"],
            "mismatched": [],
            "extra": [],
            "errors": [],
        },
    )
    result = module._destroy_user_vault()
    assert result.success is False
    assert "did not verify" in result.rebuild_output
    assert (vault / "doc.md").read_bytes() == b"document \x00\xff"
    assert (vault / "Binder" / "brief.md").exists()
