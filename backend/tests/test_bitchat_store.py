"""Tests for BitChat Sovereign Message Store, Binder Evidence Bridge & WebSocket API.

Verifies:
- BitChatStore: message recording, retrieval by channel, Feed Activity Pod alerting
- save_to_binder: formatted markdown evidence written to ~/Vault/binders/<binder>/evidence/chats/
- convert_message_to_task: promoting message into sovereign .tasker task
- REST API: GET/POST /api/network/bitchat/messages, /send, /save-to-binder, /convert-to-task
- WebSocket: GET /api/network/bitchat/ws handshake and live broadcasting
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app.api.bitchat_api import register_bitchat_routes
from app.core.settings import settings
from app.services.bitchat_store import BitChatStore


def _identity(profile_id="alice", name="Alice", role="knight", authenticated=True):
    return {
        "authenticated": authenticated,
        "active_profile_id": profile_id if authenticated else "",
        "active_profile": {"id": profile_id, "name": name, "role": role} if profile_id else None,
    }


def _set_identity(monkeypatch: pytest.MonkeyPatch, identity: dict) -> None:
    """Patch both get_full_identity seams (connections_api imported by-name)."""
    monkeypatch.setattr("app.services.identity.get_full_identity", lambda: identity)
    monkeypatch.setattr("app.api.connections_api.get_full_identity", lambda: identity)


def test_bitchat_store_messaging_and_query(tmp_path: Path):
    """Verify sending and querying messages in isolated sqlite pod."""
    db_file = tmp_path / "pods" / "bitchat.db"
    store = BitChatStore(db_path=db_file)

    msg1 = store.send_message(
        sender_name="Alice",
        content="Hello sovereign world!",
        channel="#general",
        sender_peer_id="peer_alice",
    )
    assert msg1["msg_id"].startswith("msg_")
    assert msg1["content"] == "Hello sovereign world!"

    msg2 = store.send_message(
        sender_name="Bob",
        content="Testing emergency broadcast channel.",
        channel="#briefing",
        sender_peer_id="peer_bob",
    )

    general_msgs = store.get_messages(channel="#general")
    assert len(general_msgs) == 1
    assert general_msgs[0]["content"] == "Hello sovereign world!"

    briefing_msgs = store.get_messages(channel="#briefing")
    assert len(briefing_msgs) == 1
    assert briefing_msgs[0]["content"] == "Testing emergency broadcast channel."

    store.close()


def test_bitchat_save_to_binder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify exporting selected messages as markdown evidence into a binder."""
    db_file = tmp_path / "pods" / "bitchat.db"
    vault_root = tmp_path / "Vault"
    store = BitChatStore(db_path=db_file)

    m1 = store.send_message("Charlie", "Decision made: use port 53535 for local beacons.", channel="#engineering")
    m2 = store.send_message("Dana", "Confirmed, standard socket broadcast works without zeroconf wheel.", channel="#engineering")

    from app.flow import binder_engine

    monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault_root)
    monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault_root / "Binders")
    binder_engine.create_binder("MeshNetwork", "Mesh Network", "Record discussions")
    res = store.save_to_binder(
        msg_ids=[m1["msg_id"], m2["msg_id"]],
        binder_name="MeshNetwork",
        title="Beacon Protocol Consensus",
        vault_root=vault_root,
    )

    assert res["ok"] is True
    assert res["saved_count"] == 2

    evidence_file = Path(res["path"])
    assert evidence_file.is_relative_to(vault_root / "MeshNetwork" / "docs")
    assert evidence_file.exists()
    content = evidence_file.read_text(encoding="utf-8")

    assert "# Beacon Protocol Consensus" in content
    assert "Decision made: use port 53535" in content
    assert "Confirmed, standard socket broadcast" in content
    assert "type: evidence" in content
    assert "source: bitchat" in content

    # Check that messages in store are marked as saved
    msgs = store.get_messages(channel="#engineering")
    for m in msgs:
        assert m["saved_to_binder"] is True
        assert m["binder_evidence_path"] == str(evidence_file)

    store.close()


