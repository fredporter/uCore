"""Standalone scripts resolve vault roots like settings — never the legacy home layout.

The scripts (vault git guard, vault sync, device capture/observe, uDOS-home
audit) used to hard-code ``~/Vault`` / ``~/Shared``. They now share
``scripts/vault_roots.py``: explicit arg > ``UDOS_*_ROOT`` env >
``$UDOS_HOME/data/vault_paths.json`` > ``~/Documents/Vault`` /
``~/Documents/Shared`` / ``~/Public``. These tests pin that precedence with
monkeypatched env and a tmp ``UDOS_HOME`` only — no real vault is touched.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


vault_roots = _load("vault_roots")
guard = _load("vault_git_guard")
vault_sync = _load("vault_sync")
device_capture = _load("device_capture")
device_observe = _load("device_observe")
audit = _load("audit_udos_home")

_VAULT_ENV = ("UDOS_VAULT_ROOT", "UDOS_USER_VAULT_ROOT", "UDOS_SHARED_ROOT", "UDOS_PUBLIC_ROOT")


def _clear_env(monkeypatch):
    for name in _VAULT_ENV:
        monkeypatch.delenv(name, raising=False)


def _persist(tmp_path: Path, **roots: str) -> Path:
    home = tmp_path / "udos-home"
    (home / "data").mkdir(parents=True)
    (home / "data" / "vault_paths.json").write_text(json.dumps(roots), encoding="utf-8")
    return home


def test_defaults_are_the_documents_layout(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    monkeypatch.setenv("UDOS_HOME", str(tmp_path / "empty-home"))
    home = Path.home()

    assert vault_roots.personal_vault_root() == home / "Documents" / "Vault"
    assert vault_roots.shared_vault_root() == home / "Documents" / "Shared"
    assert vault_roots.public_vault_root() == home / "Public"
    assert vault_roots.global_knowledge_root() == home / "Public" / "global-knowledge"
    assert guard._vault(None) == home / "Documents" / "Vault"
    assert device_capture.lane_roots()["personal"] == home / "Documents" / "Vault" / "Captures"
    assert device_capture.lane_roots()["shared"] == home / "Documents" / "Shared" / "device-captures"
    assert device_observe.captures_root() == home / "Documents" / "Vault" / "Captures"
    assert device_observe.personal_root() == home / "Documents" / "Vault" / "Memory" / "devices"


def test_env_wins_over_persisted_and_default(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    home = _persist(
        tmp_path,
        user=str(tmp_path / "persisted-personal"),
        shared=str(tmp_path / "persisted-shared"),
        public=str(tmp_path / "persisted-public"),
    )
    monkeypatch.setenv("UDOS_HOME", str(home))
    monkeypatch.setenv("UDOS_VAULT_ROOT", str(tmp_path / "env-personal"))
    monkeypatch.setenv("UDOS_SHARED_ROOT", str(tmp_path / "env-shared"))

    assert vault_roots.personal_vault_root() == tmp_path / "env-personal"
    assert vault_roots.shared_vault_root() == tmp_path / "env-shared"
    assert vault_roots.public_vault_root() == tmp_path / "persisted-public"
    monkeypatch.delenv("UDOS_VAULT_ROOT")
    monkeypatch.setenv("UDOS_USER_VAULT_ROOT", str(tmp_path / "alias-personal"))
    assert vault_roots.personal_vault_root() == tmp_path / "alias-personal"
    assert vault_roots.personal_vault_root(tmp_path / "explicit") == tmp_path / "explicit"
    assert guard._vault(str(tmp_path / "explicit")) == tmp_path / "explicit"
    assert vault_sync.personal_vault_root(tmp_path / "explicit") == tmp_path / "explicit"


def test_persisted_topology_is_used_without_env(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    home = _persist(
        tmp_path,
        user=str(tmp_path / "persisted-personal"),
        shared=str(tmp_path / "persisted-shared"),
        public=str(tmp_path / "persisted-public"),
    )
    monkeypatch.setenv("UDOS_HOME", str(home))

    paths = vault_roots.vault_paths()
    assert paths["user"] == tmp_path / "persisted-personal"
    assert paths["shared"] == tmp_path / "persisted-shared"
    assert paths["public"] == tmp_path / "persisted-public"
    assert guard._vault(None) == tmp_path / "persisted-personal"
    assert device_capture.lane_roots()["shared"] == tmp_path / "persisted-shared" / "device-captures"
    assert not (tmp_path / "persisted-personal").exists()


def test_malformed_persisted_file_falls_back_to_defaults(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    home = tmp_path / "udos-home"
    (home / "data").mkdir(parents=True)
    (home / "data" / "vault_paths.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("UDOS_HOME", str(home))

    assert vault_roots.personal_vault_root() == Path.home() / "Documents" / "Vault"


def test_relative_persisted_entry_is_ignored(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    home = _persist(tmp_path, user="relative/path", shared=str(tmp_path / "ok-shared"))
    monkeypatch.setenv("UDOS_HOME", str(home))

    assert vault_roots.personal_vault_root() == Path.home() / "Documents" / "Vault"
    assert vault_roots.shared_vault_root() == tmp_path / "ok-shared"


def test_vault_sync_repo_is_optional(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    env = {k: v for k, v in os.environ.items() if k not in _VAULT_ENV}
    help_result = subprocess.run(
        [sys.executable, str(SCRIPTS / "vault_sync.py"), "--help"],
        capture_output=True, text=True, check=False, env=env, timeout=30,
    )
    assert help_result.returncode == 0, help_result.stdout + help_result.stderr
    assert help_result.stdout.count("--repo") >= 1
    # Resolved default: audit of an empty tmp repo resolves via env, no CLI error.
    repo = tmp_path / "vault"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    (repo / "a.md").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x",
         "commit", "-q", "-m", "init"],
        check=True, capture_output=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "vault_sync.py"), "--check"],
        capture_output=True, text=True, check=False,
        env={**env, "UDOS_VAULT_ROOT": str(repo)}, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "history markers OK" in result.stdout


def test_audit_reports_configured_and_legacy_roots(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    home = _persist(
        tmp_path,
        user=str(tmp_path / "configured-user"),
        shared=str(tmp_path / "configured-shared"),
        public=str(tmp_path / "configured-public"),
    )
    monkeypatch.setenv("UDOS_HOME", str(home))

    # TMP configured roots only: inventory() sizes every root it reports,
    # and the legacy entries are the real ~/Vault + ~/Shared (small).
    report = audit.inventory(tmp_path / "target")

    layers = {entry["layer"]: entry["path"] for entry in report["portable_vault_roots"]}
    assert layers == {
        "user": str(tmp_path / "configured-user"),
        "shared": str(tmp_path / "configured-shared"),
        "public": str(tmp_path / "configured-public"),
    }
    assert report["policy"]["keep"] == [
        str(tmp_path / "configured-user"),
        str(tmp_path / "configured-shared"),
        str(tmp_path / "configured-public"),
    ]
    legacy = {entry["path"] for entry in report["legacy_vault_roots"]}
    assert legacy == {str(Path.home() / "Vault"), str(Path.home() / "Shared")}
    assert not legacy & set(report["policy"]["keep"])


def test_both_import_styles_resolve_the_same_roots(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    monkeypatch.setenv("UDOS_HOME", str(tmp_path / "empty-home"))
    monkeypatch.setenv("UDOS_VAULT_ROOT", str(tmp_path / "styled-personal"))

    from scripts import vault_git_guard as package_guard
    from scripts import vault_sync as package_sync

    assert package_guard._vault(None) == tmp_path / "styled-personal"
    assert guard._vault(None) == tmp_path / "styled-personal"
    # vault_sync shares the same sibling-or-package fallback; pin it too so a
    # future edit that drops the fallback branch fails here, not in production.
    assert package_sync.personal_vault_root() == tmp_path / "styled-personal"
    assert vault_sync.personal_vault_root() == tmp_path / "styled-personal"
