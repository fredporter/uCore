"""BitChat Sovereign Message Store & Binder Evidence Bridge.

Provides:
- Sovereign local SQLite message archive at $UDOS_HOME/pods/bitchat.db
- Real-time Activity Pod ingestion into activity.db (Snackbar notification)
- "Save to Binder": formats discussions into Markdown evidence in the selected Binder or Sandbox
- "Convert to Task": promotes chat action items into sovereign .tasker markdown tasks
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.settings import settings

log = logging.getLogger("ucore.bitchat_store")

DEFAULT_BITCHAT_POD = settings.udos_home / "pods" / "bitchat.db"


class BitChatStore:
    """Sovereign local SQLite store for BitChat messages and evidence exports."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DEFAULT_BITCHAT_POD
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        ddl = """
        CREATE TABLE IF NOT EXISTS bitchat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            msg_id TEXT UNIQUE NOT NULL,
            channel TEXT NOT NULL DEFAULT '#general',
            sender_name TEXT NOT NULL,
            sender_peer_id TEXT,
            recipient_id TEXT,
            content TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            saved_to_binder BOOLEAN DEFAULT 0,
            binder_evidence_path TEXT,
            task_id TEXT,
            metadata JSON
        );
        CREATE INDEX IF NOT EXISTS idx_bitchat_channel ON bitchat_messages(channel);
        CREATE INDEX IF NOT EXISTS idx_bitchat_ts ON bitchat_messages(timestamp);
        """
        self._conn.executescript(ddl)
        # Additive migration (K15 S2): profile isolation + untrusted claimed name.
        # Pre-K15 rows keep NULL profile_id; profile-scoped queries exclude them.
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(bitchat_messages)")}
        if "profile_id" not in columns:
            self._conn.execute("ALTER TABLE bitchat_messages ADD COLUMN profile_id TEXT")
        if "claimed_sender_name" not in columns:
            self._conn.execute("ALTER TABLE bitchat_messages ADD COLUMN claimed_sender_name TEXT")
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_bitchat_profile ON bitchat_messages(profile_id)"
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def send_message(
        self,
        sender_name: str,
        content: str,
        channel: str = "#general",
        sender_peer_id: Optional[str] = None,
        recipient_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        profile_id: Optional[str] = None,
        claimed_sender_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record and broadcast a message, alerting the Feed Activity Pod.

        ``sender_name`` is the server-derived (profile) identity when called
        from the API; any client-claimed name travels separately as
        untrusted metadata (``claimed_sender_name``) and never overwrites it.
        """
        msg_id = f"msg_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        cursor = self._conn.cursor()
        cursor.execute(
            """INSERT INTO bitchat_messages
               (msg_id, channel, sender_name, sender_peer_id, recipient_id, content, timestamp, metadata, profile_id, claimed_sender_name)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                msg_id,
                channel,
                sender_name,
                sender_peer_id or "local",
                recipient_id or channel,
                content,
                now_iso,
                json.dumps(metadata or {}),
                profile_id,
                claimed_sender_name,
            ),
        )
        self._conn.commit()

        record = {
            "msg_id": msg_id,
            "channel": channel,
            "sender_name": sender_name,
            "sender_peer_id": sender_peer_id or "local",
            "recipient_id": recipient_id or channel,
            "content": content,
            "timestamp": now_iso,
            "saved_to_binder": False,
            "task_id": None,
            "metadata": metadata or {},
            "profile_id": profile_id,
        }

        # Synchronously alert Feed Activity Pod (Snackbar)
        try:
            from app.services.feed_store import FeedServer
            FeedServer().ingest_activity_sync(
                source="bitchat",
                external_id=msg_id,
                type="bitchat_message",
                title=f"[{channel}] {sender_name}",
                content=content,
                importance=0.6,
                metadata={
                    "msg_id": msg_id,
                    "channel": channel,
                    "sender_name": sender_name,
                    "sender_peer_id": sender_peer_id,
                    "profile_id": profile_id,
                },
            )
        except Exception as exc:
            log.debug("Could not ingest bitchat message into Feed Activity Pod: %s", exc)

        return record

    def get_messages(
        self,
        channel: str = "#general",
        limit: int = 50,
        since: Optional[str] = None,
        profile_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve recent chat history for a channel.

        When ``profile_id`` is given (every API path), only that profile's
        messages are returned — histories do not leak across profiles. The
        unscoped form remains for trusted internal/store tests only.
        """
        cursor = self._conn.cursor()
        query = "SELECT * FROM bitchat_messages WHERE channel = ?"
        params: List[Any] = [channel]
        if profile_id is not None:
            query += " AND profile_id = ?"
            params.append(profile_id)
        if since:
            query += " AND timestamp >= ?"
            params.append(since)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)
        rows = cursor.fetchall()
        results = []
        for r in reversed(rows):
            meta = {}
            if r["metadata"]:
                try:
                    meta = json.loads(r["metadata"])
                except Exception:
                    pass
            results.append({
                "id": r["id"],
                "msg_id": r["msg_id"],
                "channel": r["channel"],
                "sender_name": r["sender_name"],
                "sender_peer_id": r["sender_peer_id"],
                "recipient_id": r["recipient_id"],
                "content": r["content"],
                "timestamp": r["timestamp"],
                "saved_to_binder": bool(r["saved_to_binder"]),
                "binder_evidence_path": r["binder_evidence_path"],
                "task_id": r["task_id"],
                "metadata": meta,
                "profile_id": r["profile_id"],
            })
        return results

    @staticmethod
    def _row_value(row: sqlite3.Row, key: str) -> Any:
        """Row value tolerating pre-migration rows (missing additive columns)."""
        try:
            return row[key]
        except IndexError:
            return None

    def save_to_binder(
        self,
        msg_ids: List[str],
        binder_name: str,
        title: str = "Discussion Evidence",
        vault_root: Optional[Path] = None,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Format selected messages as Markdown evidence and save into binder.

        ``profile_id`` (from the API gate) scopes the lookup: another
        profile's messages are invisible, so they cannot be captured.
        Evidence frontmatter carries source identity (K15 S4) and repeat
        same-day/same-title saves never silently overwrite — a content-hash
        suffix (then a counter) keeps every capture.
        """
        if not msg_ids:
            return {"ok": False, "error": "No messages selected"}

        cursor = self._conn.cursor()
        placeholders = ",".join("?" for _ in msg_ids)
        query = f"SELECT * FROM bitchat_messages WHERE msg_id IN ({placeholders})"
        params: List[Any] = list(msg_ids)
        if profile_id is not None:
            query += " AND profile_id = ?"
            params.append(profile_id)
        query += " ORDER BY id ASC"
        cursor.execute(query, params)
        rows = cursor.fetchall()
        if not rows:
            return {"ok": False, "error": "None of the specified messages were found"}

        root = vault_root or settings.vault_root
        channel = rows[0]["channel"]
        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        slug_title = "".join(c if c.isalnum() else "-" for c in title.lower()).strip("-")[:40]

        destination = root / "Sandbox"
        if binder_name and binder_name.casefold() != "sandbox":
            from app.flow import binder_engine

            try:
                destination = binder_engine.get_binder_documents_dir(binder_name)
            except (ValueError, FileNotFoundError):
                return {"ok": False, "error": "Binder not found"}
        else:
            binder_name = ""
        evidence_dir = (destination / "evidence" / "chats").resolve()
        if not evidence_dir.is_relative_to(root.resolve()):
            return {"ok": False, "error": "Evidence must remain within the User Vault"}
        evidence_dir.mkdir(parents=True, exist_ok=True)

        def _yaml(value: Any) -> str:
            return str(value or "").replace("'", "''").replace("\n", " ").replace("\r", " ")

        saved_ids = [r["msg_id"] for r in rows]
        senders = sorted({str(r["sender_name"]) for r in rows})
        peer_ids = sorted({str(self._row_value(r, "sender_peer_id") or "") for r in rows} - {""})
        profiles = sorted({str(self._row_value(r, "profile_id") or "") for r in rows} - {""})

        # Format markdown (frontmatter carries source identity — K15 S4)
        lines = [
            "---",
            "type: evidence",
            "source: bitchat",
            f"channel: '{_yaml(channel)}'",
            f"binder: '{_yaml(binder_name)}'",
            f"created: '{datetime.now(timezone.utc).isoformat()}'",
            f"msg_ids: [{', '.join(saved_ids)}]",
            f"sender_name: '{_yaml('; '.join(senders))}'",
            f"sender_peer_id: '{_yaml('; '.join(peer_ids))}'",
            f"profile: '{_yaml('; '.join(profiles) or (profile_id or ''))}'",
            "tags: [evidence, bitchat, chat, discussion]",
            "---",
            "",
            f"# {title}",
            "",
            f"Captured discussion from BitChat channel **{channel}** on `{date_str}`:",
            "",
        ]

        for r in rows:
            t_str = str(r["timestamp"])
            if "T" in t_str:
                time_only = t_str.split("T")[1][:8]
            elif " " in t_str:
                time_only = t_str.split(" ")[1][:8]
            else:
                time_only = t_str[:8]
            lines.append(f"- **{time_only}** `{r['sender_name']}`: {r['content']}")

        lines.append("")
        body = "\n".join(lines)

        # Non-destructive naming (K15 S4): the plain date-title file is used
        # only when free; a repeat save gets a content-hash suffix, then a
        # counter — an earlier capture is never silently overwritten.
        filename = f"{date_str}-{slug_title}.md"
        target_path = evidence_dir / filename
        if target_path.exists():
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:8]
            filename = f"{date_str}-{slug_title}-{digest}.md"
            target_path = evidence_dir / filename
            counter = 2
            while target_path.exists():
                filename = f"{date_str}-{slug_title}-{digest}-{counter}.md"
                target_path = evidence_dir / filename
                counter += 1
        target_path.write_text(body, encoding="utf-8")

        # Mark messages as saved
        cursor.execute(
            f"UPDATE bitchat_messages SET saved_to_binder = 1, binder_evidence_path = ? WHERE msg_id IN ({placeholders})",
            [str(target_path)] + msg_ids,
        )
        self._conn.commit()

        return {
            "ok": True,
            "path": str(target_path),
            "filename": filename,
            "binder": binder_name,
            "saved_count": len(rows),
        }

    def convert_message_to_task(
        self,
        msg_id: str,
        board: str = "inbox",
        priority: str = "medium",
        binder: str = "",
        due_date: Optional[str] = None,
        sync_apple_reminders: bool = False,
        mission: Optional[str] = None,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Convert a chat message into a sovereign .tasker markdown task.

        ``mission`` is explicit-intake only (K15 S3): when given, the API
        layer has already validated it belongs to the active profile with
        ``mission.binder == binder`` (the feed_api rule); it is passed
        through to ``promote_activity_to_task(mission=...)``. No mission =
        unchanged behaviour. The task body keeps msg/sender/channel/timestamp
        so the promotion stays source-traceable.
        """
        cursor = self._conn.cursor()
        if profile_id is not None:
            cursor.execute(
                "SELECT * FROM bitchat_messages WHERE msg_id = ? AND profile_id = ?",
                (msg_id, profile_id),
            )
        else:
            cursor.execute("SELECT * FROM bitchat_messages WHERE msg_id = ?", (msg_id,))
        row = cursor.fetchone()
        if not row:
            return {"ok": False, "error": f"Message {msg_id} not found"}

        from app.services.feed_workflow import promote_activity_to_task

        sender = row["sender_name"]
        content = row["content"]
        channel = row["channel"]
        timestamp = row["timestamp"]
        task_title = f"Action from {sender}: {content[:50].strip()}"

        mock_activity = {
            # feed_workflow requires an int activity id; repeat conversions
            # still dedupe via content_key(source, profile, title, body), so
            # the same message promotes to the existing task (S3 traceability
            # lives in the body/external_id below, not the id).
            "id": int(time.time()),
            "source": "bitchat",
            "external_id": msg_id,
            "title": task_title,
            "content": (
                f"Originated from BitChat `{channel}` by **{sender}** "
                f"(msg `{msg_id}`, peer `{self._row_value(row, 'sender_peer_id') or 'local'}`, "
                f"profile `{self._row_value(row, 'profile_id') or profile_id or ''}`, {timestamp}):\n\n> {content}"
            ),
        }

        promoted = promote_activity_to_task(
            mock_activity,
            title=task_title,
            board=board,
            priority=priority,
            binder=binder,
            mission=mission or None,
            due_date=due_date,
            sync_apple_reminders=sync_apple_reminders,
        )

        task_id = promoted["task_id"]
        cursor.execute(
            "UPDATE bitchat_messages SET task_id = ? WHERE msg_id = ?",
            (task_id, msg_id),
        )
        self._conn.commit()

        return {
            "ok": True,
            "task_id": task_id,
            "path": promoted["path"],
            "reminders_sync": promoted.get("reminders_sync"),
        }


# Singleton instance
_global_bitchat_store = BitChatStore()


def get_bitchat_store() -> BitChatStore:
    return _global_bitchat_store