def test_bitchat_convert_to_task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify converting a chat message into a .tasker markdown task."""
    db_file = tmp_path / "pods" / "bitchat.db"
    vault_root = tmp_path / "Vault"
    store = BitChatStore(db_path=db_file)

    from app.core.settings import settings
    monkeypatch.setattr(settings, "vault_root", vault_root)

    m = store.send_message("Eve", "Please update the mesh transport docs before Monday.", channel="#general")
    res = store.convert_message_to_task(
        msg_id=m["msg_id"],
        board="inbox",
        priority="high",
        binder="Documentation",
    )

    assert res["ok"] is True
    assert "task_id" in res
    assert Path(res["path"]).exists()

    task_content = Path(res["path"]).read_text(encoding="utf-8")
    assert "Please update the mesh transport docs" in task_content

    # Message should now have task_id set
    msgs = store.get_messages(channel="#general")
    assert msgs[0]["task_id"] == res["task_id"]

    store.close()


@pytest.fixture
async def bitchat_api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated client for BitChat REST & WebSocket testing (K15-gated).

    The identity gate is monkeypatched at the ``get_full_identity`` seam
    (both ``connections_api.profile`` and the K09 capability read go through
    it); tests needing another identity re-patch the same seam.
    """
    db_file = tmp_path / "pods" / "bitchat.db"
    vault_root = tmp_path / "Vault"
    store = BitChatStore(db_path=db_file)

    import app.api.bitchat_api as api_mod
    monkeypatch.setattr(api_mod, "get_bitchat_store", lambda: store)
    monkeypatch.setattr(settings, "vault_root", vault_root)
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    # connections_api bound get_full_identity by-name at import, so patch both
    # seams (identity module + the connections_api reference it imported).
    monkeypatch.setattr(
        "app.services.identity.get_full_identity", lambda: _identity()
    )
    monkeypatch.setattr(
        "app.api.connections_api.get_full_identity", lambda: _identity()
    )

    app = web.Application()
    register_bitchat_routes(app)
    async with TestClient(TestServer(app)) as client:
        client._vault_root = vault_root  # type: ignore[attr-defined]
        yield client
    store.close()


@pytest.mark.asyncio
async def test_bitchat_api_rest_flow(bitchat_api_client):
    """Test message sending, listing, saving to binder, and converting to task via REST."""
    # Send message
    send_resp = await bitchat_api_client.post("/api/network/bitchat/send", json={
        "sender_name": "TestSender",
        "content": "Automated API check message",
        "channel": "#lab",
    })
    assert send_resp.status == 200
    msg_data = await send_resp.json()
    assert msg_data["status"] == "ok"
    # K15 S2: sender identity is server-derived from the active profile,
    # never the client-claimed "TestSender".
    assert msg_data["message"]["sender_name"] == "Alice"
    assert msg_data["message"]["profile_id"] == "alice"
    msg_id = msg_data["message"]["msg_id"]

    # List messages
    list_resp = await bitchat_api_client.get("/api/network/bitchat/messages?channel=%23lab")
    assert list_resp.status == 200
    list_data = await list_resp.json()
    assert len(list_data["messages"]) == 1
    assert list_data["messages"][0]["msg_id"] == msg_id

    # Save to Binder
    binder_resp = await bitchat_api_client.post("/api/network/bitchat/save-to-binder", json={
        "msg_ids": [msg_id],
        "title": "API Check Session",
    })
    assert binder_resp.status == 200
    binder_data = await binder_resp.json()
    assert binder_data["ok"] is True
    assert binder_data["saved_count"] == 1

    # Convert to Task
    task_resp = await bitchat_api_client.post("/api/network/bitchat/convert-to-task", json={
        "msg_id": msg_id,
        "board": "inbox",
        "priority": "low",
        "binder": "LabNotes",
    })
    assert task_resp.status == 200
    task_data = await task_resp.json()
    assert task_data["ok"] is True
    assert "task_id" in task_data


