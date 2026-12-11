"""Tests for Decentralized Mesh Transport & Discovery Service (BitCore / BitChat).

Verifies:
- PeerRegistry: local node registration, peer registration, heartbeat update, pruning stale peers
- MeshDiscoveryService: beacon payload format, beacon parsing, loopback ignore
- Mesh API: GET /api/network/mesh/peers, POST /api/network/mesh/announce
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app.api.bitchat_api import register_bitchat_routes
from app.services.mesh_transport import (
    MESH_BEACON_MAGIC,
    MeshDiscoveryService,
    MeshPeer,
    PeerRegistry,
)


def test_peer_registry_lifecycle():
    """Verify local registration, peer registration, status transitions, and pruning."""
    registry = PeerRegistry(local_peer_id="test_node_local", local_node_name="Local uDos")
    assert registry.local_peer_id == "test_node_local"

    peers = registry.get_peers()
    assert len(peers) == 1
    assert peers[0]["peer_id"] == "test_node_local"
    assert peers[0]["is_local"] is True
    assert peers[0]["status"] == "online"

    # Register remote peer
    remote_peer = MeshPeer(
        peer_id="remote_node_1",
        node_name="Living Room Sonic",
        ip="192.168.1.50",
        port=3000,
        service_type="_bitchat._tcp.local.",
        capabilities=["chat", "prose"],
        last_seen=time.time(),
        is_local=False,
    )
    registry.register_peer(remote_peer)

    peers = registry.get_peers()
    assert len(peers) == 2
    remote = next(p for p in peers if p["peer_id"] == "remote_node_1")
    assert remote["node_name"] == "Living Room Sonic"
    assert remote["status"] == "online"

    # Test idle and offline status based on age
    remote_peer.last_seen = time.time() - 70  # 70s ago -> idle
    assert remote_peer.to_dict()["status"] == "idle"

    remote_peer.last_seen = time.time() - 130  # 130s ago -> offline
    assert remote_peer.to_dict()["status"] == "offline"

    # Heartbeat revives status to online
    registry.update_heartbeat("remote_node_1")
    assert registry.get_peer("remote_node_1").status == "online"

    # Stale peer pruning (older than 180s)
    remote_peer.last_seen = time.time() - 200
    pruned = registry.prune_stale_peers(max_age_seconds=180.0)
    assert pruned == 1
    assert registry.get_peer("remote_node_1") is None
    # Local peer should never be pruned
    assert registry.get_peer("test_node_local") is not None


def test_discovery_beacon_payload_and_parse():
    """Verify beacon serialization and parsing."""
    registry = PeerRegistry(local_peer_id="beacon_tester", local_node_name="Tester Node")
    discovery = MeshDiscoveryService(registry=registry, port=3000)

    raw_payload = discovery.build_beacon_payload()
    data = json.loads(raw_payload.decode("utf-8"))
    assert data["magic"] == MESH_BEACON_MAGIC
    assert data["peer_id"] == "beacon_tester"
    assert data["node_name"] == "Tester Node"
    assert "_bitchat._tcp.local." in data["services"]

    # Parsing valid incoming beacon from remote IP
    remote_beacon = json.dumps({
        "magic": MESH_BEACON_MAGIC,
        "peer_id": "remote_beacon_99",
        "node_name": "Studio Workshop Kiosk",
        "port": 3000,
        "service_type": "_bitchat._tcp.local.",
        "capabilities": ["chat", "tasks"],
        "timestamp": time.time(),
    }).encode("utf-8")

    parsed = discovery.parse_beacon_payload(remote_beacon, ("192.168.1.120", 53535))
    assert parsed is not None
    assert parsed.peer_id == "remote_beacon_99"
    assert parsed.node_name == "Studio Workshop Kiosk"
    assert parsed.ip == "192.168.1.120"
    assert parsed.is_local is False

    # Ignore self-beacon
    self_beacon = discovery.build_beacon_payload()
    parsed_self = discovery.parse_beacon_payload(self_beacon, ("127.0.0.1", 53535))
    assert parsed_self is None

    # Ignore non-matching magic
    invalid_beacon = json.dumps({"magic": "OTHER_PROTOCOL"}).encode("utf-8")
    assert discovery.parse_beacon_payload(invalid_beacon, ("10.0.0.1", 53535)) is None


def test_beacon_resources_round_trip_and_sanitisation():
    """K14 S5: opt-in resources round-trip; malformed/private fields dropped."""
    registry = PeerRegistry(local_peer_id="beacon_tester", local_node_name="Tester Node")
    discovery = MeshDiscoveryService(registry=registry, port=3000)

    # Default: announces nothing.
    default_payload = json.loads(discovery.build_beacon_payload().decode("utf-8"))
    assert "resources" not in default_payload

    digest = "a" * 64
    discovery.set_resources([
        {
            "kind": "tomb",
            "profile_id": "tomb-core",
            "edition_digest": digest,
            "capabilities": ["read", "offline"],
            # Private-looking fields must never survive.
            "path": "/Users/fredbook/Documents/Vault/secret.md",
            "title": "Private diary title",
            "wrapped_key": "deadbeef",
        },
        {"kind": "wizard", "profile_id": "not-a-kind"},
        {"kind": "crypt", "profile_id": "bad digest", "edition_digest": "not-hex"},
        "not-an-object",
    ])
    advertised = json.loads(discovery.build_beacon_payload().decode("utf-8"))
    assert advertised["resources"] == [
        {"kind": "tomb", "profile_id": "tomb-core", "capabilities": ["read", "offline"], "edition_digest": digest}
    ]
    assert "secret" not in str(advertised["resources"]).lower()
    assert "wrapped_key" not in str(advertised["resources"])

    parsed = discovery.parse_beacon_payload(discovery.build_beacon_payload(), ("127.0.0.1", 53535))
    assert parsed is None  # self-announcement still ignored

    peer_registry = PeerRegistry(local_peer_id="listener", local_node_name="Listener")
    listener = MeshDiscoveryService(registry=peer_registry, port=3000)
    remote = listener.parse_beacon_payload(discovery.build_beacon_payload(), ("192.168.1.9", 53535))
    assert remote is not None
    assert remote.resources == advertised["resources"]
    # Discovery confers nothing: the peer holds no authority beyond display data.
    assert remote.to_dict()["resources"] == advertised["resources"]


def test_beacon_resources_are_bounded():
    from app.services.mesh_transport import MAX_BEACON_RESOURCES, sanitise_beacon_resources

    many = [
        {"kind": "tomb", "profile_id": f"tomb-{index}", "capabilities": ["read"] * 20}
        for index in range(MAX_BEACON_RESOURCES + 5)
    ]
    cleaned = sanitise_beacon_resources(many)
    assert len(cleaned) == MAX_BEACON_RESOURCES
    assert all(len(entry["capabilities"]) <= 8 for entry in cleaned)
    assert sanitise_beacon_resources("not-a-list") == []
    assert sanitise_beacon_resources(None) == []


@pytest.mark.asyncio
async def test_start_creates_no_tasks_and_sends_nothing(monkeypatch: pytest.MonkeyPatch):
    """K15 S1: start() is explicit-send only — no listener/advertiser tasks,
    and no beacon bytes leave the process."""
    registry = PeerRegistry(local_peer_id="idle_tester", local_node_name="Idle Tester")
    discovery = MeshDiscoveryService(registry=registry, port=3000)

    sent = []
    monkeypatch.setattr(discovery, "send_broadcast_beacon", lambda: sent.append(True) or True)

    await discovery.start()
    assert discovery._running is True
    assert discovery._listener_task is None
    assert discovery._beacon_task is None
    assert sent == []

    await discovery.stop()
    assert discovery._running is False
    assert sent == []


def _mesh_identity():
    return {
        "authenticated": True,
        "active_profile_id": "alice",
        "active_profile": {"id": "alice", "name": "Alice", "role": "knight"},
    }


@pytest.fixture
async def mesh_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create test client for mesh API (K15-gated)."""
    # connections_api imported get_full_identity by-name: patch both seams.
    monkeypatch.setattr(
        "app.services.identity.get_full_identity", lambda: _mesh_identity()
    )
    monkeypatch.setattr(
        "app.api.connections_api.get_full_identity", lambda: _mesh_identity()
    )
    app = web.Application()
    register_bitchat_routes(app)
    async with TestClient(TestServer(app)) as client:
        yield client


@pytest.mark.asyncio
async def test_mesh_api_peers_and_announce(mesh_client):
    """Verify GET /api/network/mesh/peers and POST /api/network/mesh/announce."""
    resp = await mesh_client.get("/api/network/mesh/peers")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    assert "peers" in data
    assert len(data["peers"]) >= 1

    resp_announce = await mesh_client.post("/api/network/mesh/announce")
    assert resp_announce.status == 200
    data_ann = await resp_announce.json()
    assert data_ann["status"] == "ok"
    assert "peer_id" in data_ann
