from unittest.mock import AsyncMock, Mock

import pytest

from app.core.execution_context import ExecutionContext
from app.core.settings import settings
from app.services.workflow_manager import WorkflowManager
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


@pytest.mark.asyncio
async def test_pinned_summary_requires_active_owner_and_retains_citation(monkeypatch):
    citation = {"revision": "test-revision", "reference_id": "edition-source:1:demo"}
    read = Mock(return_value=("Pinned text", citation))
    generate = AsyncMock(return_value={"content": "Summary", "model": "chosen:4b"})
    monkeypatch.setattr(summarise_excerpt.reference_catalogue, "read_binder_source_excerpt", read)
    monkeypatch.setattr(summarise_excerpt.local_assistant, "summarise_excerpt", generate)
    monkeypatch.setattr(
        summarise_excerpt.assistant_profile, "preferences", lambda owner: {"model": "chosen:4b"}
    )
    active = {"active_profile_id": "another-profile", "active_profile": {"role": "owner"}}
    monkeypatch.setattr(summarise_excerpt.identity, "get_full_identity", lambda: active)
    context = ExecutionContext(
        task_id="workflow-test", metadata={"profile": "test-owner", "role": "owner"}
    )
    params = {"binder_id": "demo", "reference_id": citation["reference_id"]}

    denied = await run_skill_by_id("summarise_excerpt", context=context, **params)
    assert denied["success"] is False
    read.assert_not_called()
    generate.assert_not_awaited()

    active["active_profile_id"] = "test-owner"
    proposal = await run_skill_by_id("summarise_excerpt", context=context, **params)
    assert proposal["status"] == "review_pending"
    assert proposal["sources"] == [citation]
    generate.assert_awaited_once_with("Pinned text", "chosen:4b")

    latest = Mock(return_value=citation["reference_id"])
    monkeypatch.setattr(summarise_excerpt.reference_catalogue, "latest_binder_source_reference", latest)
    discovered = await run_skill_by_id(
        "summarise_excerpt", context=context, binder_id="demo", source_id="stable-source"
    )
    latest.assert_called_once_with("demo", "stable-source")
    assert discovered["sources"] == [citation]


@pytest.mark.asyncio
async def test_discovery_reuses_only_a_completed_revision_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    manager = WorkflowManager()
    owner, workflow_id = "pilot-owner", "wf-pilot"
    citation = {
        "binder_id": "demo", "revision": "rev-1", "payload_sha256": "digest",
        "reference_id": "edition-source:1:demo",
    }
    manager.create_workflow(workflow_id, "Pilot", [], owner=owner)
    monkeypatch.setattr(
        summarise_excerpt.identity, "get_full_identity",
        lambda: {"active_profile_id": owner, "active_profile": {"role": "owner"}},
    )
    monkeypatch.setattr(
        summarise_excerpt.assistant_profile, "preferences", lambda owner: {"model": "chosen:4b"}
    )
    monkeypatch.setattr(
        summarise_excerpt.reference_catalogue, "latest_binder_source_reference",
        lambda *args: citation["reference_id"],
    )
    monkeypatch.setattr(
        summarise_excerpt.reference_catalogue, "read_binder_source_excerpt",
        lambda *args: ("Pinned text", citation.copy()),
    )
    generate = AsyncMock(return_value={"content": "Summary", "model": "chosen:4b"})
    monkeypatch.setattr(summarise_excerpt.local_assistant, "summarise_excerpt", generate)
    context = ExecutionContext(task_id="pilot", metadata={
        "profile": owner, "role": "owner", "workflow_id": workflow_id, "step_index": 1,
    })
    proposal = await run_skill_by_id("summarise_excerpt", context=context, binder_id="demo")
    assert proposal["status"] == "review_pending"
    for status in ("failed", "completed"):
        manager.save_run(
            run_id=f"pilot-{status}", workflow_id=workflow_id, workflow_name="Pilot",
            started_at="t0", finished_at="t1", owner=owner, status=status,
            steps=[{"index": 1, "skill_id": "summarise_excerpt", "result": proposal}],
        )
        retry = await run_skill_by_id("summarise_excerpt", context=context, binder_id="demo")
        assert retry["status"] == ("review_pending" if status == "failed" else "unchanged")
    assert generate.await_count == 2
    citation["revision"] = "rev-2"
    assert (await run_skill_by_id("summarise_excerpt", context=context, binder_id="demo"))[
        "status"
    ] == "review_pending"


@pytest.mark.asyncio
async def test_apple_summary_is_explicit_and_uses_no_network_provider(monkeypatch):
    apple = AsyncMock(return_value={"content": "Summary", "model": "apple-system-on-device"})
    ollama = AsyncMock()
    monkeypatch.setattr(summarise_excerpt.apple_summary, "summarise_excerpt", apple)
    monkeypatch.setattr(summarise_excerpt.local_assistant, "summarise_excerpt", ollama)
    monkeypatch.setattr(
        summarise_excerpt.identity, "get_full_identity",
        lambda: {"active_profile_id": "owner", "active_profile": {"role": "owner"}},
    )
    context = ExecutionContext(
        task_id="pilot", network_policy="offline", provider_eligibility=["apple_on_device"],
        metadata={"profile": "owner", "role": "owner"},
    )
    result = await run_skill_by_id(
        "summarise_excerpt", context=context, excerpt="Example.", provider="apple_on_device"
    )
    assert result["status"] == "review_pending"
    assert result["provider"] == "apple_on_device"
    apple.assert_awaited_once_with("Example.")
    ollama.assert_not_awaited()
