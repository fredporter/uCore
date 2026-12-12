"""Compact and detangle Spool archives, with an index and receipts.

Owner: uCore Engineering tooling, run by the ``spool_compact`` maintenance skill.
Spool archives live in ``$UDOS_HOME/logs/spool_<component>_<timestamp>.json.gz`` and
hold one JSON record each (``component.id``, ``component.type``, ``component.version``,
``event``, ``salvaged``, ``lessons``, ``backup``, ``errors``, ``schema``).

Two archives are duplicates when their **essence** matches: component identity,
version, event, salvaged payload, lessons and schema. Timestamps, the backup path and
the error list are excluded, because they differ between otherwise identical
archives. The earliest archive in a group survives (``(timestamp, filename)`` order,
so equal timestamps still pick one deterministic keeper); the rest move to
``$UDOS_HOME/flow/archive/spool-compact-<run>/`` with a sha256 manifest and receipt,
and ``$UDOS_HOME/spool/index.json`` records the group so a superseded name resolves
to its canonical archive. Every removal is recorded with its sha256 and archive
path in the manifest, the receipt and the index entry (``archives[]`` lists each
removal; the entry-level ``archive_path``/``sha256`` name the most recent one).
Re-runs union superseded names into the index instead of overwriting them, and a
corrupt index refuses the run before anything moves.

``detangle`` reports archives whose recorded backup path no longer exists, index
entries whose canonical file is gone, superseded archives missing from their run
archive, and a corrupt index. Neither function deletes anything without a receipt.

Retention: ``spool-compact-*`` archive directories are **never auto-deleted** by
this service; they stay inspectable until the operator removes them (expiry needs
a storage-admission review, not a silent prune).

Removal: delete this service, ``scripts/spool_compact.py``, its tests, the
``spool_compact`` skill (``backend/app/skills/builtin/spool_compact.py`` and its
``catalogue.json`` entry), the ``config/app-catalogue.json`` ``skill-spool_compact``
entry and the ``spool_compact`` ``DEFAULT_JOBS`` entry in
``maintenance_scheduler.py`` (plus its test pins). Then delete
``$UDOS_HOME/spool/index.json`` and any ``$UDOS_HOME/flow/archive/spool-compact-*``
directories. Nothing is auto-deleted.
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


def _component_from_name(name: str) -> str:
    """Component id from a ``spool_<component>_<rest>`` filename, content-first.

    Falls back to the filename tail minus the known suffix when the record cannot
    be read. ``keep.split("_")[1]`` was wrong for ids containing ``_``
    (``spool_my_comp_a.json.gz`` → ``my`` instead of ``my_comp``).
    """
    record = read_record(spool_dir() / name)
    component = (record or {}).get("component") or {}
    if component.get("id"):
        return str(component["id"])
    stem = name.removeprefix("spool_")
    for suffix in (".json.gz", ".json"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    return stem.rsplit("_", 1)[0] if "_" in stem else stem


def _load_index() -> tuple[dict[str, Any], str]:
    """Read the index; return ``(index, "")`` or ``({}, error)`` when corrupt."""
    path = index_path()
    if not path.exists():
        return {"schema": SCHEMA, "groups": {}}, ""
    try:
        index = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {}, f"index unreadable at {path}: {exc}"
    if not isinstance(index, dict) or not isinstance(index.get("groups", {}), dict):
        return {}, f"index corrupt at {path}: expected an object with a groups object"
    index.setdefault("schema", SCHEMA)
    index.setdefault("groups", {})
    return index, ""


def _group_records(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalise an index group, synthesising ``archives[]`` for legacy entries."""
    archives = [
        dict(item)
        for item in (entry.get("archives") or [])
        if isinstance(item, dict) and item.get("superseded")
    ]
    if not archives:
        for name in entry.get("superseded") or []:
            archives.append(
                {
                    "superseded": str(name),
                    "archive_path": str(entry.get("archive_path") or ""),
                    "sha256": str(entry.get("sha256") or ""),
                }
            )
    return archives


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
            {
                "path": path,
                "timestamp": str(record.get("timestamp") or ""),
                "component": str((record.get("component") or {}).get("id") or ""),
            }
        )
        backup = record.get("backup")
        if backup and not Path(str(backup)).expanduser().exists():
            dangling.append({"archive": path.name, "backup": str(backup)})
    merges = []
    for digest, members in groups.items():
        if len(members) < 2:
            continue
        # Earliest survives; equal timestamps break deterministically by filename
        # (flow_prune._sort_key precedent), never by glob/discovery order.
        ordered = sorted(
            members, key=lambda item: (item["timestamp"], item["path"].name)
        )
        merges.append(
            {
                "sha256": digest,
                "keep": ordered[0]["path"].name,
                "component": ordered[0]["component"],
                "duplicates": [item["path"].name for item in ordered[1:]],
                "count": len(ordered) - 1,
            }
        )
    merges.sort(key=lambda item: (-item["count"], item["keep"]))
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
        "index": str(index_path()),
    }
    if not report["groups"]:
        result["after"] = report["archives"]
        return result

    # Refuse before moving anything when the index it must update is corrupt;
    # silently starting a fresh index would orphan every prior superseded name.
    index, index_error = _load_index()
    if index_error:
        raise SpoolCompactError(index_error)

    now = datetime.now(tz=UTC)
    run = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    target = archive_root() / f"spool-compact-{run}"
    target.mkdir(parents=True, exist_ok=False)
    entries: list[dict[str, Any]] = []

    for merge in report["merges"]:
        result["kept"].append(merge["keep"])
        prior = index["groups"].get(merge["sha256"]) or {}
        records = _group_records(prior)
        seen = {item["superseded"] for item in records}
        for name in merge["duplicates"]:
            source = spool_dir() / name
            if not source.exists():
                continue
            # Hash before the move; verify after, so a torn copy is caught now,
            # while the receipt can still refuse to bless it.
            before_hash = _sha256(source)
            destination = target / name
            shutil.move(str(source), destination)
            after_hash = _sha256(destination)
            if after_hash != before_hash:
                raise SpoolCompactError(
                    f"archive copy hash mismatch for {name}: "
                    f"{before_hash} != {after_hash} at {destination}"
                )
            entry = {
                "original": name,
                "archive": name,
                "archive_path": str(destination),
                "bytes": destination.stat().st_size,
                "sha256": after_hash,
                "canonical": merge["keep"],
                "essence_sha256": merge["sha256"],
            }
            entries.append(entry)
            result["archived"] += 1
            if name not in seen:
                records.append(
                    {
                        "superseded": name,
                        "archive_path": str(destination),
                        "sha256": after_hash,
                    }
                )
                seen.add(name)
        index["groups"][merge["sha256"]] = {
            "canonical": merge["keep"],
            "component": merge.get("component")
            or _component_from_name(merge["keep"]),
            "superseded": [item["superseded"] for item in records],
            "archives": records,
            "archive_path": records[-1]["archive_path"] if records else "",
            "sha256": records[-1]["sha256"] if records else "",
            "updated": now.isoformat(),
        }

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
    missing_archives: list[dict[str, str]] = []
    index, index_error = _load_index()
    groups = index.get("groups") or {}
    for digest in sorted(groups):
        entry = groups[digest]
        if not isinstance(entry, dict):
            continue
        canonical = str(entry.get("canonical") or "")
        if canonical and not (spool_dir() / canonical).exists():
            missing_canonical.append(
                {"essence_sha256": digest, "canonical": canonical}
            )
        for record in _group_records(entry):
            recorded = str(record.get("archive_path") or "")
            if not recorded:
                continue
            if not Path(recorded).expanduser().exists():
                missing_archives.append(
                    {
                        "essence_sha256": digest,
                        "superseded": str(record.get("superseded") or ""),
                        "archive_path": recorded,
                    }
                )
    return {
        "schema": SCHEMA,
        "action": "detangle",
        "archives": report["archives"],
        "dangling_backups": report["dangling"],
        "missing_canonical": missing_canonical,
        "missing_archives": missing_archives,
        "index_error": index_error,
        "unreadable": report["unreadable"],
        "index": str(index_path()),
    }