@pytest.mark.asyncio
async def test_bitchat_websocket_handshake(bitchat_api_client):
    """Test connecting to BitChat WebSocket conduit and exchanging ping/pong."""
    ws = await bitchat_api_client.ws_connect("/api/network/bitchat/ws")

    # Handshake is first message (no beacon is sent by connecting — K15 S1)
    msg = await ws.receive_json()
    assert msg["type"] == "handshake"
    assert "peer_id" in msg
    assert msg["profile_id"] == "alice"

    # Ping / Pong
    await ws.send_json({"type": "ping"})
    pong = await ws.receive_json()
    assert pong["type"] == "pong"

    # Send chat message over WebSocket
    await ws.send_json({
        "type": "chat_message",
        "channel": "#ws-test",
        "sender_name": "WSTester",
        "content": "Hello over WS!",
    })
    broadcast = await ws.receive_json()
    assert broadcast["type"] == "chat_message"
    assert broadcast["message"]["content"] == "Hello over WS!"
    # K15 S2: WS sender is the gated profile, not the claimed "WSTester".
    assert broadcast["message"]["sender_name"] == "Alice"
    assert broadcast["message"]["profile_id"] == "alice"

    await ws.close()


@pytest.mark.asyncio
async def test_bitchat_gate_unauthenticated_and_guest(bitchat_api_client, monkeypatch: pytest.MonkeyPatch):
    """K15 S2: unauthenticated → 401; authenticated guest role → 403."""
    _set_identity(monkeypatch, _identity(authenticated=False, profile_id=""))
    resp = await bitchat_api_client.get("/api/network/bitchat/messages?channel=%23general")
    assert resp.status == 401

    _set_identity(monkeypatch, _identity(profile_id="visitor", name="Visitor", role="guest"))
    resp = await bitchat_api_client.post("/api/network/bitchat/send", json={"content": "hi"})
    assert resp.status == 403


@pytest.mark.asyncio
async def test_bitchat_profile_isolation_and_spoofed_sender(bitchat_api_client, monkeypatch: pytest.MonkeyPatch):
    """K15 S2: a spoofed sender_name never lands; profile B cannot read A."""
    resp = await bitchat_api_client.post("/api/network/bitchat/send", json={
        "sender_name": "Mallory", "sender_peer_id": "peer_evil", "content": "hello from alice",
        "channel": "#lab",
    })
    assert resp.status == 200
    body = await resp.json()
    assert body["message"]["sender_name"] == "Alice"
    assert body["message"]["sender_peer_id"] != "peer_evil"

    _set_identity(monkeypatch, _identity(profile_id="bob", name="Bob"))
    listed = await (await bitchat_api_client.get("/api/network/bitchat/messages?channel=%23lab")).json()
    assert listed["messages"] == []
    # Bob cannot capture Alice's message into Binder evidence either.
    save = await bitchat_api_client.post("/api/network/bitchat/save-to-binder", json={
        "msg_ids": [body["message"]["msg_id"]], "title": "Stolen evidence",
    })
    assert save.status == 400


