"""Link a vault feed item to a uFlow Markdown task.

The task is the durable plan (what, where, when, which accounts); the vault
manifest written at schedule time is the receipt. Evidence records join the
two with the Cronova run id so an operator can trace task -> snack -> draft
-> deliveries without guessing.
"""

from __future__ import annotations

from typing import Any

from app.flow.task_store import render_task_markdown


def render_social_task(
    *,
    title: str,
    workspace: str,
    feed_id: str,
    run_at: str,
    connection_ids: list[str],
    task_id: str = "",
) -> str:
    """Render the Markdown task that schedules one feed item via CogSend."""
    body = "\n".join(
        [
            f"Publish feed item `{feed_id}` from workspace `{workspace}`.",
            "",
            f"- scheduled for: {run_at}",
            f"- accounts: {', '.join(connection_ids) or 'none selected'}",
            "- flow: vault feed item -> cogsend.schedule snack -> CogSend draft -> delivery",
            "- receipt: manifests/ record + uFlow evidence (kind=run)",
            "",
            "Do not publish directly from the task; scheduling hands off to CogSend.",
        ]
    )
    return render_task_markdown(
        title=title,
        source="usocial",
        source_id=feed_id,
        status="todo",
        body=body,
        metadata={
            "id": task_id or None,
            "tags": ["social", workspace],
            "due": run_at,
            "workspace": workspace,
            "feed_id": feed_id,
            "run_at": run_at,
            "connection_ids": ", ".join(connection_ids),
            "capability": "social.schedule",
        },
    )


def schedule_payload(
    *,
    workspace: str,
    feed_id: str,
    run_at: str,
    connection_ids: list[str],
    task_id: str = "",
    cronova_run: str = "",
) -> dict[str, Any]:
    """The snack/action payload for one scheduled feed item."""
    return {
        "workspace": workspace,
        "feed_id": feed_id,
        "run_at": run_at,
        "connection_ids": connection_ids,
        "task_id": task_id,
        "cronova_run": cronova_run,
    }
