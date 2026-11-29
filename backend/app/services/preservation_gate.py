"""Preservation gate — source removal fails closed.

A source may only be removed when an exact-byte copy is committed to the
Vault history and an independently verified restore receipt covers every
item being deleted. Feed activity receipts never authorise removal, and
protected source classes (contacts) are never deleted.

Spec: docs/plans/VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md
("Legacy spool_archive ... make source removal fail closed").
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.services.vault_history import (
    VaultHistoryError,
    VaultHistoryStore,
    canonical_json,
    safe_relative_path,
    sha256_bytes,
    uuid7,
)

log = logging.getLogger("ucore.preservation_gate")

RECEIPT_KIND = "preservation.verified"
PROTECTED_SOURCE_KINDS = frozenset({"contacts", "contact"})
_AUTHORIZING_KINDS = frozenset({RECEIPT_KIND})


class PreservationDenied(VaultHistoryError):
    """A removal was refused; the source is intact."""

    def __init__(self, reason: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail or {}


@dataclass(frozen=True)
class RemovalItem:
    relative: str
    sha256: str
    size_bytes: int
    kind: str = "file"

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.relative,
            "sha256": self.sha256,
            "size": self.size_bytes,
            "kind": self.kind,
        }


@dataclass
class GateResult:
    allowed: bool
    reason: str
    items: list[RemovalItem] = field(default_factory=list)
    receipt: dict[str, Any] | None = None
    detail: dict[str, Any] = field(default_factory=dict)
    source_root: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "source_root": self.source_root,
            "items": [item.to_dict() for item in self.items],
            "receipt": self.receipt,
            "detail": self.detail,
        }


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory(source: Path | str) -> list[RemovalItem]:
    """List files under a source without following symlinks."""
    root = Path(source).expanduser()
    if root.is_symlink():
        raise PreservationDenied("source_is_symlink", {"path": str(root)})
    if not root.exists():
        raise PreservationDenied("source_missing", {"path": str(root)})
    if root.is_file():
        return [
            RemovalItem(
                relative=root.name,
                sha256=_hash_file(root),
                size_bytes=root.stat().st_size,
            )
        ]
    items: list[RemovalItem] = []
    for current_root, dirs, files in os.walk(root, followlinks=False):
        current = Path(current_root)
        for name in list(dirs):
            if (current / name).is_symlink():
                raise PreservationDenied(
                    "symlink_in_source", {"path": str(current / name)}
                )
        for name in sorted(files):
            path = current / name
            if path.is_symlink():
                raise PreservationDenied("symlink_in_source", {"path": str(path)})
            relative = path.relative_to(root).as_posix()
            items.append(
                RemovalItem(
                    relative=safe_relative_path(relative),
                    sha256=_hash_file(path),
                    size_bytes=path.stat().st_size,
                )
            )
    return sorted(items, key=lambda item: item.relative)


def stable_source_id(root: Path | str, *, boundary: str = "user") -> str:
    resolved = str(Path(root).expanduser().resolve())
    digest = sha256_bytes(f"{boundary}:{resolved}".encode("utf-8"))
    slug = re.sub(r"[^a-z0-9]+", "-", Path(root).name.lower()).strip("-") or "source"
    return f"{slug[:24]}-{digest[:12]}"


def _restore_destination(store: VaultHistoryStore, destination_root: Path | None) -> Path:
    base = destination_root or store.staging_root
    destination = Path(base).expanduser() / f"verify-{uuid7()}"
    destination.mkdir(parents=True, exist_ok=False)
    return destination


def _write_verified(destination: Path, item: RemovalItem, data: bytes) -> None:
    target = destination / item.relative
    current = destination
    for part in item.relative.split("/")[:-1]:
        current = current / part
        if current.is_symlink():
            raise PreservationDenied("unsafe_restore_path", {"path": str(current)})
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    if sha256_bytes(target.read_bytes()) != item.sha256:
        raise PreservationDenied("restored_bytes_mismatch", {"path": item.relative})


def _now(now: float | None) -> float:
    return float(now) if now is not None else datetime.now(UTC).timestamp()


def _item_path(root: Path, item: RemovalItem) -> Path:
    """Resolve an inventory item for a single-file or directory source."""
    return root if root.is_file() else root / item.relative


def authorize_removal(
    items: list[RemovalItem],
    receipt: dict[str, Any] | None,
    *,
    store: VaultHistoryStore,
    source_root: Path | str | None = None,
    now: float | None = None,
    max_age_seconds: int | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Return (allowed, reason, detail) for an exact item set."""
    if not receipt:
        return False, "missing_preservation_receipt", {}
    kind = receipt.get("kind")
    if kind not in _AUTHORIZING_KINDS:
        return False, "receipt_kind_cannot_authorize_removal", {"kind": kind}
    if receipt.get("schema") != "ucore.preservation.receipt/1":
        return False, "receipt_schema_invalid", {}
    if str(receipt.get("store_root")) != str(store.root):
        return False, "receipt_from_another_store", {
            "receipt_store": receipt.get("store_root"),
            "store": str(store.root),
        }

    covered = [
        (entry.get("path"), entry.get("sha256"), int(entry.get("size", -1)))
        for entry in receipt.get("covers") or []
        if isinstance(entry, dict)
    ]
    expected = [(item.relative, item.sha256, item.size_bytes) for item in items]
    missing = sorted(set(expected) - set(covered))
    extra = sorted(set(covered) - set(expected))
    if missing or extra or len(covered) != len(expected):
        return False, "receipt_coverage_mismatch", {
            "missing": [list(item) for item in missing],
            "extra": [list(item) for item in extra],
        }

    verified = receipt.get("verified_restore") or {}
    destination = verified.get("destination")
    if not destination:
        return False, "missing_verified_restore", {}
    if not verified.get("independent_of_source"):
        return False, "recovery_not_independent", {}
    if source_root is not None:
        try:
            if Path(destination).resolve().is_relative_to(Path(source_root).resolve()):
                return False, "recovery_inside_source", {"destination": destination}
        except OSError:
            return False, "recovery_destination_unusable", {"destination": destination}

    max_age = (
        int(settings.preservation_max_recovery_age_seconds)
        if max_age_seconds is None
        else int(max_age_seconds)
    )
    try:
        verified_at = datetime.fromisoformat(str(verified.get("verified_at"))).timestamp()
    except (TypeError, ValueError):
        return False, "recovery_timestamp_invalid", {}
    if _now(now) - verified_at > max_age:
        return False, "recovery_evidence_stale", {
            "verified_at": verified.get("verified_at"),
            "max_age_seconds": max_age,
        }

    for commit_id in receipt.get("commit_ids") or []:
        try:
            store.payload_for(commit_id)
        except VaultHistoryError as exc:
            return False, "preserved_payload_unavailable", {
                "commit_id": commit_id,
                "error": str(exc),
            }
    for entry in receipt.get("covers") or []:
        if entry.get("kind") in PROTECTED_SOURCE_KINDS:
            return False, "protected_source_class", {"path": entry.get("path")}
    return True, "authorized", {}

