"""Feed activity store for the Activity Pod (SQLite).

Provides four internal operations:
  - feed_ingest_activity: insert an activity event into user_activity
  - feed_query: query activities by source, timeframe, importance
  - feed_suggest_binders: AI-driven binder suggestions from activity clusters
  - feed_link_task: link a .tasker task to a feed activity

The Activity Pod is stored at ``$UDOS_HOME/pods/activity.db`` and initialized
from backend/schemas/activity.schema.sql on first access.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

from app.core.settings import settings

log = logging.getLogger("ucore.services.feed_store")

DEFAULT_POD_PATH = settings.udos_home / "pods" / "activity.db"
HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE.parents[1] / "schemas" / "activity.schema.sql"


class FeedServer:
    """Store for Feed Activity Pod ingestion, query, suggestion, and linking."""

    def __init__(self, pod_path: str | None = None):
        self._pod_path = Path(pod_path or DEFAULT_POD_PATH).expanduser()
        self._pod_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._pod_path))
        self._conn.row_factory = sqlite3.Row
        self._ensure_schema()

    # ── lifecycle ─────────────────────────────────────────────────

    def _ensure_schema(self) -> None:
        """Run schema DDL if tables don't already exist."""
        if SCHEMA_PATH.exists():
            ddl = SCHEMA_PATH.read_text(encoding="utf-8")
            self._conn.executescript(ddl)
            columns = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(user_activity)").fetchall()
            }
            if "external_id" not in columns:
                self._conn.execute("ALTER TABLE user_activity ADD COLUMN external_id TEXT")
            runtime_columns = {
                row["name"] for row in self._conn.execute(
                    "PRAGMA table_info(source_sync_runtime)"
                ).fetchall()
            }
            if "automation_authorized" not in runtime_columns:
                self._conn.execute(
                    "ALTER TABLE source_sync_runtime ADD COLUMN automation_authorized BOOLEAN NOT NULL DEFAULT 0"
                )
            self._conn.execute(
                """CREATE UNIQUE INDEX IF NOT EXISTS idx_activity_external
                   ON user_activity(source, external_id)
                   WHERE external_id IS NOT NULL AND external_id != ''"""
            )
            self._conn.commit()
            log.debug("Feed schema ensured via %s", SCHEMA_PATH)
        else:
            log.warning("Feed schema file not found: %s", SCHEMA_PATH)

    def close(self) -> None:
        self._conn.close()

    @property
    def pod_path(self) -> Path:
        return self._pod_path

    # ── Activity ingestion ────────────────────────────────────────

    async def ingest_activity(
        self,
        source: str,
        type: str,
        title: str = "",
        content: str = "",
        url: str = "",
        contact_name: str = "",
        importance: float = 0.5,
        metadata: dict[str, Any] | None = None,
        external_id: str | None = None,
    ) -> dict[str, Any]:
        """Insert a user activity event into the Feed Pod."""
        cursor = self._conn.cursor()
        cursor.execute(
            """INSERT INTO user_activity
               (source, external_id, type, title, content, url, importance, metadata)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source, external_id) WHERE external_id IS NOT NULL AND external_id != ''
               DO UPDATE SET type=excluded.type, title=excluded.title,
                 content=excluded.content, url=excluded.url,
                 importance=excluded.importance, metadata=excluded.metadata""",
            (
                source,
                external_id,
                type,
                title,
                content,
                url,
                importance,
                json.dumps(metadata or {}),
            ),
        )
        self._conn.commit()
        if external_id:
            row = self._conn.execute(
                "SELECT id FROM user_activity WHERE source = ? AND external_id = ?",
                (source, external_id),
            ).fetchone()
            row_id = row["id"] if row else cursor.lastrowid
        else:
            row_id = cursor.lastrowid
        log.info(
            "Feed ingest: id=%s source=%s type=%s title=%.40s",
            row_id, source, type, title,
        )
        return {"id": row_id, "message": "Activity ingested"}

    # ── Activity query ────────────────────────────────────────────

    async def query_feed(
        self,
        source: str | None = None,
        since: str | None = None,
        limit: int = 50,
        importance_min: float = 0.0,
    ) -> list[dict[str, Any]]:
        """Query activities from the Feed Pod."""
        cursor = self._conn.cursor()
        query = "SELECT * FROM user_activity WHERE importance >= ?"
        params: list[Any] = [importance_min]

        if source:
            query += " AND source = ?"
            params.append(source)
        if since:
            query += " AND timestamp >= ?"
            params.append(since)

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def get_activity(self, activity_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM user_activity WHERE id = ?", (activity_id,)
        ).fetchone()
        return dict(row) if row else None

    def get_context(self) -> dict[str, Any]:
        row = self._conn.execute("SELECT * FROM workflow_context WHERE id = 1").fetchone()
        if not row:
            return {"id": 1, "metadata": {}, "updated_at": None}
        value = dict(row)
        value["metadata"] = json.loads(value.get("metadata") or "{}")
        return value

    def update_context(self, patch: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "active_project", "active_binder", "active_document",
            "active_research_item", "active_feed_item", "active_task",
        }
        current = self.get_context()
        values = {key: patch.get(key, current.get(key)) for key in allowed}
        metadata = patch.get("metadata", current.get("metadata") or {})
        self._conn.execute(
            """INSERT INTO workflow_context
               (id, active_project, active_binder, active_document,
                active_research_item, active_feed_item, active_task, metadata, updated_at)
               VALUES (1, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(id) DO UPDATE SET
                 active_project=excluded.active_project,
                 active_binder=excluded.active_binder,
                 active_document=excluded.active_document,
                 active_research_item=excluded.active_research_item,
                 active_feed_item=excluded.active_feed_item,
                 active_task=excluded.active_task,
                 metadata=excluded.metadata, updated_at=CURRENT_TIMESTAMP""",
            (*[values[key] for key in (
                "active_project", "active_binder", "active_document",
                "active_research_item", "active_feed_item", "active_task",
            )], json.dumps(metadata)),
        )
        self._conn.commit()
        return self.get_context()

    def upsert_rule_proposal(self, proposal: dict[str, Any]) -> dict[str, Any]:
        self._conn.execute(
            """INSERT INTO rule_proposals
               (rule_id, activity_id, action_type, action_payload, permission,
                confirmation_required, status)
               VALUES (?, ?, ?, ?, ?, ?, 'pending')
               ON CONFLICT(rule_id, activity_id, action_type) DO NOTHING""",
            (proposal["rule_id"], proposal["activity_id"], proposal["action"],
             json.dumps(proposal.get("payload") or {}), proposal.get("permission", "workflow.write"),
             int(proposal.get("confirmation_required", True))),
        )
        self._conn.commit()
        row = self._conn.execute(
            """SELECT * FROM rule_proposals WHERE rule_id=? AND activity_id=? AND action_type=?""",
            (proposal["rule_id"], proposal["activity_id"], proposal["action"]),
        ).fetchone()
        return self._decode_json_columns(dict(row), "action_payload", "result")

    def list_rule_proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM rule_proposals"
        params: tuple[Any, ...] = ()
        if status:
            query += " WHERE status = ?"
            params = (status,)
        query += " ORDER BY created_at DESC, id DESC"
        return [self._decode_json_columns(dict(row), "action_payload", "result")
                for row in self._conn.execute(query, params).fetchall()]

    def list_source_runtime(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._conn.execute(
            "SELECT * FROM source_sync_runtime ORDER BY source"
        ).fetchall()]

    def update_source_runtime(self, source: str, **patch: Any) -> dict[str, Any]:
        allowed = {"interval_seconds", "paused", "automation_authorized", "last_run", "next_run", "cursor",
                   "imported_count", "failure_count", "last_error"}
        unknown = set(patch) - allowed
        if unknown:
            raise ValueError(f"Unknown runtime fields: {', '.join(sorted(unknown))}")
        self._conn.execute(
            "INSERT INTO source_sync_runtime(source) VALUES (?) ON CONFLICT(source) DO NOTHING",
            (source,),
        )
        if patch:
            assignments = ", ".join(f"{key}=?" for key in patch)
            self._conn.execute(
                f"UPDATE source_sync_runtime SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE source=?",
                (*patch.values(), source),
            )
        self._conn.commit()
        row = self._conn.execute("SELECT * FROM source_sync_runtime WHERE source=?", (source,)).fetchone()
        return dict(row)

    def review_rule_proposal(self, proposal_id: int, status: str, *,
                             payload: dict[str, Any] | None = None,
                             result: dict[str, Any] | None = None,
                             error: str | None = None) -> dict[str, Any] | None:
        if status not in {"pending", "accepted", "rejected", "executed", "failed"}:
            raise ValueError("Invalid proposal status")
        row = self._conn.execute("SELECT * FROM rule_proposals WHERE id=?", (proposal_id,)).fetchone()
        if not row:
            return None
        action_payload = payload if payload is not None else json.loads(row["action_payload"] or "{}")
        self._conn.execute(
            """UPDATE rule_proposals SET status=?, action_payload=?, result=?, error=?,
               reviewed_at=CASE WHEN ? IN ('accepted','rejected','executed','failed') THEN CURRENT_TIMESTAMP ELSE reviewed_at END,
               executed_at=CASE WHEN ? IN ('executed','failed') THEN CURRENT_TIMESTAMP ELSE executed_at END
               WHERE id=?""",
            (status, json.dumps(action_payload), json.dumps(result) if result is not None else None,
             error, status, status, proposal_id),
        )
        self._conn.commit()
        updated = self._conn.execute("SELECT * FROM rule_proposals WHERE id=?", (proposal_id,)).fetchone()
        return self._decode_json_columns(dict(updated), "action_payload", "result")

    @staticmethod
    def _decode_json_columns(value: dict[str, Any], *columns: str) -> dict[str, Any]:
        for column in columns:
            raw = value.get(column)
            if isinstance(raw, str):
                try:
                    value[column] = json.loads(raw)
                except json.JSONDecodeError:
                    pass
        return value

    # ── Binder suggestions ────────────────────────────────────────

    async def suggest_binders(
        self, min_confidence: float = 0.5,
    ) -> list[dict[str, Any]]:
        """Generate binder suggestions from recent feed activity.

        Groups recent activities by source and content similarity,
        returning suggested binder names with confidence scores.
        """
        cursor = self._conn.cursor()

        # Get unprocessed activities from last 7 days
        cursor.execute(
            """SELECT DISTINCT source, COUNT(*) as cnt
               FROM user_activity
               WHERE processed = 0
                 AND timestamp >= datetime('now', '-7 days')
               GROUP BY source
               HAVING cnt >= 3
               ORDER BY cnt DESC""",
        )
        clusters = cursor.fetchall()

        suggestions: list[dict[str, Any]] = []
        for cluster in clusters:
            source = cluster["source"]
            count = cluster["cnt"]

            # Get sample titles for context
            cursor.execute(
                """SELECT title FROM user_activity
                   WHERE source = ? AND processed = 0
                   ORDER BY timestamp DESC LIMIT 5""",
                (source,),
            )
            titles = [r["title"] for r in cursor.fetchall() if r["title"]]

            confidence = min(0.9, 0.5 + (count * 0.1))
            if confidence >= min_confidence:
                name = f"{source.title()} Research"
                if titles:
                    kw = " ".join(titles)[:60]
                    name = f"{source.title()}: {kw}"

                suggestions.append({
                    "name": name,
                    "description": f"{count} recent {source} activities detected",
                    "confidence": round(confidence, 2),
                    "source": source,
                    "activity_count": count,
                    "sample_titles": titles,
                })

        return suggestions

    # ── Task links ────────────────────────────────────────────────

    async def link_task_to_activity(
        self,
        task_id: str,
        activity_id: int,
        link_type: str = "source",
    ) -> dict[str, Any]:
        """Link a .tasker task to a feed activity."""
        cursor = self._conn.cursor()

        # Verify activity exists
        cursor.execute(
            "SELECT id FROM user_activity WHERE id = ?",
            (activity_id,),
        )
        if not cursor.fetchone():
            return {
                "success": False,
                "error": f"Activity {activity_id} not found",
            }

        # Check for existing link
        cursor.execute(
            """SELECT id FROM task_activity_links
               WHERE task_id = ? AND activity_id = ?""",
            (task_id, activity_id),
        )
        existing = cursor.fetchone()
        if existing:
            return {
                "success": True,
                "message": "Link already exists",
                "link_id": existing["id"],
            }

        cursor.execute(
            """INSERT INTO task_activity_links (task_id, activity_id, link_type)
               VALUES (?, ?, ?)""",
            (task_id, activity_id, link_type),
        )
        self._conn.commit()

        # Mark activity as processed
        self._conn.execute(
            "UPDATE user_activity SET processed = 1 WHERE id = ?",
            (activity_id,),
        )
        self._conn.commit()

        log.info(
            "Feed link: task=%s activity=%s type=%s",
            task_id, activity_id, link_type,
        )
        return {
            "message": "Task linked to activity",
            "task_id": task_id,
            "activity_id": activity_id,
            "link_type": link_type,
        }
