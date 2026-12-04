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


def test_owner_key_names_the_host_when_one_is_given():
    """The label a receipt needs once two hosts run the same build."""
    plain = installation.owner_key("backup", "2026-12-01", installation="inst-a")
    droney = installation.owner_key(
        "backup", "2026-12-01", installation="inst-a", host="cmmint-drone#drone"
    )

    assert plain == "inst-a:backup:2026-12-01", "the default is unchanged"
    assert droney == "inst-a:cmmint-drone#drone:backup:2026-12-01"
    assert droney != plain


def test_day_key_is_the_row_identity_only():
    """Job-day, not installation-job-day: two hosts argue about the same row."""
    assert installation.day_key("backup", "2026-12-01") == "backup:2026-12-01"
    assert installation.day_key("backup", "2026-12-02") != installation.day_key(
        "backup", "2026-12-01"
    )


def test_host_id_pairs_the_installation_with_its_role(monkeypatch):
    import app.services.identity as identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: {"install_id": "mac-arm64-af6f24a3"})
    monkeypatch.delenv("UCORE_HOST_ROLE", raising=False)

    laptop = installation.host_id()
    monkeypatch.setenv("UCORE_HOST_ROLE", "drone")
    drone = installation.host_id()

    assert laptop == "mac-arm64-af6f24a3#laptop"
    assert drone == "mac-arm64-af6f24a3#drone"
    assert laptop != drone, "a cloned install id cannot make the two hosts the same owner"


def test_host_id_is_empty_when_the_installation_is_unnamed(monkeypatch):
    import app.services.identity as identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: {})

    assert installation.host_id() == ""


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "localhost", " LocalHost "])
def test_loopback_hosts_are_accepted(host):
    installation.enforce_loopback(host, environ={})


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.7", "::", "cronova.example.com"])
def test_public_binds_are_refused_by_default(host):
    with pytest.raises(installation.BindingError):
        installation.enforce_loopback(host, environ={})


def test_public_bind_needs_consent_and_a_named_transport():
    """Both halves: the escape hatch alone no longer suffices.

    "Loopback because authentication is off" inverts the moment the console leaves
    loopback, so consent now has to say *how* the exposure is confined.
    """
    consent_only = {"UCORE_ALLOW_REMOTE": "1"}
    with pytest.raises(installation.BindingError):
        installation.enforce_loopback("0.0.0.0", environ=consent_only)

    with pytest.raises(installation.BindingError):
        installation.enforce_loopback("0.0.0.0", environ={"UCORE_ALLOW_REMOTE": "0"})

    installation.enforce_loopback(
        "0.0.0.0",
        environ={"UCORE_ALLOW_REMOTE": "1", "UCORE_FEDERATION_TRANSPORT": "tailnet"},
    )


def test_the_transport_defaults_to_loopback_and_needs_no_auth():
    record = installation.federation_record({})

    assert record["transport"] == "loopback"
    assert record["requires_auth"] is False
    assert record["source"] == "default"
    assert "authentication" in record["doctrine"]


@pytest.mark.parametrize("choice", ["tailnet", "wireguard", "cronova-auth"])
def test_a_remote_transport_requires_authentication(choice):
    record = installation.federation_record({"UCORE_FEDERATION_TRANSPORT": choice})

    assert record["transport"] == choice
    assert record["requires_auth"] is True
    assert record["source"] == "UCORE_FEDERATION_TRANSPORT"


def test_the_transport_is_normalised_and_recorded():
    record = installation.federation_record({"UCORE_FEDERATION_TRANSPORT": "  TailNet "})

    assert record["transport"] == "tailnet"
    assert installation.federation_transport({"UCORE_FEDERATION_TRANSPORT": "WireGuard"}) == "wireguard"


def test_an_unknown_transport_is_refused_not_defaulted():
    """A typo must not silently mean loopback while the configuration claims otherwise."""
    with pytest.raises(installation.TransportError):
        installation.federation_transport({"UCORE_FEDERATION_TRANSPORT": "carrier-pigeon"})
    with pytest.raises(installation.BindingError):
        installation.enforce_loopback(
            "0.0.0.0",
            environ={"UCORE_ALLOW_REMOTE": "1", "UCORE_FEDERATION_TRANSPORT": "nonsense"},
        )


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
