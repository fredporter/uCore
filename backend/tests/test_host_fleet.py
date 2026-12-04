"""The fleet view: local row always, peer rows only over a real transport.

Read-only by construction: nothing here can trigger, restart or admit. These tests
are about the two rules that keep the panel honest — loopback does no network I/O,
and an offline peer keeps its last good row with the age attached.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.services import host_fleet


def ops_payload(*, install="install-a", role="drone", counts=None, at="2026-12-04T09:00:00+00:00"):
    return {
        "schema": "ucore.ops/1",
        "at": at,
        "installation": {"install_id": install, "role": role, "host": "cmmint-drone"},
        "loopback_only": True,
        "maintenance": {
            "owner": "inproc",
            "paused": False,
            "counts": counts or {"agrees": 8, "owner-lagging": 0},
        },
        "supervisor": {"status": "up", "pin_ok": True, "version": "0.5.0", "reasons": []},
        "receipts": {
            "last_receipt_at": "2026-12-04T08:59:00+00:00",
            "days": 4,
            "clean": True,
            "disagreements_total": 0,
        },
    }


def local_row():
    return host_fleet.row_from_ops("this-mac", ops_payload(install="install-a", role="laptop"))


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    monkeypatch.setattr(host_fleet.settings, "udos_home", tmp_path)
    return tmp_path


@pytest.mark.asyncio
async def test_loopback_does_no_network_io_and_returns_one_row():
    calls: list[str] = []

    async def fetcher(url, timeout):
        calls.append(url)
        return {"ok": True, "payload": ops_payload()}

    fleet = await host_fleet.snapshot(
        local=local_row(),
        transport="loopback",
        fetcher=fetcher,
        peers=[{"host": "cmmint-drone", "base_url": "http://100.64.1.9:8484"}],
    )

    assert calls == [], "a loopback console has no peers to read"
    assert fleet["schema"] == "ucore.hosts/1"
    assert fleet["transport"] == "loopback"
    assert fleet["requires_auth"] is False
    assert [row["host"] for row in fleet["hosts"]] == ["this-mac"]


@pytest.mark.asyncio
async def test_a_federated_peer_is_read_from_its_own_ops_projection():
    async def fetcher(url, timeout):
        assert url == "http://100.64.1.9:8484/api/system/ops"
        assert timeout == host_fleet.TIMEOUT
        return {"ok": True, "payload": ops_payload()}

    fleet = await host_fleet.snapshot(
        local=local_row(),
        transport="tailnet",
        fetcher=fetcher,
        peers=[{"host": "cmmint-drone", "base_url": "http://100.64.1.9:8484"}],
        now=datetime(2026, 12, 4, 9, 1, tzinfo=UTC),
    )

    assert fleet["requires_auth"] is True
    drone = fleet["hosts"][1]
    assert drone["host"] == "cmmint-drone"
    assert drone["state"] == host_fleet.STATE_ONLINE
    assert drone["stale"] is False
    assert drone["age_seconds"] == 60
    assert drone["maintenance"]["verdicts"] == {
        "agrees": 8,
        "owner-lagging": 0,
        "blocked": 0,
        "ineligible-here": 0,
    }
    assert drone["maintenance"]["claims"] == {}, "no claims means no owner is named"
    assert drone["supervisor"]["pin_ok"] is True
    assert drone["receipts"]["days"] == 4


@pytest.mark.asyncio
async def test_an_unreachable_peer_keeps_its_last_good_row_and_its_age():
    async def live(url, timeout):
        return {"ok": True, "payload": ops_payload()}

    peers = [{"host": "cmmint-drone", "base_url": "http://100.64.1.9:8484"}]
    await host_fleet.snapshot(
        local=local_row(),
        transport="tailnet",
        fetcher=live,
        peers=peers,
        now=datetime(2026, 12, 4, 9, 0, tzinfo=UTC),
    )

    async def dead(url, timeout):
        return None

    fleet = await host_fleet.snapshot(
        local=local_row(),
        transport="tailnet",
        fetcher=dead,
        peers=peers,
        now=datetime(2026, 12, 4, 9, 30, tzinfo=UTC),
    )

    drone = fleet["hosts"][1]
    assert drone["state"] == host_fleet.STATE_OFFLINE
    assert drone["stale"] is True, "stale shows its age rather than blocking"
    assert drone["as_of"] == "2026-12-04T09:00:00+00:00"
    assert drone["age_seconds"] == 1800
    assert drone["maintenance"]["verdicts"]["agrees"] == 8, "the last good row survives"


@pytest.mark.asyncio
async def test_a_peer_that_never_answered_is_offline_with_no_age():
    async def dead(url, timeout):
        return None

    fleet = await host_fleet.snapshot(
        local=local_row(),
        transport="wireguard",
        fetcher=dead,
        peers=[{"host": "cmmint-drone", "base_url": "http://10.7.0.2:8484"}],
    )

    drone = fleet["hosts"][1]
    assert drone["state"] == host_fleet.STATE_OFFLINE
    assert drone["stale"] is True
    assert drone["as_of"] == ""
    assert drone["age_seconds"] is None
    assert drone["installation"] == ""


def test_peers_are_read_from_the_operator_file(tmp_path):
    path = tmp_path / "hosts.json"
    path.write_text(
        json.dumps(
            {
                "hosts": [
                    {"host": "cmmint-drone", "base_url": "http://100.64.1.9:8484", "role": "drone"},
                    {"host": "cmmint-drone", "base_url": "http://100.64.1.9:8484"},
                    {"host": "", "base_url": "http://ignore:1"},
                    "not-a-row",
                ]
            }
        ),
        encoding="utf-8",
    )

    peers = host_fleet.load_peers(path)

    assert [peer["host"] for peer in peers] == ["cmmint-drone"]
    assert peers[0]["role"] == "drone"


def test_a_missing_peer_file_means_no_peers_not_an_error(tmp_path):
    assert host_fleet.load_peers(tmp_path / "absent.json") == []


def test_age_is_measured_not_guessed():
    now = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)

    assert host_fleet.age_seconds((now - timedelta(minutes=5)).isoformat(), now) == 300
    assert host_fleet.age_seconds("", now) is None
    assert host_fleet.age_seconds("yesterday", now) is None
    assert host_fleet.age_seconds((now + timedelta(minutes=5)).isoformat(), now) == 0

