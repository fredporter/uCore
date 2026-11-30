"""Merge duplicate uFlow task records and archive everything they collapse.

Owner: uCore Engineering tooling. Lifecycle: one-shot ``--check`` or ``--apply``
from ``scripts/flow_prune.py``. It reads the markdown task store under
``$UDOS_HOME/flow/tasks`` and writes only two things: the surviving task files it
merges into, and a visible archive with a manifest and a receipt.

Two tasks are duplicates when their content key (source, profile, title and body,
whitespace-normalised) is identical, which is how repeated feed messages become
rows. The earliest task in the group survives; it keeps its own status, gains the
union of tags, the highest priority and the first binder/mission/due found, and
records the archived duplicates in its body plus ``merged_count``. Every archived
file keeps its board and filename under ``$UDOS_HOME/flow/archive/<run>/`` with a
``sha256`` in ``manifest.json``; ``receipt.json`` uses ``ucore.flow.prune/1``.

Removal: delete this service, its script, its tests and the
``engineering-commands.json`` entry. Archives stay inspectable and deletable.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.api.tasker_api import _parse_markdown_task
from app.core.settings import settings
from app.flow.task_store import default_tasker_dir, render_task_markdown
from app.services.feed_workflow import content_key

SCHEMA = "ucore.flow.prune/1"
ACTOR = "flow-prune"
PRIORITY_ORDER = {"low": 0, "medium": 1, "high": 2, "urgent": 3}


class PruneError(RuntimeError):
    """The prune cannot run as asked."""


def archive_root() -> Path:
    """Visible archive beside the task store it protects."""
    return settings.udos_home / "flow" / "archive"


def _resolved(base: Path | None) -> Path:
    return (base or default_tasker_dir()).resolve()


def task_files(base: Path) -> list[Path]:
    return sorted(
        path
        for path in base.glob("*/*.md")
        if path.is_file() and path.resolve().is_relative_to(base)
    )


def group_key(record: dict[str, Any]) -> str:
    return content_key(
        source=str(record.get("source") or ""),
        profile=str(record.get("profile") or "default"),
        title=str(record.get("title") or ""),
        body=str(record.get("description") or record.get("body") or ""),
    )


def collect(base: Path | None = None) -> list[dict[str, Any]]:
    resolved = _resolved(base)
    if not resolved.exists():
        raise PruneError(f"task store does not exist: {resolved}")
    tasks: list[dict[str, Any]] = []
    for path in task_files(resolved):
        record = _parse_markdown_task(path)
        tasks.append(
            {
                "path": path,
                "record": record,
                "key": group_key(record),
                "content": path.read_text(encoding="utf-8", errors="replace"),
            }
        )
    return tasks


def _sort_key(task: dict[str, Any]) -> tuple[str, str]:
    return (str(task["record"].get("created") or ""), task["path"].name)



def plan(base: Path | None = None) -> dict[str, Any]:
    """Report the duplicate groups without changing anything."""
    resolved = _resolved(base)
    tasks = collect(resolved)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for task in tasks:
        grouped.setdefault(task["key"], []).append(task)
    merges: list[dict[str, Any]] = []
    for key, members in grouped.items():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=_sort_key)
        keeper = ordered[0]
        merges.append(
            {
                "key": key,
                "keep": str(keeper["path"].relative_to(resolved)),
                "title": keeper["record"].get("title"),
                "duplicates": [
                    {
                        "path": str(item["path"].relative_to(resolved)),
                        "source_id": item["record"].get("source_id"),
                    }
                    for item in ordered[1:]
                ],
                "count": len(ordered) - 1,
            }
        )
    merges.sort(key=lambda item: (-item["count"], str(item["title"] or "")))
    return {
        "schema": SCHEMA,
        "tasker_dir": str(resolved),
        "tasks": len(tasks),
        "groups": len(merges),
        "duplicates": sum(item["count"] for item in merges),
        "merges": merges,
    }


def _merged_content(keeper: dict[str, Any], members: list[dict[str, Any]]) -> str:
    record = keeper["record"]
    tags = list(record.get("tags") or [])
    priority = str(record.get("priority") or "medium")
    binder = record.get("binder") or ""
    mission = record.get("mission") or ""
    due = record.get("due") or ""
    others = [item for item in members if item is not keeper]
    for item in others:
        other = item["record"]
        for tag in other.get("tags") or []:
            if tag not in tags:
                tags.append(tag)
        if PRIORITY_ORDER.get(str(other.get("priority")), 1) > PRIORITY_ORDER.get(priority, 1):
            priority = str(other.get("priority"))
        binder = binder or (other.get("binder") or "")
        mission = mission or (other.get("mission") or "")
        due = due or (other.get("due") or "")
    body = str(record.get("description") or record.get("body") or "").strip()
    lines = [
        "- {} ({})".format(item["path"].name, item["record"].get("source_id") or item["path"].stem)
        for item in others
    ]
    body = (body + "\n\n## Merged duplicates\n" + "\n".join(lines)).strip()
    metadata: dict[str, Any] = {
        "id": record.get("id"),
        "profile": record.get("profile") or "default",
        "priority": priority,
        "tags": tags,
        "binder": binder,
        "mission": mission,
        "due": due,
        "dedupe_key": keeper["key"],
        "merged_count": len(members),
    }
    return render_task_markdown(
        title=str(record.get("title") or ""),
        source=str(record.get("source") or "manual"),
        source_id=str(record.get("source_id") or keeper["path"].stem),
        status=str(record.get("status") or "todo"),
        body=body,
        metadata=metadata,
        created_at=str(record.get("created") or "") or None,
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def apply(
    base: Path | None = None,
    *,
    archive: Path | None = None,
    reason: str = "duplicate prune",
) -> dict[str, Any]:
    """Merge each duplicate group and archive the files it consumes."""
    resolved = _resolved(base)
    report = plan(resolved)
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "tasker_dir": str(resolved),
        "before": report["tasks"],
        "archived": 0,
        "kept": [],
        "archive": "",
        "receipt": "",
    }
    if not report["groups"]:
        result["after"] = report["tasks"]
        return result

    now = datetime.now(tz=UTC)
    run = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target_root = (archive or archive_root()) / run
    target_root.mkdir(parents=True, exist_ok=False)
    entries: list[dict[str, Any]] = []

    grouped: dict[str, list[dict[str, Any]]] = {}
    for task in collect(resolved):
        grouped.setdefault(task["key"], []).append(task)

    for key, members in grouped.items():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=_sort_key)
        keeper, duplicates = ordered[0], ordered[1:]
        keeper["path"].write_text(_merged_content(keeper, ordered), encoding="utf-8")
        result["kept"].append(
            {
                "key": key,
                "path": str(keeper["path"].relative_to(resolved)),
                "title": keeper["record"].get("title"),
                "merged": len(duplicates),
            }
        )
        for item in duplicates:
            relative = item["path"].relative_to(resolved)
            destination = target_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item["path"], destination)
            entries.append(
                {
                    "original": str(relative),
                    "archive": str(destination.relative_to(target_root)),
                    "bytes": destination.stat().st_size,
                    "sha256": _sha256(destination),
                    "key": key,
                    "merged_into": str(keeper["path"].relative_to(resolved)),
                }
            )
            item["path"].unlink()
            result["archived"] += 1

    manifest = {
        "created_at": now.isoformat(),
        "reason": reason,
        "actor": ACTOR,
        "tasker_dir": str(resolved),
        "before": report["tasks"],
        "after": report["tasks"] - result["archived"],
        "archived": entries,
    }
    manifest_path = target_root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    receipt: dict[str, Any] = {
        "schema": SCHEMA,
        "id": run,
        "actor": ACTOR,
        "at": now.isoformat(),
        "reason": reason,
        "tasker_dir": str(resolved),
        "before": {"tasks": report["tasks"], "groups": report["groups"]},
        "after": {"tasks": manifest["after"]},
        "kept": result["kept"],
        "archived": entries,
        "manifest": str(manifest_path),
    }
    receipt_path = target_root / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    result["after"] = manifest["after"]
    result["archive"] = str(target_root)
    result["receipt"] = str(receipt_path)
    return result

