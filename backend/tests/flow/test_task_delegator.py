"""Task delegation: fail-closed capabilities, one run in flight, full trail."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from app.flow import task_delegator
from app.flow.task_delegator import (
    MAX_INSTRUCTION,
    DelegationError,
    DelegationRefused,
    delegate,
    run_lock,
)
from app.flow.task_evidence import read


@pytest.fixture(autouse=True)
def evidence_root(monkeypatch, tmp_path: Path) -> Path:
    root = tmp_path / "evidence"
    monkeypatch.setenv("UFLOW_EVIDENCE_DIR", str(root))
    task_delegator._RUNS.clear()
    return root


BUNDLE: dict[str, Any] = {
    "task": {
        "id": "rota-task",
        "title": "Draft a watering rota",
        "description": "Who waters which bed.",
    },
    "mission": {"id": "garden", "title": "Garden"},
    "binder": None,
    "notes": [{"rel_path": "Vault/beds.md", "snippet": "Bed one is dry.", "title": "beds"}],
    "provenance": [{"query": "Garden", "hits": ["Vault/beds.md"]}],
    "retrieval": "lexical-markdown",
    "truncated": False,
    "characters": 18,
}


class FakeRouter:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def route_task(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        return {
            "routing": {
                "provider": "ollama",
                "model": "llama3",
                "estimated_cost": 0.0,
            }
        }


async def fake_chat(messages, provider, model, timeout):
    return {"content": "A draft rota: Monday, Ana; Thursday, Sam."}


def ready(monkeypatch) -> None:
    async def preflight(capabilities):
        return {
            name: {"capability": name, "ready": True, "status": 200}
            for name in capabilities
        }

    monkeypatch.setattr(task_delegator, "preflight_capabilities", preflight)


def _delegate(**kwargs):
    return delegate(
        kwargs.pop("task_id", "rota-task"),
        kwargs.pop("instruction", "Draft the rota"),
        context_loader=kwargs.pop("context_loader", lambda task_id: dict(BUNDLE)),
        router=kwargs.pop("router", FakeRouter()),
        chat=kwargs.pop("chat", fake_chat),
        **kwargs,
    )


def test_capability_refusal_is_fail_closed_and_recorded(monkeypatch):
    async def preflight(capabilities):
        return {
            name: {
                "capability": name,
                "ready": False,
                "status": 412,
                "error": "No capability requirements found",
                "repair": [{"action": "Add capability entry"}],
            }
            for name in capabilities
        }

    monkeypatch.setattr(task_delegator, "preflight_capabilities", preflight)
    router = FakeRouter()

    with pytest.raises(DelegationRefused) as refusal:
        asyncio.run(_delegate(capabilities=["google.calendar.propose"], router=router))

    assert "google.calendar.propose" in refusal.value.gaps
    assert router.calls == []
    kinds = [record["kind"] for record in read("rota-task")]
    assert kinds == ["user", "run"]
    assert "Refused" in read("rota-task")[1]["title"]
    assert "google.calendar.propose" in read("rota-task")[1]["detail"]


def test_happy_path_records_dispatch_and_synthesis(monkeypatch):
    ready(monkeypatch)
    router = FakeRouter()

    result = asyncio.run(_delegate(router=router))

    assert result["content"].startswith("A draft rota")
    assert result["refs"] == ["Vault/beds.md"]
    assert router.calls and router.calls[0]["task_id"] == "rota-task"
    records = read("rota-task")
    assert [record["kind"] for record in records] == ["user", "delegator", "synthesis"]
    assert records[2]["model"] == "llama3"
    assert records[2]["refs"] == ["Vault/beds.md"]
    assert records[2]["capabilities"] == ["knowledge.search"]


def test_provider_failure_is_recorded_before_raising(monkeypatch):
    ready(monkeypatch)

    async def boom(messages, provider, model, timeout):
        raise TimeoutError("model timed out")

    with pytest.raises(DelegationError):
        asyncio.run(_delegate(chat=boom))

    records = read("rota-task")
    assert records[-1]["kind"] == "run"
    assert "TimeoutError" in records[-1]["title"]


def test_provider_error_payload_is_treated_as_failure(monkeypatch):
    ready(monkeypatch)

    async def erroring(messages, provider, model, timeout):
        return {"error": "no local model"}

    with pytest.raises(DelegationError):
        asyncio.run(_delegate(chat=erroring))
    assert "no local model" in read("rota-task")[-1]["detail"]


def test_empty_draft_is_a_failure_not_a_synthesis(monkeypatch):
    ready(monkeypatch)

    async def empty(messages, provider, model, timeout):
        return {"content": "   "}

    with pytest.raises(DelegationError):
        asyncio.run(_delegate(chat=empty))
    assert read("rota-task")[-1]["title"] == "Run failed: empty draft"


def test_instruction_is_validated(monkeypatch):
    ready(monkeypatch)
    with pytest.raises(ValueError):
        asyncio.run(_delegate(instruction=""))
    with pytest.raises(ValueError):
        asyncio.run(_delegate(instruction="x" * (MAX_INSTRUCTION + 1)))


def test_capability_list_must_not_be_empty(monkeypatch):
    ready(monkeypatch)
    with pytest.raises(ValueError):
        asyncio.run(_delegate(capabilities=["   "]))


def test_second_run_is_refused_while_one_is_in_flight(monkeypatch):
    ready(monkeypatch)

    async def scenario():
        lock = run_lock("rota-task")
        async with lock:
            with pytest.raises(DelegationRefused):
                await _delegate()

    asyncio.run(scenario())
    assert "already in flight" in read("rota-task")[-1]["title"]


def test_lock_is_released_after_a_successful_run(monkeypatch):
    ready(monkeypatch)

    async def scenario():
        await _delegate()
        assert run_lock("rota-task").locked() is False
        await _delegate()

    asyncio.run(scenario())
    assert len([item for item in read("rota-task") if item["kind"] == "synthesis"]) == 2
