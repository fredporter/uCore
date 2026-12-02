"""Deterministic, bounded context bundles for a single uFlow task.

Retrieval is lexical Markdown search from uKnowledge. The bundle records every
query it ran, so the task thread can show its receipts instead of implying a
semantic understanding this code does not have.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("uflow.context")

MAX_QUERIES = 3
MAX_RESULTS_PER_QUERY = 3
MAX_SNIPPET_CHARS = 400
MAX_TOTAL_CHARS = 8000
MAX_BRIEF_CHARS = 1200
RETRIEVAL = "lexical-markdown"


def _queries(task: dict[str, Any], mission_title: str) -> list[str]:
    candidates: list[str] = [mission_title, str(task.get("title") or "")]
    tags = task.get("tags") or []
    if isinstance(tags, str):
        tags = [item.strip() for item in tags.split(",")]
    candidates.extend(str(tag) for tag in list(tags)[:2])

    queries: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        text = " ".join(str(candidate or "").split())[:120]
        if text and text.lower() not in seen:
            seen.add(text.lower())
            queries.append(text)
        if len(queries) >= MAX_QUERIES:
            break
    return queries


def _snippet(row: dict[str, Any]) -> str:
    text = " ".join(str(row.get("snippet") or row.get("content") or "").split())
    return text[:MAX_SNIPPET_CHARS]


def _search(query: str, workspace_id: str | None, limit: int) -> list[dict[str, Any]]:
    try:
        from app.knowledge.library import search
    except Exception:  # knowledge bridge is optional at runtime
        log.warning("Knowledge search unavailable", exc_info=True)
        return []
    try:
        return list(search(query, workspace_id, limit))
    except Exception:
        log.warning("Knowledge search failed for %r", query, exc_info=True)
        return []


def resolve_mission(task: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve the task's mission row, accepting an id or a title reference."""
    key = str(task.get("mission") or "").strip()
    if not key:
        return None
    try:
        from app.services.identity import get_full_identity
        from app.services.workflow_manager import WorkflowManager

        owner = get_full_identity().get("active_profile_id") or "default"
        for mission in WorkflowManager().list_missions(owner):
            if key in {str(mission.get("id")), str(mission.get("title"))}:
                return {
                    "id": mission.get("id"),
                    "title": mission.get("title"),
                    "status": mission.get("status"),
                }
    except Exception:
        log.debug("Mission lookup unavailable", exc_info=True)
    # Seed tasks reference a mission by title before the mission row exists.
    return {"id": key, "title": key, "status": ""}


def resolve_binder(task: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve the task's binder and its brief, when one is linked."""
    binder_id = str(task.get("binder") or "").strip()
    if not binder_id:
        return None
    try:
        from app.flow import binder_engine

        record = binder_engine.get_binder(binder_id)
    except Exception:
        log.debug("Binder %r unavailable", binder_id, exc_info=True)
        return None
    metadata = record.get("metadata") or {}
    return {
        "id": binder_id,
        "title": metadata.get("title") or binder_id,
        "brief": record.get("brief") or "",
    }


def build_context(
    task: dict[str, Any],
    *,
    mission: dict[str, Any] | None = None,
    binder: dict[str, Any] | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Assemble a bounded context bundle for one task. Never raises."""
    mission_title = str((mission or {}).get("title") or "")
    queries = _queries(task, mission_title)

    notes: list[dict[str, Any]] = []
    provenance: list[dict[str, Any]] = []
    seen: set[str] = set()
    total = 0
    truncated = False

    for query in queries:
        hits: list[str] = []
        for row in _search(query, workspace_id, MAX_RESULTS_PER_QUERY):
            rel_path = str(row.get("rel_path") or "").strip()
            if not rel_path or rel_path in seen:
                continue
            snippet = _snippet(row)
            if total + len(snippet) > MAX_TOTAL_CHARS:
                truncated = True
                continue
            seen.add(rel_path)
            total += len(snippet)
            notes.append(
                {
                    "title": str(row.get("title") or rel_path),
                    "rel_path": rel_path,
                    "snippet": snippet,
                    "score": row.get("score", 0),
                    "workspace_id": row.get("workspace_id", ""),
                }
            )
            hits.append(rel_path)
        provenance.append({"query": query, "hits": hits})

    brief = str((binder or {}).get("brief") or "").strip()
    if len(brief) > MAX_BRIEF_CHARS:
        brief = brief[:MAX_BRIEF_CHARS].rstrip() + "…"
        truncated = True

    return {
        "task": {
            "id": str(task.get("id") or ""),
            "title": str(task.get("title") or ""),
            "status": str(task.get("status") or "todo"),
            "priority": str(task.get("priority") or "medium"),
            "board": str(task.get("board") or ""),
            "description": str(task.get("description") or "")[:MAX_BRIEF_CHARS],
            "tags": list(task.get("tags") or []),
        },
        "mission": mission,
        "binder": (
            {"id": binder.get("id"), "title": binder.get("title"), "brief": brief}
            if binder
            else None
        ),
        "notes": notes,
        "provenance": provenance,
        "retrieval": RETRIEVAL,
        "truncated": truncated,
        "characters": total,
    }