def preserve_and_authorize(
    source: Path | str,
    *,
    store: VaultHistoryStore | None = None,
    boundary: str = "user",
    provider: str = "",
    destination_root: Path | str | None = None,
    now: float | None = None,
    source_kind: str = "file",
) -> GateResult:
    """Preserve exact bytes, verify an independent restore, then authorise."""
    root = Path(source).expanduser()
    if source_kind in PROTECTED_SOURCE_KINDS:
        return GateResult(
            allowed=False,
            reason="protected_source_class",
            source_root=str(root),
            detail={"source_kind": source_kind},
        )
    store = store or VaultHistoryStore()
    try:
        items = inventory(root)
    except PreservationDenied as exc:
        return GateResult(
            allowed=False, reason=exc.reason, detail=exc.detail, source_root=str(root)
        )
    if not items:
        return GateResult(
            allowed=True, reason="empty_source", source_root=str(root), items=[]
        )

    source_id = stable_source_id(root, boundary=boundary)
    store.register_source(source_id, boundary=boundary, provider=provider, path=root.name)
    destination = _restore_destination(
        store, Path(destination_root).expanduser() if destination_root else None
    )
    if destination.resolve().is_relative_to(root.resolve()):
        raise PreservationDenied("staging_inside_source", {"destination": str(destination)})

    commit_ids: list[str] = []
    for item in items:
        data = _item_path(root, item).read_bytes()
        if sha256_bytes(data) != item.sha256:
            return GateResult(
                allowed=False,
                reason="source_changed_during_preservation",
                items=items,
                source_root=str(root),
                detail={"path": item.relative},
            )
        captured = store.capture(
            source_id, data, path=item.relative, provider=provider, boundary=boundary
        )
        commit_ids.append(captured["commit_id"])
        _write_verified(destination, item, store.payload_for(captured["commit_id"]))

    moment = _now(now)
    receipt = {
        "schema": "ucore.preservation.receipt/1",
        "kind": RECEIPT_KIND,
        "receipt_id": uuid7(int(moment * 1000)),
        "created_at": datetime.fromtimestamp(moment, tz=UTC).isoformat(),
        "store_root": str(store.root),
        "source_id": source_id,
        "source_root": str(root),
        "commit_ids": commit_ids,
        "covers": [item.to_dict() for item in items],
        "verified_restore": {
            "destination": str(destination),
            "independent_of_source": True,
            "verified_at": datetime.fromtimestamp(moment, tz=UTC).isoformat(),
            "verifier": "vault_history",
            "verified_items": len(items),
        },
        "byte_accounting": {
            "original_bytes": sum(item.size_bytes for item in items),
            "verified_bytes": sum(item.size_bytes for item in items),
        },
    }
    store._write_receipt(receipt)
    allowed, reason, detail = authorize_removal(
        items, receipt, store=store, source_root=root, now=now
    )
    return GateResult(
        allowed=allowed,
        reason=reason,
        items=items,
        receipt=receipt,
        detail=detail,
        source_root=str(root),
    )