@pytest.mark.asyncio
async def test_bitchat_convert_mission_intake(bitchat_api_client, monkeypatch: pytest.MonkeyPatch):
    """K15 S3: valid mission passes through; cross-profile and binder-mismatch → 400."""
    from app.services.workflow_manager import WorkflowManager

    # Task files land under the real default tasker dir (settings-driven);
    # pin it into this test's tmp tree so feed dedupe cannot match a task
    # written by an earlier test in the same session.
    monkeypatch.setenv("UFLOW_TASKS_DIR", str(bitchat_api_client._vault_root / "flow" / "tasks"))
    sent = await (await bitchat_api_client.post("/api/network/bitchat/send", json={
        "content": "Write the mesh guide", "channel": "#lab",
    })).json()
    msg_id = sent["message"]["msg_id"]
    manager = WorkflowManager()
    mission = manager.create_mission("alice", "Mesh guide", binder="LabNotes")

    ok = await bitchat_api_client.post("/api/network/bitchat/convert-to-task", json={
        "msg_id": msg_id, "binder": "LabNotes", "mission": mission["id"],
    })
    assert ok.status == 200
    created = await ok.json()
    assert created["ok"] is True
    task_text = Path(created["path"]).read_text(encoding="utf-8")
    assert mission["id"] in task_text
    assert msg_id in task_text

    sent2 = await (await bitchat_api_client.post("/api/network/bitchat/send", json={
        "content": "Second action", "channel": "#lab",
    })).json()
    mismatch = await bitchat_api_client.post("/api/network/bitchat/convert-to-task", json={
        "msg_id": sent2["message"]["msg_id"], "binder": "OtherBinder", "mission": mission["id"],
    })
    assert mismatch.status == 400

    foreign = manager.create_mission("bob", "Bob's mission", binder="LabNotes")
    cross = await bitchat_api_client.post("/api/network/bitchat/convert-to-task", json={
        "msg_id": sent2["message"]["msg_id"], "binder": "LabNotes", "mission": foreign["id"],
    })
    assert cross.status == 400

    nomission = await bitchat_api_client.post("/api/network/bitchat/convert-to-task", json={
        "msg_id": sent2["message"]["msg_id"], "binder": "LabNotes",
    })
    assert (await nomission.json())["ok"] is True


def test_bitchat_evidence_frontmatter_and_no_silent_overwrite(tmp_path: Path):
    """K15 S4: evidence names msg/sender/profile; a repeat save never overwrites."""
    store = BitChatStore(db_path=tmp_path / "pods" / "bitchat.db")
    vault_root = tmp_path / "Vault"
    m1 = store.send_message(
        "Alice", "Decision one.", channel="#engineering",
        sender_peer_id="peer_alice", profile_id="alice",
    )
    m2 = store.send_message(
        "Alice", "Decision two.", channel="#engineering",
        sender_peer_id="peer_alice", profile_id="alice",
    )
    first = store.save_to_binder([m1["msg_id"]], "", title="Consensus", vault_root=vault_root, profile_id="alice")
    assert first["ok"] is True
    first_text = Path(first["path"]).read_text(encoding="utf-8")
    assert m1["msg_id"] in first_text
    assert "sender_name: 'Alice'" in first_text
    assert "sender_peer_id: 'peer_alice'" in first_text
    assert "profile: 'alice'" in first_text

    second = store.save_to_binder([m2["msg_id"]], "", title="Consensus", vault_root=vault_root, profile_id="alice")
    assert second["ok"] is True
    assert second["path"] != first["path"]
    assert Path(first["path"]).read_text(encoding="utf-8") == first_text
    assert "Decision two." in Path(second["path"]).read_text(encoding="utf-8")
    store.close()


@pytest.mark.asyncio
async def test_bitchat_two_ws_clients_exchange_and_disconnect_keeps_store(bitchat_api_client):
    """K15 S5 ceiling: same-server WS exchange; disconnect queues nothing,
    loses nothing already stored, and a handshake sends no beacon."""
    ws_a = await bitchat_api_client.ws_connect("/api/network/bitchat/ws")
    await ws_a.receive_json()  # handshake (not a beacon — no announce frame)
    ws_b = await bitchat_api_client.ws_connect("/api/network/bitchat/ws")
    await ws_b.receive_json()

    await ws_a.send_json({"type": "chat_message", "channel": "#ws-test", "content": "peer A says hi"})
    got_b = await ws_b.receive_json()
    assert got_b["message"]["content"] == "peer A says hi"
    got_a = await ws_a.receive_json()
    assert got_a["message"]["msg_id"] == got_b["message"]["msg_id"]
    await ws_a.close()
    await ws_b.close()

    listed = await (await bitchat_api_client.get("/api/network/bitchat/messages?channel=%23ws-test")).json()
    assert [m["content"] for m in listed["messages"]] == ["peer A says hi"]
