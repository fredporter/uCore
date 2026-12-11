"""Durable Snackbar Inbox store (ac963 S1).

Originals are staged independently of any Binder under the settings-resolved
``UDOS_HOME`` (``data/inbox/<owner>/<item_id>/``) so they survive reload and
restart. The owning profile is always server-derived
(``execution_authority.active_profile``); callers never choose it. Each item
keeps its original bytes untouched, a SHA-256 checksum, lifecycle state, an
optional bounded local preview, and run/Binder links once a reviewed recipe
or an explicit attach records them.

Storage decision record (sprint S2 / ac963 Q2): location
``$UDOS_HOME/data/inbox/<owner>/``; retention until explicit Binder-attach or
manual discard (no auto-delete in v1); text-decodable types only; per-file
size cap and preview character cap below. Removal is ``discard_item`` (manual
delete of the item directory) - there is no background reaper in v1.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings

log = logging.getLogger("ucore.inbox_store")

MAX_FILE_BYTES = 10 * 1024 * 1024
PREVIEW_MAX_CHARS = 200_000
SUPPORTED_EXTENSIONS = frozenset({".md", ".txt", ".html", ".htm", ".csv", ".json"})

_ITEM_ID = re.compile(r"^inb-[A-Za-z0-9-]{8,64}$")
_OWNER_SAFE = re.compile(r"[^A-Za-z0-9._-]")


class InboxRejected(ValueError):
    """One staged file was refused; ``reason`` is a stable machine code."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


def _safe_owner(owner: str) -> str:
    cleaned = _OWNER_SAFE.sub("_", str(owner or "")).strip("._") or "default"
    return cleaned[:128]


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^\w.\-\s]", "_", str(name or "")).strip()
    return cleaned or "document.bin"


def _now() -> str:
    return datetime.now(UTC).isoformat()


