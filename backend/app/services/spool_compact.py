"""Compact and detangle Spool archives, with an index and receipts.

Owner: uCore Engineering tooling, run by the ``spool_compact`` maintenance skill.
Spool archives live in ``$UDOS_HOME/logs/spool_<component>_<timestamp>.json.gz`` and
hold one JSON record each (``component.id``, ``component.type``, ``component.version``,
``event``, ``salvaged``, ``lessons``, ``backup``, ``errors``, ``schema``).

Two archives are duplicates when their **essence** matches: component identity,
version, event, salvaged payload, lessons and schema. Timestamps, the backup path and
the error list are excluded, because they differ between otherwise identical
archives. The earliest archive in a group survives; the rest move to
``$UDOS_HOME/flow/archive/spool-compact-<run>/`` with a sha256 manifest, and
``$UDOS_HOME/spool/index.json`` records the group so a superseded name resolves to
its canonical archive.

``detangle`` reports archives whose recorded backup path no longer exists and index
entries whose canonical file is gone. Neither function deletes anything without a
receipt.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings

SCHEMA = "ucore.spool.compact/1"
ACTOR = "spool-compact"
ESSENCE_KEYS = ("event", "component", "salvaged", "lessons", "schema")


class SpoolCompactError(RuntimeError):
    """The spool compact cannot run as asked."""


def spool_dir() -> Path:
    return settings.logs_dir


def archive_root() -> Path:
    return settings.udos_home / "flow" / "archive"


def index_path() -> Path:
    return settings.udos_home / "spool" / "index.json"


def spool_files() -> list[Path]:
    return sorted(spool_dir().glob("spool_*.json.gz"))


def read_record(path: Path) -> dict[str, Any] | None:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def essence(record: dict[str, Any]) -> str:
    """Stable hash of what the archive is about, ignoring timestamps and paths."""
    component = record.get("component") or {}
    material = {
        "event": record.get("event"),
        "component": {
            "id": component.get("id"),
            "type": component.get("type"),
            "version": component.get("version"),
        },
        "salvaged": record.get("salvaged") or {},
        "lessons": record.get("lessons") or [],
        "schema": record.get("schema") or {},
    }
    blob = json.dumps(material, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def plan() -> dict[str, Any]:
    """Report duplicate groups and dangling backup paths without changing anything."""
    groups: dict[str, list[dict[str, Any]]] = {}
    dangling: list[dict[str, str]] = []
    unreadable: list[str] = []
    for path in spool_files():
        record = read_record(path)
        if record is None:
            unreadable.append(str(path))
            continue
        groups.setdefault(essence(record), []).append(
            {"path": path, "timestamp": str(record.get("timestamp") or "")}
        )
        backup = record.get("backup")
        if backup and not Path(str(backup)).expanduser().exists():
            dangling.append({"archive": path.name, "backup": str(backup)})
    merges = []
    for digest, members in groups.items():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=lambda item: item["timestamp"])
        merges.append(
            {
                "sha256": digest,
                "keep": ordered[0]["path"].name,
                "duplicates": [item["path"].name for item in ordered[1:]],
                "count": len(ordered) - 1,
            }
        )
    merges.sort(key=lambda item: -item["count"])
    return {
        "schema": SCHEMA,
        "spool_dir": str(spool_dir()),
        "archives": len(spool_files()),
        "groups": len(merges),
        "duplicates": sum(item["count"] for item in merges),
        "merges": merges,
        "dangling": dangling,
        "unreadable": unreadable,
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def apply(*, reason: str = "spool compact") -> dict[str, Any]:
    """Move duplicate archives aside, update the index and write a receipt."""
    report = plan()
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "before": report["archives"],
        "archived": 0,
        "kept": [],
        "archive": "",
        "receipt": "",
        "index": "",
    }
    if not report["groups"]:
        result["after"] = report["archives"]
        result["index"] = str(index_path())
        return result

    now = datetime.now(tz=UTC)
    run = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target = archive_root() / f"spool-compact-{run}"
    target.mkdir(parents=True, exist_ok=False)
    entries: list[dict[str, Any]] = []

    index: dict[str, Any] = {"schema": SCHEMA, "groups": {}}
    if index_path().exists():
        try:
            index = json.loads(index_path().read_text(encoding="utf-8"))
        except ValueError:
            index = {"schema": SCHEMA, "groups": {}}
    index.setdefault("groups", {})

    for merge in report["merges"]:
        result["kept"].append(merge["keep"])
        index["groups"][merge["sha256"]] = {
            "canonical": merge["keep"],
            "component": merge["keep"].split("_")[1] if "_" in merge["keep"] else "",
            "superseded": merge["duplicates"],
            "updated": now.isoformat(),
        }
        for name in merge["duplicates"]:
            source = spool_dir() / name
            if not source.exists():
                continue
            destination = target / name
            shutil.move(str(source), destination)
            entries.append(
                {
                    "original": name,
                    "archive": name,
                    "bytes": destination.stat().st_size,
                    "sha256": _sha256(destination),
                    "canonical": merge["keep"],
                    "essence_sha256": merge["sha256"],
                }
            )
            result["archived"] += 1

    manifest = {
        "created_at": now.isoformat(),
        "reason": reason,
        "actor": ACTOR,
        "spool_dir": str(spool_dir()),
        "before": report["archives"],
        "after": report["archives"] - result["archived"],
        "archived": entries,
        "dangling": report["dangling"],
        "unreadable": report["unreadable"],
    }
    manifest_path = target / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    index_path().parent.mkdir(parents=True, exist_ok=True)
    index_blob = json.dumps(index, indent=2, sort_keys=True) + "\n"
    index_path().write_text(index_blob, encoding="utf-8")

    receipt = {
        "schema": SCHEMA,
        "id": run,
        "actor": ACTOR,
        "action": "compact",
        "at": now.isoformat(),
        "reason": reason,
        "before": {"archives": report["archives"], "groups": report["groups"]},
        "after": {"archives": manifest["after"]},
        "manifest": str(manifest_path),
        "index": str(index_path()),
        "index_sha256": hashlib.sha256(index_blob.encode("utf-8")).hexdigest(),
        "archived": entries,
    }
    receipt_path = target / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    result["after"] = manifest["after"]
    result["archive"] = str(target)
    result["receipt"] = str(receipt_path)
    result["index"] = str(index_path())
    return result


def detangle() -> dict[str, Any]:
    """Report archives or index entries whose references no longer resolve."""
    report = plan()
    missing_canonical: list[dict[str, str]] = []
    if index_path().exists():
        try:
            index = json.loads(index_path().read_text(encoding="utf-8"))
        except ValueError:
            index = {}
        for digest, entry in (index.get("groups") or {}).items():
            canonical = str(entry.get("canonical") or "")
            if canonical and not (spool_dir() / canonical).exists():
                missing_canonical.append(
                    {"essence_sha256": digest, "canonical": canonical}
                )
    return {
        "schema": SCHEMA,
        "action": "detangle",
        "archives": report["archives"],
        "dangling_backups": report["dangling"],
        "missing_canonical": missing_canonical,
        "unreadable": report["unreadable"],
        "index": str(index_path()),
    }

