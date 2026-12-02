"""Append-only execution evidence owned by uFlow.

Evidence is plain JSON Lines keyed by the stable task id, so a status or title
change -- which renames the task Markdown file -- never orphans the trail.
Nothing in this module rewrites task Markdown: the task file keeps owning
state, and the sidecar keeps owning history.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

from .task_store import udos_home

log = logging.getLogger("uflow.evidence")

KINDS = frozenset(
    {"status", "note", "user", "delegator", "synthesis", "run", "artifact"}
)
MAX_DETAIL = 8000
MAX_READ = 200
MAX_IDS = 200

_TAIL_CHUNK = 8192
_TAIL_LIMIT = 1 << 20
_TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,159}$")


class EvidenceError(ValueError):
    """Raised when an evidence request is malformed."""


def evidence_dir() -> Path:
    """Return uFlow's evidence directory; visible and inspectable on disk."""
    explicit = os.environ.get("UFLOW_EVIDENCE_DIR")
    if explicit:
        return Path(explicit).expanduser()
    return udos_home() / "flow" / "evidence" / "tasks"


def validate_task_id(task_id: str) -> str:
    value = str(task_id or "").strip()
    if not _TASK_ID.match(value):
        raise EvidenceError("Invalid task id")
    return value


def evidence_path(task_id: str) -> Path:
    base = evidence_dir().resolve()
    path = (base / f"{validate_task_id(task_id)}.jsonl").resolve()
    if not path.is_relative_to(base):
        raise EvidenceError("Evidence path escapes the flow evidence directory")
    return path


def _clean_list(values: Iterable[str] | None) -> list[str]:
    if not values:
        return []
    items = [values] if isinstance(values, str) else list(values)
    result: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = str(item or "").strip()[:200]
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def append(
    task_id: str,
    *,
    kind: str,
    title: str = "",
    detail: str = "",
    actor: str = "user",
    refs: Iterable[str] | None = None,
    capabilities: Iterable[str] | None = None,
    model: str | None = None,
    cost: float | None = None,
    ts: str | None = None,
) -> dict[str, Any]:
    """Append one evidence record and return it."""
    if kind not in KINDS:
        raise EvidenceError(f"Unknown evidence kind: {kind}")
    record: dict[str, Any] = {
        "ts": ts or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "kind": kind,
        "actor": str(actor or "user").strip()[:80] or "user",
        "title": (str(title or "").strip()[:300] or kind),
        "detail": str(detail or "").strip()[:MAX_DETAIL],
    }
    refs_clean = _clean_list(refs)
    if refs_clean:
        record["refs"] = refs_clean
    caps_clean = _clean_list(capabilities)
    if caps_clean:
        record["capabilities"] = caps_clean
    if model:
        record["model"] = str(model)[:120]
    if cost is not None:
        record["cost"] = float(cost)

    path = evidence_path(task_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def _decode(line: str) -> dict[str, Any] | None:
    try:
        value = json.loads(line)
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def _tail_lines(path: Path, limit: int) -> list[str]:
    """Read at most ``limit`` trailing lines, bounded to 1 MiB of file tail."""
    size = path.stat().st_size
    if size == 0:
        return []
    window = min(size, _TAIL_LIMIT)
    with path.open("rb") as handle:
        handle.seek(size - window)
        data = handle.read(window)
    lines = [
        line for line in data.decode("utf-8", "replace").splitlines() if line.strip()
    ]
    return lines[-limit:]


def read(task_id: str, limit: int = 100) -> list[dict[str, Any]]:
    """Return the most recent evidence records, oldest first."""
    path = evidence_path(task_id)
    if not path.is_file():
        return []
    bounded = max(1, min(int(limit), MAX_READ))
    records: list[dict[str, Any]] = []
    for line in _tail_lines(path, bounded):
        record = _decode(line)
        if record:
            records.append(record)
    return records


def latest(task_id: str) -> dict[str, Any] | None:
    """Return the newest evidence record for one task, or ``None``."""
    path = evidence_path(task_id)
    if not path.is_file():
        return None
    size = path.stat().st_size
    if size == 0:
        return None
    chunk = _TAIL_CHUNK
    with path.open("rb") as handle:
        while True:
            start = max(0, size - chunk)
            handle.seek(start)
            data = handle.read(size - start).decode("utf-8", "replace")
            for line in reversed([item for item in data.splitlines() if item.strip()]):
                record = _decode(line)
                if record:
                    return record
            if start == 0:
                return None
            chunk = min(chunk * 4, _TAIL_LIMIT)


def summarise(
    task_ids: Iterable[str] | str, limit: int = MAX_IDS
) -> dict[str, dict[str, Any] | None]:
    """Return the newest evidence record per task id, bounded by ``limit``."""
    values = task_ids.split(",") if isinstance(task_ids, str) else list(task_ids)
    bounded = max(1, min(int(limit), MAX_IDS))
    result: dict[str, dict[str, Any] | None] = {}
    for raw in values:
        task_id = validate_task_id(raw)
        if task_id in result:
            continue
        if len(result) >= bounded:
            break
        result[task_id] = latest(task_id)
    return result


def recall_line(task_id: str) -> str:
    """Return a one-sentence summary of the newest evidence entry."""
    record = latest(task_id)
    if not record:
        return ""
    title = str(record.get("title") or "").strip()
    kind = str(record.get("kind") or "").strip()
    return f"{kind}: {title}" if kind and title else title


def record_status_change(
    before: dict[str, Any],
    after: dict[str, Any],
    patch: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Append a status/approval transition. Never raises into the task writer."""
    try:
        task_id = str(after.get("id") or before.get("id") or "").strip()
        if not task_id:
            return None
        changes: list[str] = []
        if before.get("status") != after.get("status"):
            changes.append(
                f"status {before.get('status') or 'todo'} → {after.get('status') or 'todo'}"
            )
        if before.get("approval_status") != after.get("approval_status"):
            changes.append(
                f"approval {before.get('approval_status') or 'none'} → "
                f"{after.get('approval_status') or 'none'}"
            )
        if not changes:
            return None
        detail = ""
        if patch:
            detail = "Fields changed: " + ", ".join(sorted(str(key) for key in patch))
        return append(
            task_id,
            kind="status",
            title=", ".join(changes),
            detail=detail,
            actor="system",
        )
    except Exception:  # evidence is an audit trail, never a write blocker
        log.warning("Could not record task status evidence", exc_info=True)
        return None

