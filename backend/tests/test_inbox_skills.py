"""ac963 S2: inbox_validate / inbox_preview execution steps."""
from __future__ import annotations

import pytest

from app.core.execution_context import ExecutionContext
from app.services.inbox_store import InboxStore
from app.skills.builtin.inbox_preview import InboxPreview
from app.skills.builtin.inbox_validate import InboxValidate


def _ctx(owner="alice", role="developer"):
    return ExecutionContext(task_id="test", scope="developer", lane="workflow", metadata={"profile": owner, "role": role})


@pytest.fixture
def store(tmp_path, monkeypatch):
    from app.api import inbox_api
    s = InboxStore(root=tmp_path)
    monkeypatch.setattr(inbox_api, "_store", s)
    return s


@pytest.mark.asyncio
async def test_validate_preview_happy_path(store):
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# Title\n\nBody")
    validated = await InboxValidate().run(context=_ctx(), item=record["item_id"])
    assert validated["success"] is True
    assert validated["validated_ref"].startswith(f"validated:{record['item_id']}:")
    assert store.get_item("alice", record["item_id"])["status"] == "validated"
    preview = await InboxPreview().run(context=_ctx(), item=validated["validated_ref"])
    assert preview["success"] is True
    assert preview["preview_ref"]
    after = store.get_item("alice", record["item_id"])
    assert after["status"] == "preview_ready"
    assert "# Title" in store.read_preview(after)
    assert store.verify_checksum(after)  # original intact


@pytest.mark.asyncio
async def test_tampered_and_missing_items_refused(store):
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"orig")
    store.original_path(record).write_bytes(b"evil")
    tampered = await InboxValidate().run(context=_ctx(), item=record["item_id"])
    assert tampered["success"] is False and tampered["reason"] == "checksum_mismatch"
    assert store.get_item("alice", record["item_id"])["status"] == "failed"
    missing = await InboxValidate().run(context=_ctx(), item="inb-0000000000000000")
    assert missing["success"] is False and missing["reason"] == "item_not_found"


@pytest.mark.asyncio
async def test_preview_replay_is_one_write(store):
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# T")
    validated = await InboxValidate().run(context=_ctx(), item=record["item_id"])
    first = await InboxPreview().run(context=_ctx(), item=validated["validated_ref"])
    second = await InboxPreview().run(context=_ctx(), item=validated["validated_ref"])
    assert first["success"] and second["success"]
    assert second["preview_ref"] == first["preview_ref"]
    assert store.get_item("alice", record["item_id"])["preview_writes"] == 1


@pytest.mark.asyncio
async def test_preview_without_validate_refused(store):
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# T")
    result = await InboxPreview().run(context=_ctx(), item=record["item_id"])
    assert result["success"] is False and result["reason"] == "not_validated"


@pytest.mark.asyncio
async def test_guest_and_cross_profile_refused(store):
    record = store.add_item("alice", file_name="doc.md", content_bytes=b"# T")
    guest = await InboxValidate().run(context=_ctx(owner="alice", role="guest"), item=record["item_id"])
    assert guest["success"] is False
    other = await InboxPreview().run(context=_ctx(owner="bob"), item=record["item_id"])
    assert other["success"] is False and other["reason"] == "item_not_found"
    cross = await InboxValidate().run(context=_ctx(owner="bob"), item=record["item_id"])
    assert cross["success"] is False and cross["reason"] == "item_not_found"
