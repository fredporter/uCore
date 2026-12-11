"""uFlow route registration.

Wave A ownership is externalized to this package, while handlers still
reuse the existing uCore workflow endpoints during extraction.
"""

from __future__ import annotations

import logging

log = logging.getLogger("uflow.routes")


def register_routes(app) -> None:
    """Register workflow routes expected by uCore."""
    from app.api.tasker_api import handle_workflow_tasks, register_tasker_routes

    from .context_routes import handle_task_context
    from .delegate_routes import handle_task_delegate
    from .evidence_routes import handle_evidence_summary, handle_task_evidence
    from .workflow_api import (
        handle_board_health,
        handle_cancel_run,
        handle_compile_recipe,
        handle_create_workflow,
        handle_get_task,
        handle_list_workflows,
        handle_resume_run,
        handle_run_workflow,
        handle_update_task,
        handle_user_missions,
        handle_workflow_logs,
        handle_workflow_runs,
    )

    app.router.add_get("/api/workflow/missions", handle_user_missions)
    app.router.add_post("/api/workflow/missions", handle_user_missions)
    app.router.add_patch("/api/workflow/missions/{mission_id}", handle_user_missions)
    app.router.add_get("/api/workflows", handle_list_workflows)
    app.router.add_get("/api/workflows/runs", handle_workflow_runs)
    app.router.add_post(
        "/api/workflows/runs/{run_id}/cancel", handle_cancel_run
    )
    app.router.add_post(
        "/api/workflows/runs/{run_id}/resume", handle_resume_run
    )
    app.router.add_post("/api/workflows/recipes/compile", handle_compile_recipe)
    app.router.add_post("/api/workflows", handle_create_workflow)
    app.router.add_post("/api/workflows/{workflow_id}/run", handle_run_workflow)
    app.router.add_get("/api/workflows/{workflow_id}/logs", handle_workflow_logs)
    app.router.add_get("/api/workflows/task/{task_id}", handle_get_task)
    app.router.add_put("/api/workflows/task/{task_id}", handle_update_task)
    app.router.add_get("/api/workflows/board/{board_id}/health", handle_board_health)

    register_tasker_routes(app)
    app.router.add_get("/api/workflow/tasks", handle_workflow_tasks)
    # Evidence is read-only and task-scoped: the summary serves the collapsed
    # rail in one bounded request instead of one file read per card.
    app.router.add_get(
        "/api/workflow/tasks/evidence-summary", handle_evidence_summary
    )
    app.router.add_get(
        "/api/workflow/tasks/{task_id}/evidence", handle_task_evidence
    )
    app.router.add_get(
        "/api/workflow/tasks/{task_id}/context", handle_task_context
    )
    app.router.add_post(
        "/api/workflow/tasks/{task_id}/delegate", handle_task_delegate
    )
    log.info("uFlow routes registered")
