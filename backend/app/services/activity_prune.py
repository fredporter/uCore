"""Collapse duplicate Feed activities and archive what they collapse.

Owner: uCore Engineering tooling. Lifecycle: called by the ``flow_dedupe``
maintenance skill and by ``scripts/flow_prune.py --activities``. It reads the
Activity Pod (``$UDOS_HOME/pods/activity.db``) and writes an archive plus a
``ucore.activity.prune/1`` receipt under ``$UDOS_HOME/flow/archive/<run>/``.

Two activities are duplicates when source, type, title and content match inside
the same time window (default 24 hours; ``all_time`` collapses across windows).
The earliest row survives; ``task_activity_links`` are repointed to it before the
duplicates are deleted, so a task keeps its provenance. Ingest already suppresses
new duplicates inside ``ACTIVITY_DEDUPE_HOURS``; this service is the sweep for
history and for anything written before that rule existed.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.services.feed_store import DEFAULT_POD_PATH

SCHEMA = "ucore.activity.prune/1"
ACTOR = "activity-prune"
DEFAULT_WINDOW_HOURS = 24
_SPACE = re.compile(r"\s+")


class ActivityPruneError(RuntimeError):
    """The activity prune cannot run as asked."""


def archive_root() -> Path:
    return settings.udos_home / "flow" / "archive"


def _key(source: str, kind: str, title: str, content: str) -> str:
    normalised = "\x1f".join(
        _SPACE.sub(" ", str(part or "")).strip().lower()
        for part in (source, kind, title, content)
    )
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]


def _timestamp(value: Any) -> datetime:
    text = str(value or "").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ActivityPruneError(f"unreadable activity timestamp: {value!r}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _connect(path: Path, *, read_only: bool) -> sqlite3.Connection:
    if not path.exists():
        raise ActivityPruneError(f"activity pod does not exist: {path}")
    target = f"file:{path}?mode=ro" if read_only else str(path)
    connection = sqlite3.connect(target, uri=read_only)
    connection.row_factory = sqlite3.Row
    return connection


def _groups(rows: list[sqlite3.Row], *, window_hours: int, all_time: bool) -> dict[tuple, list]:
    buckets: dict[tuple, list] = {}
    width = max(1, int(window_hours)) * 3600
    for row in rows:
        bucket = "all" if all_time else int(_timestamp(row["timestamp"]).timestamp() // width)
        key = (bucket, _key(row["source"], row["type"], row["title"], row["content"]))
        buckets.setdefault(key, []).append(row)
    return buckets


def _row_key(row: sqlite3.Row) -> str:
    return _key(row["source"], row["type"], row["title"], row["content"])


def plan(
    db_path: Path | None = None,
    *,
    window_hours: int = DEFAULT_WINDOW_HOURS,
    all_time: bool = False,
) -> dict[str, Any]:
    """Report duplicate activity groups without changing the pod."""
    path = Path(db_path or DEFAULT_POD_PATH)
    with _connect(path, read_only=True) as connection:
        rows = connection.execute(
            "SELECT id, source, type, title, content, timestamp FROM user_activity ORDER BY id"
        ).fetchall()
    merges: list[dict[str, Any]] = []
    for (_bucket, key), members in _groups(rows, window_hours=window_hours, all_time=all_time).items():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=lambda row: int(row["id"]))
        merges.append(
            {
                "key": key,
                "source": ordered[0]["source"],
                "title": ordered[0]["title"],
                "keep": int(ordered[0]["id"]),
                "duplicates": [int(row["id"]) for row in ordered[1:]],
                "count": len(ordered) - 1,
            }
        )
    merges.sort(key=lambda item: (-item["count"], item["title"] or ""))
    return {
        "schema": SCHEMA,
        "pod": str(path),
        "activities": len(rows),
        "window_hours": None if all_time else window_hours,
        "groups": len(merges),
        "duplicates": sum(item["count"] for item in merges),
        "merges": merges,
    }


def apply(
    db_path: Path | None = None,
    *,
    window_hours: int = DEFAULT_WINDOW_HOURS,
    all_time: bool = False,
    archive: Path | None = None,
    reason: str = "activity duplicate prune",
) -> dict[str, Any]:
    """Archive duplicate rows, repoint their links, then delete them."""
    path = Path(db_path or DEFAULT_POD_PATH)
    report = plan(path, window_hours=window_hours, all_time=all_time)
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "pod": str(path),
        "before": report["activities"],
        "removed": 0,
        "archive": "",
        "receipt": "",
    }
    if not report["duplicates"]:
        result["after"] = report["activities"]
        return result

    now = datetime.now(tz=UTC)
    run = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target = (archive or archive_root()) / f"activities-{run}"
    target.mkdir(parents=True, exist_ok=False)

    connection = _connect(path, read_only=False)
    try:
        rows: list[dict[str, Any]] = []
        for merge in report["merges"]:
            placeholders = ",".join("?" for _ in merge["duplicates"])
            fetched = connection.execute(
                f"SELECT * FROM user_activity WHERE id IN ({placeholders}) ORDER BY id",
                merge["duplicates"],
            ).fetchall()
            for row in fetched:
                entry = dict(row)
                entry["merged_into"] = merge["keep"]
                rows.append(entry)
            connection.execute(
                f"UPDATE task_activity_links SET activity_id = ? WHERE activity_id IN ({placeholders})",
                [merge["keep"], *merge["duplicates"]],
            )
            merged_metadata = connection.execute(
                "SELECT metadata FROM user_activity WHERE id = ?", (merge["keep"],)
            ).fetchone()
            try:
                metadata = json.loads(
                    (merged_metadata["metadata"] if merged_metadata else "") or "{}"
                )
            except (TypeError, ValueError):
                metadata = {}
            metadata["duplicates_collapsed"] = merge["count"]
            connection.execute(
                "UPDATE user_activity SET metadata = ? WHERE id = ?",
                (json.dumps(metadata), merge["keep"]),
            )
            connection.execute(
                f"DELETE FROM user_activity WHERE id IN ({placeholders})",
                merge["duplicates"],
            )
        connection.commit()
    finally:
        connection.close()

    dump = target / "activities.jsonl"
    payload = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    dump.write_text(payload, encoding="utf-8")
    manifest = {
        "created_at": now.isoformat(),
        "reason": reason,
        "actor": ACTOR,
        "pod": str(path),
        "before": report["activities"],
        "after": report["activities"] - len(rows),
        "removed": len(rows),
        "file": dump.name,
        "bytes": dump.stat().st_size,
        "sha256": hashlib.sha256(dump.read_bytes()).hexdigest(),
    }
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    receipt = {
        "schema": SCHEMA,
        "id": run,
        "actor": ACTOR,
        "at": now.isoformat(),
        "reason": reason,
        "pod": str(path),
        "before": {"activities": report["activities"], "groups": report["groups"]},
        "after": {"activities": manifest["after"]},
        "groups": report["merges"],
        "archive": str(target),
        "manifest": str(target / "manifest.json"),
    }
    receipt_path = target / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    result["removed"] = len(rows)
    result["after"] = manifest["after"]
    result["archive"] = str(target)
    result["receipt"] = str(receipt_path)
    return result

