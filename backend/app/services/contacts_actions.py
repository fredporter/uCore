"""Contacts maintenance: search, merge, link, index and bulk delete, with receipts.

Owner: uCore Engineering tooling, surfaced by the Snackbar Contacts panel. Every
action is profile-scoped, writes a ``ucore.contacts.action/1`` receipt under
``$UDOS_HOME/flow/archive/contacts-<action>-<run>/`` and never touches Apple
Contacts — the provider sync owns that direction.

Destructive actions are explicit: ``bulk_delete`` refuses without ``confirm`` and
archives every record it removes, with a sha256, before deleting it. ``link``
records a typed reference (activity, binder, document, task) on the record so the
universal index can follow it.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from app.core.settings import settings

SCHEMA = "ucore.contacts.action/1"
ACTOR = "contacts-actions"
LINK_KINDS = {"activity", "binder", "document", "task"}
STRONG = {"email", "phone"}


class ContactsActionError(RuntimeError):
    """The requested contact action cannot be performed."""


def archive_root():
    return settings.udos_home / "flow" / "archive"


def index_root():
    return settings.udos_home / "contacts" / "index"


def _store():
    from app.services.connections.store import CollectionStore

    return CollectionStore()


def _receipt(action: str, payload: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(tz=UTC)
    run = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target = archive_root() / f"contacts-{action}-{run}"
    target.mkdir(parents=True, exist_ok=True)
    receipt = {
        "schema": SCHEMA,
        "id": run,
        "actor": ACTOR,
        "action": action,
        "at": now.isoformat(),
        **payload,
    }
    path = target / "receipt.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return {**receipt, "receipt": str(path)}


def duplicates(profile: str, *, limit: int = 100) -> dict[str, Any]:
    """Duplicate proposals for one profile, strongest evidence first."""
    from app.services.connections.reconcile import duplicate_candidates

    store = _store()
    records = [
        record for record in store.records(profile, kind="contacts")
        if not record["data"].get("merged_into") and not record["data"].get("deleted")
    ]
    sources: dict[str, set[str]] = {}
    for connection in store.connections(profile):
        for replica in store.replicas(connection["id"]):
            if replica["remote"].startswith("contacts:"):
                sources.setdefault(replica["record"], set()).add(connection["provider"])
    cards = {
        record["id"]: {
            "title": record["data"].get("title"),
            "company": record["data"].get("company"),
            "emails": record["data"].get("emails") or [],
            "phones": record["data"].get("phones") or [],
            "sources": sorted(sources.get(record["id"], set())),
        }
        for record in records
    }
    pairs = [
        {**pair, "left_card": cards[pair["left"]], "right_card": cards[pair["right"]]}
        for pair in duplicate_candidates(records)
    ]
    strong = [pair for pair in pairs if pair.get("reason") in STRONG]
    weak = [pair for pair in pairs if pair.get("reason") not in STRONG]
    return {
        "schema": SCHEMA,
        "action": "duplicates",
        "profile": profile,
        "contacts": len(records),
        "strong": strong[:limit],
        "weak": weak[:limit],
        "strong_count": len(strong),
        "weak_count": len(weak),
    }


def search(profile: str, query: str, *, limit: int = 50) -> dict[str, Any]:
    """Search contacts by name, email, phone, company or note."""
    needle = query.strip().casefold()
    if not needle:
        return {"schema": SCHEMA, "action": "search", "profile": profile, "query": "", "results": []}
    results = []
    for record in _store().records(profile, kind="contacts"):
        data = record["data"]
        if data.get("deleted") or data.get("merged_into"):
            continue
        haystack = " ".join(
            [
                str(data.get("title") or ""),
                str(data.get("company") or ""),
                str(data.get("jobtitle") or ""),
                str(data.get("body") or ""),
                " ".join(str(value) for value in data.get("emails") or []),
                " ".join(str(value) for value in data.get("phones") or []),
            ]
        ).casefold()
        if needle in haystack:
            results.append(
                {
                    "id": record["id"],
                    "title": data.get("title"),
                    "company": data.get("company"),
                    "emails": data.get("emails") or [],
                    "phones": data.get("phones") or [],
                    "links": data.get("links") or [],
                }
            )
        if len(results) >= limit:
            break
    return {
        "schema": SCHEMA,
        "action": "search",
        "profile": profile,
        "query": query,
        "results": results,
    }


def merge(profile: str, keep: str, other: str, *, reason: str = "contact merge") -> dict[str, Any]:
    """Merge two local contact records, keeping ``keep``."""
    from app.services.connections.engine import SyncEngine

    if keep == other:
        raise ContactsActionError("choose two different contacts")
    store = _store()
    for record_id in (keep, other):
        record = store.record(profile, record_id)
        if not record or record["kind"] != "contacts":
            raise ContactsActionError("contact not found")
        if record["data"].get("merged_into") or record["data"].get("deleted"):
            raise ContactsActionError("contact is no longer active")
    result = SyncEngine(store).merge(profile, keep, other)
    return _receipt(
        "merge",
        {
            "profile": profile,
            "reason": reason,
            "keep": keep,
            "merged": other,
            "kind": result.get("kind"),
        },
    )


def link(profile: str, record_id: str, kind: str, target: str) -> dict[str, Any]:
    """Attach a typed reference (activity, binder, document, task) to a contact."""
    if kind not in LINK_KINDS:
        raise ContactsActionError(f"link kind must be one of {', '.join(sorted(LINK_KINDS))}")
    if not str(target).strip():
        raise ContactsActionError("a link target is required")
    store = _store()
    record = store.record(profile, record_id)
    if not record or record["kind"] != "contacts":
        raise ContactsActionError("contact not found")
    data = dict(record["data"])
    links = [dict(item) for item in data.get("links") or []]
    if not any(item.get("kind") == kind and item.get("target") == target for item in links):
        links.append({"kind": kind, "target": target})
    data["links"] = links
    store.save(profile, "contacts", data, record_id)
    return _receipt(
        "link",
        {"profile": profile, "record": record_id, "kind": kind, "target": target, "links": links},
    )


def index(profile: str, record_id: str) -> dict[str, Any]:
    """Write the contact's index entry so search and the universal index can follow it."""
    store = _store()
    record = store.record(profile, record_id)
    if not record or record["kind"] != "contacts":
        raise ContactsActionError("contact not found")
    data = record["data"]
    entry = {
        "schema": "ucore.contacts.index/1",
        "id": record_id,
        "title": data.get("title"),
        "company": data.get("company"),
        "emails": data.get("emails") or [],
        "phones": data.get("phones") or [],
        "links": data.get("links") or [],
        "profile": profile,
        "updated": datetime.now(tz=UTC).isoformat(),
    }
    target = index_root() / f"{record_id}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(entry, indent=2, sort_keys=True) + "\n"
    target.write_text(blob, encoding="utf-8")
    return _receipt(
        "index",
        {
            "profile": profile,
            "record": record_id,
            "entry": str(target),
            "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest(),
        },
    )


