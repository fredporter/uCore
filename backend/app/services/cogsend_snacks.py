"""CogSend Snackbar snacks — queued tasks that drive the uSocial actions.

The Snackbar queue is a spool, not an executor: a snack records intent
(workspace, feed item, run time, accounts) and delivery executes the matching
loopback uCore action in ``wrangler_api``. The CogSend API key is read from
the secret store inside that action; snacks never carry credentials.
"""

from __future__ import annotations

import asyncio
import json
import urllib.request
from typing import Any

from app.core.settings import settings
from app.models.snack import Snack, SnackPriority, SnackType
from app.services.snackbar_orchestrator import SnackbarOrchestrator

SCHEDULE_SNACK = "cogsend.schedule"
SYNC_SNACK = "cogsend.sync"
_ACTIONS = {SCHEDULE_SNACK: "feed-schedule", SYNC_SNACK: "sync"}


def queue_cogsend_snack(
    orchestrator: SnackbarOrchestrator,
    kind: str,
    *,
    workspace: str,
    feed_id: str = "",
    run_at: str = "",
    connection_ids: list[str] | None = None,
    task_id: str = "",
    cronova_run: str = "",
    priority: SnackPriority = SnackPriority.NORMAL,
) -> Snack:
    """Queue a CogSend task snack; returns the queued snack."""
    if kind not in _ACTIONS:
        raise ValueError(f"Unknown CogSend snack: {kind}")
    if not workspace:
        raise ValueError("workspace is required")
    if kind == SCHEDULE_SNACK and (not feed_id or not run_at or not connection_ids):
        raise ValueError("feed_id, run_at and connection_ids are required to schedule")
    return orchestrator.queue_snack(
        type=SnackType.TASK,
        content={
            "snack": kind,
            "action": _ACTIONS[kind],
            "workspace": workspace,
            "feed_id": feed_id,
            "run_at": run_at,
            "connection_ids": connection_ids or [],
            "task_id": task_id,
            "cronova_run": cronova_run,
        },
        priority=priority,
        source="cogsend",
        target=workspace,
    )


def _post_action(workspace: str, action: str, body: dict[str, Any]) -> dict[str, Any]:
    url = (
        f"http://127.0.0.1:{settings.port}"
        f"/api/system/social/workspaces/{workspace}/{action}"
    )
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310 - loopback only
        return json.loads(response.read().decode("utf-8"))


def execute_cogsend_snack(snack: Snack) -> dict[str, Any]:
    """Execute one queued CogSend snack via its loopback workspace action."""
    content = snack.content or {}
    kind = str(content.get("snack") or "")
    action = _ACTIONS.get(kind)
    if action is None:
        raise ValueError(f"Not a CogSend snack: {kind or snack.id}")
    workspace = str(content.get("workspace") or "")
    if not workspace:
        raise ValueError("CogSend snack is missing its workspace")
    body = {
        "feed_id": content.get("feed_id", ""),
        "run_at": content.get("run_at", ""),
        "connection_ids": content.get("connection_ids", []),
        "task_id": content.get("task_id", ""),
        "cronova_run": content.get("cronova_run", ""),
    }
    return _post_action(workspace, action, body)


async def deliver_cogsend_snack(
    orchestrator: SnackbarOrchestrator, snack_id: str
) -> Snack | None:
    """Deliver a queued CogSend snack: execute it, then mark the outcome."""
    snack = next((row for row in orchestrator.get_queue() if row.id == snack_id), None)
    if snack is None:
        return None
    try:
        result = await asyncio.to_thread(execute_cogsend_snack, snack)
    except Exception:
        orchestrator.fail_snack(snack_id)
        raise
    snack.content = {**snack.content, "result": result}
    delivered = orchestrator.deliver_snack(snack_id)
    return delivered or snack
