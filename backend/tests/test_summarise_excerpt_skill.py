from unittest.mock import AsyncMock

import pytest

from app.core.execution_context import ExecutionContext
from app.skills.builtin import summarise_excerpt
from app.skills.registry import run_skill_by_id


@pytest.mark.asyncio
async def test_summarise_excerpt_uses_profile_model_and_returns_review_proposal(monkeypatch):
    generate = AsyncMock(return_value={"content": "The review was agreed.", "model": "chosen:4b"})
    monkeypatch.setattr(summarise_excerpt.local_assistant, "summarise_excerpt", generate)
    monkeypatch.setattr(
        summarise_excerpt.assistant_profile, "preferences", lambda owner: {"model": "chosen:4b"}
    )
    context = ExecutionContext(
        task_id="workflow-test",
        metadata={"profile": "test-owner", "role": "user"},
    )

    result = await run_skill_by_id("summarise_excerpt", context=context, excerpt="Agreed to review.")
    assert result == {
        "success": True,
        "status": "review_pending",
        "provider": "ollama",
        "content": "The review was agreed.",
        "model": "chosen:4b",
    }
    generate.assert_awaited_once_with("Agreed to review.", "chosen:4b")


@pytest.mark.asyncio
@pytest.mark.parametrize(("role", "network"), [("guest", "local_only"), ("user", "offline")])
async def test_summarise_excerpt_denies_unpermitted_model_use(monkeypatch, role, network):
    generate = AsyncMock()
    monkeypatch.setattr(summarise_excerpt.local_assistant, "summarise_excerpt", generate)
    context = ExecutionContext(
        task_id="workflow-test",
        network_policy=network,
        metadata={"profile": "test-owner", "role": role},
    )

    result = await run_skill_by_id("summarise_excerpt", context=context, excerpt="Example.")
    assert result["success"] is False
    generate.assert_not_awaited()
