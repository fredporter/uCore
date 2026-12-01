"""Installation identity, ownership keys and the loopback rule."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services import installation


def test_uid_comes_from_the_existing_identity(monkeypatch):
    """One identity, not two: ownership uses identity.install_id."""
    import app.services.identity as identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: {"install_id": "mac-arm64-af6f24a3"})

    assert installation.uid() == "mac-arm64-af6f24a3"


def test_uid_is_empty_when_identity_is_not_initialised(monkeypatch):
    """An unknown owner is better than an invented one."""
    import app.services.identity as identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: {})

    assert installation.uid() == ""
    assert installation.owner_key("backup", "2026-12-01", installation="") == ":backup:2026-12-01"


def test_no_second_identity_store_is_written(tmp_path, monkeypatch):
    """The duplicate installation.json is gone; nothing mints a rival id."""
    monkeypatch.setattr(installation, "__file__", str(tmp_path / "installation.py"))

    assert not hasattr(installation, "ensure"), "installation must not mint its own identity"
    assert not hasattr(installation, "installation_path")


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