def remove_verified(
    source: Path | str,
    result: GateResult,
    *,
    store: VaultHistoryStore | None = None,
) -> dict[str, Any]:
    """Delete only after re-checking that nothing changed since verification."""
    root = Path(source).expanduser()
    if not result.allowed or not result.receipt:
        raise PreservationDenied(result.reason or "not_authorized")
    current = inventory(root)
    expected = [(item.relative, item.sha256, item.size_bytes) for item in result.items]
    observed = [(item.relative, item.sha256, item.size_bytes) for item in current]
    if expected != observed:
        raise PreservationDenied(
            "source_changed_since_verification",
            {"expected": len(expected), "observed": len(observed)},
        )
    store = store or VaultHistoryStore(root=result.receipt.get("store_root"))
    allowed, reason, detail = authorize_removal(
        current, result.receipt, store=store, source_root=root
    )
    if not allowed:
        raise PreservationDenied(reason, detail)

    removed_files = 0
    reclaimed = 0
    for item in current:
        path = (root / item.relative) if root.is_dir() else root
        if path.is_symlink():
            raise PreservationDenied("symlink_in_source", {"path": str(path)})
        resolved = path.resolve()
        if not resolved.is_relative_to(root.resolve()):
            raise PreservationDenied("removal_outside_source", {"path": str(path)})
        reclaimed += path.stat().st_size
        path.unlink()
        removed_files += 1

    removed_dirs = 0
    if root.is_dir():
        for current_root, dirs, _files in os.walk(root, topdown=False, followlinks=False):
            directory = Path(current_root)
            for name in dirs:
                candidate = directory / name
                if candidate.is_symlink():
                    continue
                try:
                    candidate.rmdir()
                    removed_dirs += 1
                except OSError:
                    continue
        try:
            root.rmdir()
            removed_dirs += 1
        except OSError:
            pass
    return {
        "removed_files": removed_files,
        "removed_dirs": removed_dirs,
        "reclaimed_bytes": reclaimed,
        "receipt_id": result.receipt.get("receipt_id"),
    }

