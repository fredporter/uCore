"""Permission-aware macOS source adapters for the user Feed.

Sync is always explicit: constructing this service or reading status never opens
an app or triggers a macOS Automation permission prompt.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.services.feed_store import FeedServer


@dataclass(frozen=True)
class AppleSource:
    id: str
    label: str
    app: str
    state: str = "available"
    note: str = ""


SOURCES = (
    AppleSource("mail", "Apple Mail", "Mail"),
    AppleSource("calendar", "Apple Calendar", "Calendar"),
    AppleSource("messages", "Apple Messages", "Messages"),
    AppleSource("contacts-notes-rules", "Contacts · Notes · Rules", "Contacts"),
    AppleSource("notes", "Apple Notes", "Notes"),
    AppleSource(
        "whatsapp",
        "WhatsApp",
        "WhatsApp",
        "planned",
        "Awaiting an approved export/share-sheet or MCP adapter; UI scraping is not used.",
    ),
)

SCRIPT_BY_SOURCE = {
    "mail": '''const app = Application("Mail");
const rows = []; const items = app.inbox.messages();
for (const m of items) { if (!m.readStatus()) rows.push({external_id:String(m.messageId()), title:String(m.subject()), content:String(m.content()), contact_name:String(m.sender())}); if (rows.length >= __LIMIT__) break; }
JSON.stringify(rows);''',
    "calendar": '''const app = Application("Calendar"); const rows = []; const cutoff = new Date(Date.now() - 7 * 86400000);
for (const calendar of app.calendars()) { for (const e of calendar.events()) { const start=e.startDate(); if (start >= cutoff) rows.push({external_id:String(e.uid()), title:String(e.summary()), content:String(e.description() || ""), timestamp:start.toISOString()}); if (rows.length >= __LIMIT__) break; } if (rows.length >= __LIMIT__) break; }
JSON.stringify(rows);''',
    "messages": '''const app = Application("Messages"); const rows = [];
for (const chat of app.chats()) { const name=String(chat.name() || chat.id()); rows.push({external_id:String(chat.id()), title:name, content:"Conversation available in Messages", contact_name:name}); if (rows.length >= __LIMIT__) break; }
JSON.stringify(rows);''',
    "contacts-notes-rules": '''const app = Application("Contacts"); const rows = [];
for (const p of app.people()) { const note=String(p.note() || ""); if (note) rows.push({external_id:String(p.id()), title:String(p.name()), content:note}); if (rows.length >= __LIMIT__) break; }
JSON.stringify(rows);''',
    "notes": '''const app = Application("Notes"); const rows = [];
for (const account of app.accounts()) { for (const folder of account.folders()) { for (const n of folder.notes()) { const body=String(n.body() || ""); if (/^(uCore|Rule):/mi.test(body)) rows.push({external_id:String(n.id()), title:String(n.name()), content:body, timestamp:n.modificationDate().toISOString()}); if (rows.length >= __LIMIT__) break; } if (rows.length >= __LIMIT__) break; } if (rows.length >= __LIMIT__) break; }
JSON.stringify(rows);''',
}

DIRECTIVE_RE = re.compile(
    r"^(?P<kind>uCore|Rule):\s*(?P<name>[A-Za-z0-9][A-Za-z0-9 _.-]*?)"
    r"(?:\s*\|\s*(?P<args>.*))?$", re.IGNORECASE
)


def parse_directives(text: str) -> list[dict[str, Any]]:
    """Parse `uCore: name | key=value` and `Rule: name | key=value` lines."""
    parsed: list[dict[str, Any]] = []
    for line_number, raw in enumerate(text.splitlines(), 1):
        match = DIRECTIVE_RE.fullmatch(raw.strip())
        if not match:
            continue
        args: dict[str, str] = {}
        for token in (match.group("args") or "").split(","):
            if not token.strip():
                continue
            key, separator, value = token.partition("=")
            if not separator or not key.strip() or not value.strip():
                raise ValueError(f"Invalid directive argument on line {line_number}")
            args[key.strip().lower()] = value.strip()
        parsed.append({
            "kind": match.group("kind").lower(), "name": match.group("name").strip(),
            "args": args, "line": line_number,
        })
    return parsed


def _run_jxa(script: str) -> list[dict[str, Any]]:
    """Execute a JSON-producing JavaScript for Automation adapter."""
    proc = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "macOS Automation request failed")
    try:
        value = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError as exc:
        raise RuntimeError("Apple adapter did not return structured JSON") from exc
    return value if isinstance(value, list) else []


class AppleFeedSync:
    def __init__(
        self,
        feed: FeedServer | None = None,
        runner: Callable[[str], list[dict[str, Any]]] = _run_jxa,
    ) -> None:
        self.feed = feed or FeedServer()
        self.runner = runner

    def source_status(self) -> list[dict[str, Any]]:
        mac = platform.system() == "Darwin"
        automation = mac and shutil.which("osascript") is not None
        runtime = {row["source"]: row for row in self.feed.list_source_runtime()}
        return [
            {
                "id": item.id,
                "label": item.label,
                "app": item.app,
                "state": item.state if automation else "unavailable",
                "available": automation and item.state == "available",
                "requires_user_permission": item.state == "available",
                "note": item.note or ("Requires macOS Automation permission on first sync." if automation else "macOS only"),
                "runtime": runtime.get(item.id, {
                    "source": item.id, "interval_seconds": 3600, "paused": 1,
                    "automation_authorized": 0,
                    "last_run": None, "next_run": None, "cursor": None,
                    "imported_count": 0, "failure_count": 0, "last_error": None,
                }),
            }
            for item in SOURCES
        ]

    async def sync(self, source: str, *, limit: int = 50) -> dict[str, Any]:
        known = {item.id: item for item in SOURCES}
        if source not in known:
            raise ValueError(f"Unknown feed source: {source}")
        item = known[source]
        if item.state != "available":
            return {"ok": False, "source": source, "state": item.state, "error": item.note}
        if platform.system() != "Darwin" or shutil.which("osascript") is None:
            return {"ok": False, "source": source, "state": "unavailable", "error": "macOS Automation is unavailable"}

        try:
            rows = self.runner(SCRIPT_BY_SOURCE[source].replace("__LIMIT__", str(limit)))
        except Exception as exc:
            existing = next((row for row in self.feed.list_source_runtime() if row["source"] == source), {})
            self.feed.update_source_runtime(
                source, last_run=datetime.now(UTC).isoformat(),
                failure_count=int(existing.get("failure_count") or 0) + 1,
                last_error=str(exc),
            )
            return {"ok": False, "source": source, "state": "permission-or-adapter-error", "error": str(exc), "imported": 0}

        imported = 0
        for row in rows[:limit]:
            external_id = str(row.get("external_id") or "").strip()
            if not external_id:
                digest = json.dumps(row, sort_keys=True, default=str).encode()
                external_id = hashlib.sha256(digest).hexdigest()[:24]
            content = str(row.get("content") or "")
            metadata = {"apple_app": item.app, "synced_by": "snackmachine"}
            activity_type = "contact-note-rule" if source in {"contacts-notes-rules", "notes"} else source
            if source in {"contacts-notes-rules", "notes"}:
                try:
                    metadata["directives"] = parse_directives(content)
                except ValueError as exc:
                    metadata["directive_error"] = str(exc)
            result = await self.feed.ingest_activity(
                source=source,
                external_id=external_id,
                type=activity_type,
                title=str(row.get("title") or item.label),
                content=content,
                contact_name=str(row.get("contact_name") or ""),
                importance=0.65 if source in {"mail", "calendar"} else 0.5,
                metadata=metadata,
            )
            try:
                from app.services.feed_consumer import FeedConsumer

                FeedConsumer().consume_activity(
                    {
                        "id": result["id"],
                        "source": source,
                        "type": activity_type,
                        "title": str(row.get("title") or item.label),
                        "content": content,
                        "importance": 0.65 if source in {"mail", "calendar"} else 0.5,
                        "metadata": metadata,
                    }
                )
            except Exception:
                # Feed persistence is authoritative; spool projection is best-effort.
                pass
            imported += 1
        now = datetime.now(UTC)
        existing = next((row for row in self.feed.list_source_runtime() if row["source"] == source), {})
        interval = max(60, int(existing.get("interval_seconds") or 3600))
        cursor = str(rows[0].get("external_id")) if rows and rows[0].get("external_id") else existing.get("cursor")
        runtime = self.feed.update_source_runtime(
            source, last_run=now.isoformat(), next_run=(now + timedelta(seconds=interval)).isoformat(),
            cursor=cursor, imported_count=int(existing.get("imported_count") or 0) + imported,
            last_error=None,
        )
        return {"ok": True, "source": source, "state": "synced", "imported": imported, "runtime": runtime}

    def configure(self, source: str, *, interval_seconds: int | None = None,
                  paused: bool | None = None, automation_authorized: bool | None = None) -> dict[str, Any]:
        if source not in {item.id for item in SOURCES}:
            raise ValueError(f"Unknown feed source: {source}")
        patch: dict[str, Any] = {}
        if interval_seconds is not None:
            patch["interval_seconds"] = max(60, int(interval_seconds))
        if paused is not None:
            patch["paused"] = int(paused)
            if not paused:
                patch["next_run"] = datetime.now(UTC).isoformat()
        if automation_authorized is not None:
            patch["automation_authorized"] = int(automation_authorized)
        return self.feed.update_source_runtime(source, **patch)
