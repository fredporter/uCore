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
# Identical content inside this window is one activity, not a new event.
ACTIVITY_DEDUPE_HOURS = 24


def profile_feed_path(profile: str | None = None) -> Path:
    """Each profile owns its Feed projection; default retains the existing pod."""
    import hashlib
    if profile is None:
        from app.services.identity import get_full_identity
        identity = get_full_identity()
        profile = identity.get('active_profile_id') or 'signed-out'
    if profile == 'default':
        return DEFAULT_POD_PATH
    return DEFAULT_POD_PATH.parent / ('activity-' + hashlib.sha256(profile.encode()).hexdigest()[:16] + '.db')


class FeedServer:
    """Store for Feed Activity Pod ingestion, query, suggestion, and linking."""

    def __init__(self, pod_path: str | None = None):
        self._pod_path = Path(pod_path or profile_feed_path()).expanduser()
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

    def ingest_activity_sync(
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
        """Insert a user activity event synchronously into the Feed Pod."""
        if not external_id:
            existing = self._conn.execute(
                """SELECT id FROM user_activity
                   WHERE source = ? AND type = ? AND title = ? AND content = ?
                     AND timestamp >= datetime('now', ?)
                   ORDER BY id LIMIT 1""",
                (source, type, title, content, f"-{ACTIVITY_DEDUPE_HOURS} hours"),
            ).fetchone()
            if existing:
                log.info(
                    "Feed ingest deduplicated: id=%s source=%s type=%s", existing["id"], source, type
                )
                return {"id": existing["id"], "deduplicated": True, "message": "Activity already recorded"}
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
        return self.ingest_activity_sync(
            source=source,
            type=type,
            title=title,
            content=content,
            url=url,
            contact_name=contact_name,
            importance=importance,
            metadata=metadata,
            external_id=external_id,
        )

    # ── Activity query ────────────────────────────────────────────

    def get_activity(self, activity_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM user_activity WHERE id = ?", (activity_id,),
        ).fetchone()
        return dict(row) if row else None

    async def query_feed(
        self,
        source: str | None = None,
        since: str | None = None,
        limit: int = 50,
        importance_min: float = 0.0,
        processed: bool | None = None,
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
        if processed is not None:
            query += " AND processed = ?"
            params.append(int(processed))

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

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
        with self._conn:
            if not existing:
                cursor.execute(
                    """INSERT INTO task_activity_links (task_id, activity_id, link_type)
                       VALUES (?, ?, ?)""",
                    (task_id, activity_id, link_type),
                )
            self._conn.execute(
                "UPDATE user_activity SET processed = 1 WHERE id = ?",
                (activity_id,),
            )

        if existing:
            return {
                "success": True,
                "message": "Link already exists",
                "link_id": existing["id"],
            }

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

    def resolve_activity(
        self,
        activity_id: int,
        note: str = "",
        archived: bool = True,
    ) -> dict[str, Any]:
        """Resolve/archive a feed activity, marking it processed and serene."""
        cursor = self._conn.cursor()
        cursor.execute("SELECT id, metadata FROM user_activity WHERE id = ?", (activity_id,))
        row = cursor.fetchone()
        if not row:
            return {"ok": False, "error": f"Activity {activity_id} not found"}

        try:
            meta = json.loads(row["metadata"] or "{}")
        except Exception:
            meta = {}

        import time
        meta["resolved_at"] = int(time.time())
        meta["resolution_note"] = note
        meta["archived"] = bool(archived)

        cursor.execute(
            "UPDATE user_activity SET processed = 1, metadata = ? WHERE id = ?",
            (json.dumps(meta), activity_id),
        )
        self._conn.commit()
        log.info("Feed resolved: id=%s note=%s", activity_id, note)
        return {"ok": True, "activity_id": activity_id, "processed": 1, "archived": archived}

    def bulk_resolve(
        self,
        activity_ids: list[int],
        note: str = "",
    ) -> dict[str, Any]:
        """Bulk resolve multiple feed activities."""
        resolved = []
        for aid in activity_ids:
            res = self.resolve_activity(aid, note=note)
            if res.get("ok"):
                resolved.append(aid)
        return {"ok": True, "resolved_count": len(resolved), "resolved_ids": resolved}

