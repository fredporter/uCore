"""Contact taxonomy: what has been exchanged with a person, and a rebuildable index.

Owner: uCore Engineering tooling. Lifecycle: on-demand from the Contacts surface and
a one-shot rebuild. Every activity projected from mail, calendar, bookmarks or tasks
carries ``kind``, ``contact_id`` and ``contact`` in its metadata, so a contact is a
taxonomy point rather than a label.

``timeline`` reads the profile's activity pod (read-only) and the uFlow task store,
attributing activities by record id first and by display name only when exactly one
contact owns that name. ``rebuild_index`` writes one entry per contact under
``$UDOS_HOME/contacts/index/`` plus a summary with a sha256 receipt. Neither copies
Vault or note bodies into the index.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any

from app.core.settings import settings

SCHEMA = "ucore.contacts.timeline/1"
INDEX_SCHEMA = "ucore.contacts.index/1"
ACTOR = "contact-taxonomy"


class TaxonomyError(RuntimeError):
    """The taxonomy request cannot be answered."""


def _store():
    from app.services.connections.store import CollectionStore

    return CollectionStore()


def _pod_path(profile: str):
    from app.services.feed_store import profile_feed_path

    return profile_feed_path(profile)


def _activities(profile: str) -> list[dict[str, Any]]:
    path = _pod_path(profile)
    if not path.exists():
        return []
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            "SELECT id, source, type, title, timestamp, metadata FROM user_activity "
            "ORDER BY timestamp DESC"
        ).fetchall()
    finally:
        connection.close()
    out = []
    for row in rows:
        try:
            metadata = json.loads(row["metadata"] or "{}")
        except ValueError:
            metadata = {}
        out.append(
            {
                "id": row["id"],
                "source": row["source"],
                "type": row["type"],
                "title": row["title"],
                "timestamp": row["timestamp"],
                "metadata": metadata if isinstance(metadata, dict) else {},
            }
        )
    return out


def _tasks() -> dict[str, dict[str, Any]]:
    from app.api.tasker_api import _parse_markdown_task
    from app.flow.task_store import default_tasker_dir

    base = default_tasker_dir()
    tasks: dict[str, dict[str, Any]] = {}
    if not base.exists():
        return tasks
    for path in base.glob("*/*.md"):
        record = _parse_markdown_task(path)
        if record.get("id"):
            tasks[str(record["id"])] = {
                "id": record["id"],
                "title": record.get("title"),
                "status": record.get("status"),
                "binder": record.get("binder") or "",
                "board": record.get("board"),
                "file": str(path),
            }
    return tasks


def _task_links(profile: str) -> list[dict[str, Any]]:
    path = _pod_path(profile)
    if not path.exists():
        return []
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            "SELECT task_id, activity_id FROM task_activity_links"
        ).fetchall()
    finally:
        connection.close()
    return [{"task_id": row["task_id"], "activity_id": row["activity_id"]} for row in rows]


def _contact(profile: str, record_id: str) -> dict[str, Any]:
    store = _store()
    record = store.record(profile, record_id)
    if not record or record["kind"] != "contacts":
        raise TaxonomyError("contact not found")
    return record


def _name_owners(profile: str) -> dict[str, list[str]]:
    """Display name -> record ids, so an ambiguous name is never guessed."""
    owners: dict[str, list[str]] = {}
    for record in _store().records(profile, kind="contacts"):
        title = str(record["data"].get("title") or "").strip().casefold()
        if title:
            owners.setdefault(title, []).append(record["id"])
    return owners


def timeline(profile: str, record_id: str, *, limit: int = 200) -> dict[str, Any]:
    """Activities, tasks and binders tied to one contact, with their record ids."""
    contact = _contact(profile, record_id)
    data = contact["data"]
    title = str(data.get("title") or "").strip()
    owners = _name_owners(profile)
    name_is_ambiguous = len(owners.get(title.casefold(), [])) > 1
    tasks = _tasks()
    links = _task_links(profile)

    matched: list[dict[str, Any]] = []
    for activity in _activities(profile):
        metadata = activity["metadata"]
        attributed = metadata.get("contact_id") == record_id
        if not attributed and not name_is_ambiguous:
            attributed = str(metadata.get("contact") or "").strip().casefold() == title.casefold()
        if attributed:
            matched.append(activity)
        if len(matched) >= limit:
            break

    activity_ids = {activity["id"] for activity in matched}
    linked_tasks: dict[str, dict[str, Any]] = {}
    for link in links:
        if link["activity_id"] in activity_ids and str(link["task_id"]) in tasks:
            task = tasks[str(link["task_id"])]
            linked_tasks[task["id"]] = task

    binders: dict[str, list[str]] = {}
    for task in linked_tasks.values():
        if task.get("binder"):
            binders.setdefault(task["binder"], []).append(task["id"])
    for link in data.get("links") or []:
        if link.get("kind") == "binder":
            binders.setdefault(str(link.get("target")), [])

    return {
        "schema": SCHEMA,
        "profile": profile,
        "contact": {
            "id": record_id,
            "title": title,
            "emails": data.get("emails") or [],
            "phones": data.get("phones") or [],
            "links": data.get("links") or [],
        },
        "activities": [
            {
                "id": activity["id"],
                "source": activity["source"],
                "kind": activity["metadata"].get("kind") or activity["type"],
                "title": activity["title"],
                "timestamp": activity["timestamp"],
            }
            for activity in matched
        ],
        "tasks": list(linked_tasks.values()),
        "binders": [{"binder": name, "tasks": ids} for name, ids in binders.items()],
        "counts": {
            "activities": len(matched),
            "tasks": len(linked_tasks),
            "binders": len(binders),
        },
        "name_attribution": "id" if not name_is_ambiguous else "id-only (ambiguous name)",
    }



def rebuild_index(profile: str, *, reason: str = "contact index rebuild") -> dict[str, Any]:
    """Write one index entry per contact plus a hashed summary and receipt."""
    store = _store()
    contacts = [
        record
        for record in store.records(profile, kind="contacts")
        if not record["data"].get("deleted")
    ]
    tasks = _tasks()
    links = _task_links(profile)
    by_contact: dict[str, list[dict[str, Any]]] = {}
    for activity in _activities(profile):
        contact_id = str(activity["metadata"].get("contact_id") or "")
        if contact_id:
            by_contact.setdefault(contact_id, []).append(activity)

    root = settings.udos_home / "contacts" / "index"
    root.mkdir(parents=True, exist_ok=True)
    now = datetime.now(tz=UTC).isoformat()
    entries = []
    for record in contacts:
        data = record["data"]
        related = by_contact.get(record["id"], [])
        ids = {activity["id"] for activity in related}
        contact_tasks = sorted(
            {
                str(link["task_id"])
                for link in links
                if link["activity_id"] in ids and str(link["task_id"]) in tasks
            }
        )
        entry = {
            "schema": INDEX_SCHEMA,
            "id": record["id"],
            "title": data.get("title"),
            "company": data.get("company"),
            "emails": data.get("emails") or [],
            "phones": data.get("phones") or [],
            "links": data.get("links") or [],
            "activities": len(related),
            "tasks": contact_tasks,
            "binders": sorted(
                {
                    str(tasks[task_id].get("binder"))
                    for task_id in contact_tasks
                    if tasks.get(task_id, {}).get("binder")
                }
            ),
            "profile": profile,
            "updated": now,
        }
        path = root / f"{record['id']}.json"
        path.write_text(json.dumps(entry, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        entries.append(
            {
                "id": record["id"],
                "title": entry["title"],
                "activities": entry["activities"],
                "tasks": len(entry["tasks"]),
                "file": str(path),
            }
        )

    summary = {
        "schema": INDEX_SCHEMA,
        "profile": profile,
        "rebuilt_at": now,
        "contacts": len(entries),
        "entries": entries,
    }
    blob = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    summary_path = root / "index.json"
    summary_path.write_text(blob, encoding="utf-8")
    digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()

    run = f"{datetime.now(tz=UTC).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target = settings.udos_home / "flow" / "archive" / f"contacts-index-{run}"
    target.mkdir(parents=True, exist_ok=True)
    receipt = {
        "schema": INDEX_SCHEMA,
        "id": run,
        "actor": ACTOR,
        "action": "index-rebuild",
        "at": now,
        "reason": reason,
        "profile": profile,
        "contacts": len(entries),
        "index": str(summary_path),
        "sha256": digest,
    }
    receipt_path = target / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return {**receipt, "receipt": str(receipt_path)}

