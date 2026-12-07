"""Tests for specialized agent workflow planning."""
from __future__ import annotations

from app.services.agent_specialization import SpecializedAgentRegistry


def test_surface_ownership_workflow_uses_non_execution_review_agents():
    registry = SpecializedAgentRegistry()

    workflow = registry.plan_workflow(
        task_type="surface-restructure",
        complexity="high",
        task_summary=(
            "Define the Developer, Server, and System Tools "
            "ownership taxonomy"
        ),
    )

    assert workflow["workflow_id"] == "surface-ownership-refactor"
    assert [stage["agent"]["id"] for stage in workflow["stages"]] == [
        "architect",
        "reviewer",
    ]
    assert workflow["active_stage"]["agent"]["id"] == "architect"
    assert set(workflow["ownership_model"].keys()) == {
        "developer",
        "server",
        "system-tools",
    }


def test_surface_ownership_workflow_does_not_initialize_dev_stage():
    registry = SpecializedAgentRegistry()

    workflow = registry.plan_workflow(
        task_type="surface-taxonomy",
        complexity="medium",
        task_summary="Implement the approved taxonomy",
        requested_stage="external-development",
    )

    assert workflow["active_stage_index"] == 0
    assert workflow["active_stage"]["agent"]["id"] == "architect"


def test_implementation_task_has_no_implicit_development_agent():
    registry = SpecializedAgentRegistry()

    assert "dev" not in registry.agents
    assert not any(agent_id == "dev" for agent_id in registry.routing_map.values())

    try:
        registry.plan_workflow(
            task_type="implement",
            complexity="medium",
            task_summary="Build a small endpoint",
        )
    except RuntimeError as exc:
        assert "explicitly configured" in str(exc)
    else:
        raise AssertionError("Implementation unexpectedly initialized an agent")
