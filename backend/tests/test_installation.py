"""Installation identity, ownership keys and the loopback rule."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.services import installation


def test_uid_is_minted_once_and_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(installation.settings, "udos_home", tmp_path)

    first = installation.uid()
    second = installation.uid()

    assert first == second
    record = json.loads(installation.installation_path().read_text(encoding="utf-8"))
    assert record["uid"] == first
    assert record["schema"] == installation.SCHEMA


def test_installation_file_is_private(tmp_path, monkeypatch):
    monkeypatch.setattr(installation.settings, "udos_home", tmp_path)
    installation.ensure()

    mode = installation.installation_path().stat().st_mode & 0o777
    assert mode == 0o600


def test_existing_identity_is_not_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(installation.settings, "udos_home", tmp_path)
    path = installation.installation_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"schema": installation.SCHEMA, "uid": "abc123"}), encoding="utf-8")

    assert installation.uid() == "abc123"


def test_owner_key_is_per_installation_job_and_day():
    a = installation.owner_key("backup", "2026-12-01", installation="inst-a")
    b = installation.owner_key("backup", "2026-12-01", installation="inst-b")
    c = installation.owner_key("backup", "2026-12-02", installation="inst-a")

    assert a != b, "two installations are two owners of the same job-day"
    assert a != c, "the same installation owns a different key on another day"
    assert a == "inst-a:backup:2026-12-01"


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "localhost", " LocalHost "])
def test_loopback_hosts_are_accepted(host):
    installation.enforce_loopback(host, environ={})


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.7", "::", "cronova.example.com"])
def test_public_binds_are_refused_by_default(host):
    with pytest.raises(installation.BindingError):
        installation.enforce_loopback(host, environ={})


def test_public_bind_allowed_only_with_explicit_consent():
    installation.enforce_loopback("0.0.0.0", environ={"UCORE_ALLOW_REMOTE": "1"})

    with pytest.raises(installation.BindingError):
        installation.enforce_loopback("0.0.0.0", environ={"UCORE_ALLOW_REMOTE": "0"})


def test_role_and_session_follow_the_host_role(monkeypatch):
    monkeypatch.delenv("UCORE_HOST_ROLE", raising=False)
    assert installation.role() == "laptop"
    assert installation.has_session() is True

    monkeypatch.setenv("UCORE_HOST_ROLE", "drone")
    assert installation.role() == "drone"
    assert installation.has_session() is False


def test_default_bind_is_loopback(monkeypatch):
    """A fresh install must not serve the console to the network."""
    monkeypatch.delenv("UCORE_HOST", raising=False)
    source = Path(installation.__file__).resolve().parents[1] / "core" / "settings.py"
    assert 'os.environ.get("UCORE_HOST", "127.0.0.1")' in source.read_text(encoding="utf-8")
    assert os.environ.get("UCORE_HOST", "127.0.0.1") == "127.0.0.1"