def bulk_delete(
    profile: str, ids: list[str], *, confirm: bool, reason: str = "bulk delete"
) -> dict[str, Any]:
    """Archive then delete local contact records; refuses without an explicit confirm."""
    if not confirm:
        raise ContactsActionError("bulk delete needs explicit confirmation")
    if not ids:
        raise ContactsActionError("select at least one contact")
    store = _store()
    archived = []
    for record_id in dict.fromkeys(ids):
        record = store.record(profile, record_id)
        if record and record["kind"] == "contacts":
            archived.append(record)
    if not archived:
        raise ContactsActionError("no matching contacts")
    now = datetime.now(tz=UTC)
    run = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target = archive_root() / f"contacts-delete-{run}"
    target.mkdir(parents=True, exist_ok=True)
    dump = target / "records.json"
    blob = json.dumps(archived, indent=2, sort_keys=True) + "\n"
    dump.write_text(blob, encoding="utf-8")
    digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    with store.db() as db:
        for record in archived:
            db.execute(
                "DELETE FROM collection WHERE id = ? AND profile = ?",
                (record["id"], profile),
            )
    return _receipt(
        "delete",
        {
            "profile": profile,
            "reason": reason,
            "deleted": [record["id"] for record in archived],
            "count": len(archived),
            "archive": str(dump),
            "sha256": digest,
        },
    )