class InboxStore:
    """Profile-scoped staging for dropped files awaiting review."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else settings.udos_home / "data" / "inbox"

    def _owner_dir(self, owner: str) -> Path:
        return self.root / _safe_owner(owner)

    def _item_dir(self, owner: str, item_id: str) -> Path | None:
        if not _ITEM_ID.match(str(item_id or "")):
            return None
        return self._owner_dir(owner) / item_id

    def original_path(self, record: dict[str, Any]) -> Path:
        return self._owner_dir(record["owner"]) / record["item_id"] / record["stored_name"]

    def preview_path(self, record: dict[str, Any]) -> Path:
        return self._owner_dir(record["owner"]) / record["item_id"] / "preview.md"

    def add_item(self, owner: str, *, file_name: str, content_bytes: bytes, source: str = "snackbar") -> dict[str, Any]:
        """Stage one original; raise :class:`InboxRejected` per-file on refusal."""
        name = safe_filename(file_name)
        suffix = Path(name).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise InboxRejected("unsupported_type", f"Unsupported file type '{suffix or '(none)'}'; accepted: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
        if not content_bytes:
            raise InboxRejected("empty_file", "File is empty")
        if len(content_bytes) > MAX_FILE_BYTES:
            raise InboxRejected("oversize", f"File is {len(content_bytes)} bytes; limit is {MAX_FILE_BYTES}")
        sha256 = hashlib.sha256(content_bytes).hexdigest()
        item_id = f"inb-{uuid.uuid4().hex[:16]}"
        item_dir = self._owner_dir(owner) / item_id
        item_dir.mkdir(parents=True, exist_ok=False)
        stored_name = f"original-{name}"
        (item_dir / stored_name).write_bytes(content_bytes)
        record: dict[str, Any] = {
            "item_id": item_id,
            "owner": _safe_owner(owner),
            "file_name": name,
            "stored_name": stored_name,
            "source": str(source or "snackbar")[:64],
            "sha256": sha256,
            "size_bytes": len(content_bytes),
            "status": "staged",
            "created_at": _now(),
            "updated_at": _now(),
            "preview_ref": None,
            "preview_sha256": None,
            "preview_writes": 0,
            "run_id": None,
            "binder_id": None,
            "binder_doc_id": None,
            "attach_receipt": None,
            "error": None,
        }
        self._write_meta(record)
        log.info("Staged inbox item %s (%s, %d bytes)", item_id, name, len(content_bytes))
        return record

    def add_files(self, owner: str, files: list[tuple[str, bytes]], *, source: str = "snackbar") -> list[dict[str, Any]]:
        """Stage a batch; one refusal never fails its siblings."""
        results: list[dict[str, Any]] = []
        for file_name, content in files:
            try:
                record = self.add_item(owner, file_name=file_name, content_bytes=content, source=source)
                results.append({"file_name": record["file_name"], "status": "staged", "item": record})
            except InboxRejected as exc:
                results.append({"file_name": safe_filename(file_name), "status": "rejected", "reason": exc.reason, "error": exc.message})
        return results

    def _read_meta(self, item_dir: Path) -> dict[str, Any] | None:
        meta = item_dir / "meta.json"
        if not meta.is_file():
            return None
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def get_item(self, owner: str, item_id: str) -> dict[str, Any] | None:
        """Fetch one item inside its owner's boundary (cross-profile -> None)."""
        item_dir = self._item_dir(owner, item_id)
        return self._read_meta(item_dir) if item_dir is not None else None

    def list_items(self, owner: str) -> list[dict[str, Any]]:
        directory = self._owner_dir(owner)
        if not directory.is_dir():
            return []
        records = [r for child in sorted(directory.iterdir()) if child.is_dir() and (r := self._read_meta(child)) is not None]
        records.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
        return records

    def verify_checksum(self, record: dict[str, Any]) -> bool:
        path = self.original_path(record)
        return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == record.get("sha256")

    def read_original(self, record: dict[str, Any]) -> bytes:
        return self.original_path(record).read_bytes()

    def read_preview(self, record: dict[str, Any]) -> str | None:
        path = self.preview_path(record)
        return path.read_text(encoding="utf-8") if path.is_file() else None

    def _write_meta(self, record: dict[str, Any]) -> None:
        item_dir = self._owner_dir(record["owner"]) / record["item_id"]
        item_dir.mkdir(parents=True, exist_ok=True)
        tmp = item_dir / "meta.json.tmp"
        tmp.write_text(json.dumps(record, indent=2), encoding="utf-8")
        tmp.replace(item_dir / "meta.json")

    def update_item(self, owner: str, item_id: str, **fields: Any) -> dict[str, Any] | None:
        record = self.get_item(owner, item_id)
        if record is None:
            return None
        record.update(fields)
        record["updated_at"] = _now()
        self._write_meta(record)
        return record

    def write_preview(self, owner: str, item_id: str, preview_text: str) -> dict[str, Any] | None:
        """Idempotently write the bounded preview; replay reuses one write."""
        record = self.get_item(owner, item_id)
        if record is None:
            return None
        bounded = preview_text[:PREVIEW_MAX_CHARS]
        preview_sha = hashlib.sha256(bounded.encode("utf-8")).hexdigest()
        if record.get("preview_sha256") == preview_sha and self.preview_path(record).is_file():
            return record
        self.preview_path(record).write_text(bounded, encoding="utf-8")
        record["preview_ref"] = f"preview:{item_id}:{record['sha256'][:12]}"
        record["preview_sha256"] = preview_sha
        record["preview_writes"] = int(record.get("preview_writes") or 0) + 1
        record["status"] = "preview_ready"
        record["error"] = None
        record["updated_at"] = _now()
        self._write_meta(record)
        return record

    def discard_item(self, owner: str, item_id: str) -> bool:
        """Manual removal (the v1 retention procedure): delete the item directory."""
        item_dir = self._item_dir(owner, item_id)
        if item_dir is None or not item_dir.is_dir():
            return False
        shutil.rmtree(item_dir)
        return True


def public_item(record: dict[str, Any]) -> dict[str, Any]:
    """Project a record for API responses - opaque ids, no staging paths."""
    return {
        "item_id": record["item_id"],
        "file_name": record["file_name"],
        "source": record.get("source"),
        "sha256": record.get("sha256"),
        "size_bytes": record.get("size_bytes"),
        "status": record.get("status"),
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
        "preview_ref": record.get("preview_ref"),
        "run_id": record.get("run_id"),
        "binder_id": record.get("binder_id"),
        "error": record.get("error"),
    }
