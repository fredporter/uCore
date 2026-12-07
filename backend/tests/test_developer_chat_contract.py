from __future__ import annotations

import json

import pytest
from aiohttp.test_utils import make_mocked_request

from app.api import developer_api


@pytest.fixture
def archived_conversations(monkeypatch, tmp_path):
    path = tmp_path / "developer-conversations.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "first",
                    "title": "First conversation",
                    "repository": "uCore",
                    "status": "completed",
                    "messages": [{"role": "user", "content": "Review this file"}],
                },
                {
                    "id": "second",
                    "title": "Interrupted conversation",
                    "repository": "uCore",
                    "status": "running",
                    "messages": [],
                },
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(developer_api.settings, "data_dir", tmp_path)
    return path


@pytest.mark.asyncio
async def test_archived_conversations_are_available_read_only(archived_conversations):
    request = make_mocked_request("GET", "/api/developer/conversations")
    payload = json.loads(
        (await developer_api.handle_list_developer_conversations(request)).text
    )

    assert payload["read_only"] is True
    assert [item["id"] for item in payload["conversations"]] == ["second", "first"]
    assert payload["conversations"][0]["status"] == "interrupted"

    detail_request = make_mocked_request(
        "GET", "/api/developer/conversations/first", match_info={"conversation_id": "first"}
    )
    detail = json.loads(
        (await developer_api.handle_get_developer_conversation(detail_request)).text
    )
    assert detail["messages"] == [{"role": "user", "content": "Review this file"}]
    assert detail["readOnly"] is True


@pytest.mark.asyncio
async def test_missing_or_invalid_archive_fails_closed(archived_conversations):
    missing_request = make_mocked_request(
        "GET", "/api/developer/conversations/missing", match_info={"conversation_id": "missing"}
    )
    assert (
        await developer_api.handle_get_developer_conversation(missing_request)
    ).status == 404

    archived_conversations.write_text("{", encoding="utf-8")
    list_request = make_mocked_request("GET", "/api/developer/conversations")
    payload = json.loads(
        (await developer_api.handle_list_developer_conversations(list_request)).text
    )
    assert payload == {"conversations": [], "count": 0, "read_only": True}
