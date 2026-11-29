"""Vault history — content-addressed commits, dedup and selective compression.

Vault boundary layout (authoritative, user-visible)::

    <vault_root>/Memory/Archive/History/
      sources.json
      refs/<source_id>.json
      commits/<uuid7>.json
      objects/sha256/<aa>/<sha256>
      dedup/<source_id>/<parent|root>/<sha256>.json
      receipts/<uuid7>.json
      divergences/<uuid7>.json
      .staging/<uuid7>/

Objects are addressed by the SHA-256 of the original bytes, so a repeated
payload adds no bytes. The envelope is self-describing::

    b"UCH1" | codec(1: 0=raw, 1=zlib) | original_size(u64) | payload

A commit is written before its ref advances; a crash can leave an orphan
object or commit, never a head that points at a missing payload.

Spec: docs/plans/VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
import zlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

from app.core.settings import settings

log = logging.getLogger("ucore.vault_history")

COMMIT_SCHEMA = "ucore.vault.commit/1"
REF_SCHEMA = "ucore.vault.ref/1"
SOURCE_SCHEMA = "ucore.vault.sources/1"
RECEIPT_SCHEMA = "ucore.preservation.receipt/1"

OBJECT_MAGIC = b"UCH1"
CODEC_RAW = 0
CODEC_ZLIB = 1
CODEC_NAMES = {CODEC_RAW: "raw", CODEC_ZLIB: "zlib"}
CODEC_VALUES = {name: value for value, name in CODEC_NAMES.items()}

SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_UNSET = object()


class VaultHistoryError(Exception):
    """Base error for history operations."""


class HistoryDivergence(VaultHistoryError):
    """The ref head changed since the caller's expected parent."""

    def __init__(self, source_id: str, expected: str | None, current: str | None) -> None:
        super().__init__(
            f"history diverged for {source_id}: expected {expected}, current {current}"
        )
        self.source_id = source_id
        self.expected = expected
        self.current = current


class PreservationRefusal(VaultHistoryError):
    """A destructive request would remove preserved history."""


class HistoryCorrupt(VaultHistoryError):
    """A stored object, commit or ref failed verification."""


class StorageAdmissionBlocked(VaultHistoryError):
    """Storage admission refused the write."""

    def __init__(self, decision: Any) -> None:
        super().__init__(decision.binding_constraint or "storage blocked")
        self.decision = decision


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=UTC).isoformat()


_UUID_LOCK = threading.Lock()
_UUID_STATE = {"ms": 0, "seq": 0}


def uuid7(now_ms: int | None = None) -> str:
    """RFC 9562 version-7 UUID with a monotonic tail inside one process."""
    moment = int(time.time() * 1000) if now_ms is None else int(now_ms)
    with _UUID_LOCK:
        if moment <= _UUID_STATE["ms"]:
            moment = _UUID_STATE["ms"]
            _UUID_STATE["seq"] += 1
            if _UUID_STATE["seq"] > 0xFFF:
                moment += 1
                _UUID_STATE["seq"] = 0
        else:
            _UUID_STATE["seq"] = secrets.randbits(8)
        _UUID_STATE["ms"] = moment
        sequence = _UUID_STATE["seq"]
    value = (
        (moment & ((1 << 48) - 1)) << 80
        | 0x7 << 76
        | (sequence & 0xFFF) << 64
        | 0b10 << 62
        | secrets.randbits(62)
    )
    return str(uuid.UUID(int=value))


def uuid7_millis(value: str) -> int:
    return uuid.UUID(value).int >> 80


def safe_relative_path(value: str) -> str:
    """Reject absolute, traversal, NUL and Windows-style paths."""
    if not isinstance(value, str) or not value:
        raise VaultHistoryError("path must be a non-empty string")
    if "\x00" in value:
        raise VaultHistoryError("path must not contain NUL")
    if "\\" in value:
        raise VaultHistoryError("path must use forward slashes")
    if value.startswith(("/", "~")) or re.match(r"^[A-Za-z]:", value):
        raise VaultHistoryError("path must be relative")
    parts = [part for part in value.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise VaultHistoryError("path must not traverse outside its root")
    return "/".join(parts)

def encode_object(data: bytes, *, min_saving_bytes: int = 64) -> tuple[bytes, str]:
    header = len(data).to_bytes(8, "big")
    raw = OBJECT_MAGIC + bytes([CODEC_RAW]) + header + data
    compressed = zlib.compress(data, 9)
    packed = OBJECT_MAGIC + bytes([CODEC_ZLIB]) + header + compressed
    if len(packed) + max(0, min_saving_bytes) < len(raw):
        return packed, "zlib"
    return raw, "raw"


def decode_object(blob: bytes) -> tuple[bytes, str]:
    if len(blob) < 13 or blob[:4] != OBJECT_MAGIC:
        raise HistoryCorrupt("object envelope is not UCH1")
    codec = blob[4]
    if codec not in CODEC_NAMES:
        raise HistoryCorrupt(f"unknown object codec {codec}")
    expected = int.from_bytes(blob[5:13], "big")
    payload = blob[13:]
    if codec == CODEC_ZLIB:
        try:
            payload = zlib.decompress(payload)
        except zlib.error as exc:
            raise HistoryCorrupt(f"object payload is not valid zlib: {exc}") from exc
    if len(payload) != expected:
        raise HistoryCorrupt(
            f"object length {len(payload)} does not match declared {expected}"
        )
    return payload, CODEC_NAMES[codec]


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    with temp.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
    try:
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except OSError:
        pass


def default_history_root() -> Path:
    return Path(settings.vault_root) / "Memory" / "Archive" / "History"


def default_staging_root() -> Path:
    return Path(settings.udos_home) / "runtime" / "vault-history-staging"


def default_index_path() -> Path:
    return Path(settings.data_dir) / "vault_history_index.sqlite3"
class VaultHistoryStore:
    """One authoritative history per source inside an authorized boundary."""

    def __init__(
        self,
        root: Path | str | None = None,
        *,
        staging_root: Path | str | None = None,
        index_path: Path | str | None = None,
        clock: Any = None,
        admission: Any = None,
        min_saving_bytes: int | None = None,
    ) -> None:
        self._root = Path(root).expanduser() if root is not None else None
        self._staging_root = (
            Path(staging_root).expanduser() if staging_root is not None else None
        )
        self._index_path = Path(index_path).expanduser() if index_path is not None else None
        self._clock = clock or (lambda: datetime.now(UTC).timestamp())
        self.admission = admission
        self._min_saving = min_saving_bytes
        self._lock = threading.RLock()

    # ── paths ────────────────────────────────────────────────────────────
    @property
    def root(self) -> Path:
        return self._root if self._root is not None else default_history_root()

    @property
    def staging_root(self) -> Path:
        return (
            self._staging_root
            if self._staging_root is not None
            else default_staging_root()
        )

    @property
    def index_path(self) -> Path:
        return self._index_path if self._index_path is not None else default_index_path()

    @property
    def min_saving_bytes(self) -> int:
        if self._min_saving is not None:
            return int(self._min_saving)
        return max(0, int(settings.history_compression_min_saving_bytes))

    def _object_path(self, payload_sha: str) -> Path:
        return self.root / "objects" / "sha256" / payload_sha[:2] / payload_sha

    def _commit_path(self, commit_id: str) -> Path:
        return self.root / "commits" / f"{commit_id}.json"

    def _ref_path(self, source_id: str) -> Path:
        return self.root / "refs" / f"{source_id}.json"

    # ── sources and refs ─────────────────────────────────────────────────
    def register_source(
        self,
        source_id: str,
        *,
        boundary: str = "user",
        provider: str = "",
        path: str = "",
    ) -> dict[str, Any]:
        self._validate_source_id(source_id)
        self._ensure()
        with self._lock:
            registry = self._load_sources()
            entry = registry["sources"].get(source_id, {})
            entry.update(
                {
                    "source_id": source_id,
                    "boundary": entry.get("boundary", boundary),
                    "provider": provider or entry.get("provider", ""),
                    "path": path or entry.get("path", ""),
                    "created_at": entry.get("created_at") or _iso(self._clock()),
                }
            )
            registry["sources"][source_id] = entry
            _write_atomic(self.root / "sources.json", canonical_json(registry) + b"\n")
            return entry

    def _load_sources(self) -> dict[str, Any]:
        path = self.root / "sources.json"
        if not path.is_file():
            return {"schema": SOURCE_SCHEMA, "sources": {}}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HistoryCorrupt(f"sources registry is unreadable: {path}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("sources"), dict):
            raise HistoryCorrupt("sources registry has the wrong shape")
        return data

    def head(self, source_id: str) -> dict[str, Any] | None:
        self._validate_source_id(source_id)
        path = self._ref_path(source_id)
        if not path.is_file():
            return None
        try:
            ref = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HistoryCorrupt(f"ref is unreadable for {source_id}: {exc}") from exc
        if ref.get("schema") != REF_SCHEMA or not ref.get("head"):
            raise HistoryCorrupt(f"ref has the wrong shape for {source_id}")
        return ref

    def _advance_ref(
        self,
        source_id: str,
        expected_parent: str | None,
        commit_id: str,
        commit_sha: str,
    ) -> dict[str, Any]:
        current = self.head(source_id)
        current_head = current["head"] if current else None
        if current_head != expected_parent:
            raise HistoryDivergence(source_id, expected_parent, current_head)
        ref = {
            "schema": REF_SCHEMA,
            "source_id": source_id,
            "head": commit_id,
            "head_sha256": commit_sha,
            "generation": (current["generation"] if current else 0) + 1,
            "updated_at": _iso(self._clock()),
        }
        _write_atomic(self._ref_path(source_id), canonical_json(ref) + b"\n")
        return ref

    def _dedup_path(self, source_id: str, parent: str | None, payload_sha: str) -> Path:
        return self.root / "dedup" / source_id / (parent or "root") / f"{payload_sha}.json"

    def _ensure(self) -> None:
        for folder in ("commits", "refs", "receipts", "divergences", "objects/sha256"):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        self.staging_root.mkdir(parents=True, exist_ok=True)
        (self.root / ".staging").mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _validate_source_id(source_id: str) -> str:
        if not SOURCE_ID_RE.match(source_id or ""):
            raise VaultHistoryError(
                "source_id must be 1-64 lowercase alphanumerics, dot, dash or underscore"
            )
        return source_id

    # ── commits ──────────────────────────────────────────────────────────
    def read_commit(self, commit_id: str, *, verify: bool = True) -> dict[str, Any]:
        path = self._commit_path(commit_id)
        if not path.is_file():
            raise HistoryCorrupt(f"commit not found: {commit_id}")
        try:
            envelope = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HistoryCorrupt(f"commit is unreadable: {commit_id}: {exc}") from exc
        commit = envelope.get("commit")
        digest = envelope.get("commit_sha256")
        if not isinstance(commit, dict) or not isinstance(digest, str):
            raise HistoryCorrupt(f"commit file has the wrong shape: {commit_id}")
        if commit.get("schema") != COMMIT_SCHEMA:
            raise HistoryCorrupt(f"commit schema mismatch: {commit_id}")
        if commit.get("id") != commit_id:
            raise HistoryCorrupt(f"commit id mismatch: {commit_id}")
        if verify and sha256_bytes(canonical_json(commit)) != digest:
            raise HistoryCorrupt(f"commit digest mismatch: {commit_id}")
        return commit

    def _write_commit(self, commit: dict[str, Any]) -> str:
        digest = sha256_bytes(canonical_json(commit))
        payload = canonical_json({"commit": commit, "commit_sha256": digest})
        _write_atomic(self._commit_path(commit["id"]), payload + b"\n")
        return digest

    def payload_for(self, commit_id: str) -> bytes:
        commit = self.read_commit(commit_id)
        sha = commit["payload_sha256"]
        path = self._object_path(sha)
        if not path.is_file():
            raise HistoryCorrupt(f"object missing for commit {commit_id}: {sha}")
        data, _codec = decode_object(path.read_bytes())
        if sha256_bytes(data) != sha:
            raise HistoryCorrupt(f"object digest mismatch: {sha}")
        if len(data) != int(commit.get("original_bytes", -1)):
            raise HistoryCorrupt(f"object length mismatch: {sha}")
        return data

    def commits(
        self, source_id: str, *, from_head: str | None = None, limit: int = 1000
    ) -> list[dict[str, Any]]:
        """Walk parents from the head and return oldest-first."""
        ref = None if from_head else self.head(source_id)
        cursor = from_head or (ref["head"] if ref else None)
        chain: list[dict[str, Any]] = []
        seen: set[str] = set()
        while cursor and len(chain) < limit:
            if cursor in seen:
                raise HistoryCorrupt(f"commit cycle detected at {cursor}")
            seen.add(cursor)
            commit = self.read_commit(cursor)
            chain.append(commit)
            parents = commit.get("parents") or []
            cursor = parents[0] if parents else None
        chain.reverse()
        return chain

    def _dedup_lookup(
        self, source_id: str, parent: str | None, payload_sha: str
    ) -> dict[str, Any] | None:
        path = self._dedup_path(source_id, parent, payload_sha)
        if not path.is_file():
            return None
        try:
            pointer = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        commit_id = pointer.get("commit_id")
        if not commit_id:
            return None
        try:
            return self.read_commit(commit_id)
        except HistoryCorrupt:
            return None

    # ── capture ──────────────────────────────────────────────────────────
    def capture(
        self,
        source_id: str,
        data: bytes,
        *,
        path: str,
        provider: str = "",
        event: str = "capture",
        expected_head: Any = _UNSET,
        reverted_from: str | None = None,
        boundary: str = "user",
        note: str = "",
    ) -> dict[str, Any]:
        """Commit one payload and return its receipt.

        Duplicate replay (same source, same parent, same bytes) reuses the
        existing commit instead of adding bytes.
        """
        self._validate_source_id(source_id)
        rel = safe_relative_path(path)
        self._ensure()
        self.register_source(source_id, boundary=boundary, provider=provider, path=rel)
        payload_sha = sha256_bytes(data)

        with self._lock:
            ref = self.head(source_id)
            current = ref["head"] if ref else None
            if expected_head is not _UNSET and expected_head != current:
                raise HistoryDivergence(source_id, expected_head, current)

            if event == "capture":
                replay = self._dedup_lookup(source_id, current, payload_sha)
                if replay is not None:
                    if current != replay["id"]:
                        # A previous attempt committed the bytes but crashed
                        # before the ref advanced; finish that step now.
                        parent = (replay.get("parents") or [None])[0]
                        if parent != current:
                            raise HistoryDivergence(source_id, parent, current)
                        self._advance_ref(
                            source_id,
                            current,
                            replay["id"],
                            sha256_bytes(canonical_json(replay)),
                        )
                    return self._receipt(
                        "commit_replay",
                        source_id=source_id,
                        commit=replay,
                        deduplicated=True,
                        added_bytes=0,
                        reused_bytes=int(replay.get("stored_bytes", 0)),
                    )

            blob, codec = encode_object(data, min_saving_bytes=self.min_saving_bytes)
            projected = len(blob) + 4096
            reservations = []
            if self.admission is not None:
                decision = self.admission.admit(
                    target=self.root,
                    staging=self.staging_root,
                    projected_peak_bytes=projected,
                    staging_bytes=min(len(data), projected),
                    purpose=f"capture:{source_id}",
                )
                if not decision.allowed:
                    raise StorageAdmissionBlocked(decision)
                reservations = decision.reservations
            try:
                object_path = self._object_path(payload_sha)
                added = 0
                reused = 0
                if object_path.is_file():
                    existing, _ = decode_object(object_path.read_bytes())
                    if sha256_bytes(existing) != payload_sha:
                        raise HistoryCorrupt(f"stored object is corrupt: {payload_sha}")
                    reused = len(blob)
                else:
                    _write_atomic(object_path, blob)
                    added = len(blob)

                commit = {
                    "schema": COMMIT_SCHEMA,
                    "id": uuid7(int(self._clock() * 1000)),
                    "created_at": _iso(self._clock()),
                    "source_id": source_id,
                    "parents": [current] if current else [],
                    "payload_sha256": payload_sha,
                    "original_bytes": len(data),
                    "stored_bytes": len(blob),
                    "codec": codec,
                    "path": rel,
                    "provider": provider,
                    "event": event,
                    "reverted_from": reverted_from,
                    "note": note,
                }
                commit_sha = self._write_commit(commit)
                # The pointer is written before the ref so a crash between the
                # two is repairable by the retry path above; it never makes a
                # payload reachable that is not already committed on disk.
                _write_atomic(
                    self._dedup_path(source_id, current, payload_sha),
                    canonical_json(
                        {"commit_id": commit["id"], "commit_sha256": commit_sha}
                    )
                    + b"\n",
                )
                self._advance_ref(source_id, current, commit["id"], commit_sha)
                return self._receipt(
                    "commit",
                    source_id=source_id,
                    commit=commit,
                    deduplicated=bool(added == 0),
                    added_bytes=added,
                    reused_bytes=reused,
                )
            finally:
                for reservation in reservations:
                    self.admission.release(reservation.id)

    # ── receipts ─────────────────────────────────────────────────────────
    def _receipt(
        self,
        kind: str,
        *,
        source_id: str,
        commit: dict[str, Any],
        deduplicated: bool,
        added_bytes: int,
        reused_bytes: int,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        receipt = {
            "schema": RECEIPT_SCHEMA,
            "kind": kind,
            "receipt_id": uuid7(int(self._clock() * 1000)),
            "created_at": _iso(self._clock()),
            "store_root": str(self.root),
            "source_id": source_id,
            "commit_id": commit["id"],
            "commit_sha256": sha256_bytes(canonical_json(commit)),
            "payload_sha256": commit["payload_sha256"],
            "path": commit["path"],
            "event": commit["event"],
            "codec": commit["codec"],
            "deduplicated": deduplicated,
            "byte_accounting": {
                "original_bytes": int(commit["original_bytes"]),
                "stored_bytes": int(commit["stored_bytes"]),
                "added_bytes": int(added_bytes),
                "reused_bytes": int(reused_bytes),
                "compression_saving_bytes": max(
                    0, int(commit["original_bytes"]) - int(commit["stored_bytes"])
                ),
                "overhead_bytes": max(
                    0, int(commit["stored_bytes"]) - int(commit["original_bytes"])
                ),
            },
        }
        if extra:
            receipt.update(extra)
        self._write_receipt(receipt)
        return receipt

    def _write_receipt(self, receipt: dict[str, Any]) -> Path:
        path = self.root / "receipts" / f"{receipt['receipt_id']}.json"
        _write_atomic(path, canonical_json(receipt) + b"\n")
        return path

    # ── revert and divergence ────────────────────────────────────────────
    def revert(
        self,
        source_id: str,
        to_commit_id: str,
        *,
        reason: str = "",
        provider: str = "",
    ) -> dict[str, Any]:
        """Create a new revision that reuses an earlier payload."""
        target = self.read_commit(to_commit_id)
        if target.get("source_id") != source_id:
            raise VaultHistoryError("cannot revert across authorization boundaries")
        data = self.payload_for(to_commit_id)
        receipt = self.capture(
            source_id,
            data,
            path=target["path"],
            provider=provider or target.get("provider", ""),
            event="revert",
            reverted_from=to_commit_id,
            note=reason,
        )
        receipt["reverted_from"] = to_commit_id
        return receipt

    def resolve_divergence(
        self, source_id: str, keep_commit_id: str, *, reason: str = ""
    ) -> dict[str, Any]:
        """Resolve divergence explicitly by pinning one verified head."""
        current = self.head(source_id)
        commit = self.read_commit(keep_commit_id)
        if commit.get("source_id") != source_id:
            raise VaultHistoryError("cannot resolve with a commit from another source")
        self.payload_for(keep_commit_id)
        record = {
            "schema": "ucore.vault.divergence/1",
            "id": uuid7(int(self._clock() * 1000)),
            "source_id": source_id,
            "previous_head": current["head"] if current else None,
            "kept_head": keep_commit_id,
            "reason": reason,
            "resolved_at": _iso(self._clock()),
        }
        _write_atomic(
            self.root / "divergences" / f"{record['id']}.json",
            canonical_json(record) + b"\n",
        )
        self._advance_ref(
            source_id,
            current["head"] if current else None,
            keep_commit_id,
            sha256_bytes(canonical_json(commit)),
        )
        return record

    # ── verification ─────────────────────────────────────────────────────
    def verify_store(self) -> dict[str, Any]:
        """Check refs, commit chains and payload fixity."""
        self._ensure()
        errors: list[str] = []
        checked_commits = 0
        checked_objects: set[str] = set()
        sources = self._load_sources()["sources"]
        for source_id in sorted(sources):
            try:
                ref = self.head(source_id)
            except VaultHistoryError as exc:
                errors.append(str(exc))
                continue
            if ref is None:
                continue
            try:
                chain = self.commits(source_id)
            except VaultHistoryError as exc:
                errors.append(str(exc))
                continue
            for commit in chain:
                checked_commits += 1
                if commit["source_id"] != source_id:
                    errors.append(f"commit {commit['id']} belongs to another source")
                for parent in commit.get("parents") or []:
                    if not self._commit_path(parent).is_file():
                        errors.append(f"missing parent {parent} for {commit['id']}")
                sha = commit["payload_sha256"]
                if sha in checked_objects:
                    continue
                checked_objects.add(sha)
                try:
                    data = self.payload_for(commit["id"])
                except VaultHistoryError as exc:
                    errors.append(str(exc))
                    continue
                if sha256_bytes(data) != sha:
                    errors.append(f"payload digest mismatch {sha}")
        return {
            "schema": "ucore.vault.fixity/1",
            "status": "verified" if not errors else "degraded",
            "fixity_status": "verified" if not errors else "degraded",
            "checked_at": _iso(self._clock()),
            "checked_commits": checked_commits,
            "checked_objects": len(checked_objects),
            "errors": errors[:50],
        }

    # ── rebuildable index ────────────────────────────────────────────────
    def rebuild_index(self) -> dict[str, Any]:
        """Rebuild the searchable index from commits; never authoritative."""
        path = self.index_path
        path.parent.mkdir(parents=True, exist_ok=True)
        sources = self._load_sources()["sources"]
        rows: list[tuple[Any, ...]] = []
        for source_id in sorted(sources):
            for commit in self.commits(source_id):
                rows.append(
                    (
                        commit["source_id"],
                        commit["id"],
                        commit["created_at"],
                        commit["payload_sha256"],
                        int(commit["original_bytes"]),
                        int(commit["stored_bytes"]),
                        commit["path"],
                        commit["event"],
                        (commit.get("parents") or [None])[0],
                    )
                )
        connection = sqlite3.connect(path)
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS commits ("
                "source_id TEXT, commit_id TEXT PRIMARY KEY, created_at TEXT, "
                "payload_sha256 TEXT, original_bytes INTEGER, stored_bytes INTEGER, "
                "path TEXT, event TEXT, parent_id TEXT)"
            )
            connection.execute("DELETE FROM commits")
            connection.executemany(
                "INSERT OR REPLACE INTO commits VALUES (?,?,?,?,?,?,?,?,?)", rows
            )
            connection.commit()
        finally:
            connection.close()
        return {"schema": "ucore.vault.index/1", "path": str(path), "rows": len(rows)}

    # ── pruning guard and usage ──────────────────────────────────────────
    def prune(
        self, commit_ids: Iterable[str], *, delete_objects: bool = False
    ) -> dict[str, Any]:
        """Delete only unreferenced, verified commits.

        Pinned history, commits behind a head and payloads named by a
        preservation receipt are refused, so a quota can never be met by
        deleting preserved data.
        """
        self._ensure()
        requested = list(dict.fromkeys(commit_ids))
        pinned: set[str] = set()
        all_commits: list[dict[str, Any]] = []
        for source_id in self._load_sources()["sources"]:
            chain = self.commits(source_id)
            all_commits.extend(chain)
            pinned.update(commit["id"] for commit in chain)
        preserved = self._receipt_commit_ids()
        refused: list[dict[str, str]] = []
        deletable: list[dict[str, Any]] = []
        for commit_id in requested:
            if commit_id in pinned:
                refused.append({"commit_id": commit_id, "reason": "pinned_by_head"})
                continue
            if commit_id in preserved:
                refused.append({"commit_id": commit_id, "reason": "required_recovery_copy"})
                continue
            try:
                commit = self.read_commit(commit_id)
                self.payload_for(commit_id)
            except VaultHistoryError:
                refused.append({"commit_id": commit_id, "reason": "unverified_payload"})
                continue
            deletable.append(commit)
        if refused:
            raise PreservationRefusal(
                "refused to prune preserved history: "
                + ", ".join(f"{item['commit_id']} ({item['reason']})" for item in refused)
            )

        reclaimed = 0
        for commit in deletable:
            path = self._commit_path(commit["id"])
            reclaimed += path.stat().st_size
            path.unlink()
        if delete_objects and deletable:
            remaining = {
                commit["payload_sha256"]
                for commit in all_commits
                if commit["id"] not in {item["id"] for item in deletable}
            }
            for commit in deletable:
                sha = commit["payload_sha256"]
                if sha in remaining:
                    continue
                object_path = self._object_path(sha)
                if object_path.is_file():
                    reclaimed += object_path.stat().st_size
                    object_path.unlink()
        return {"deleted_commits": [item["id"] for item in deletable],
                "reclaimed_bytes": reclaimed}

    def _receipt_commit_ids(self) -> set[str]:
        found: set[str] = set()
        for path in (self.root / "receipts").glob("*.json"):
            try:
                receipt = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if receipt.get("kind") == "preservation.verified":
                for commit_id in receipt.get("commit_ids") or []:
                    found.add(commit_id)
                if receipt.get("commit_id"):
                    found.add(receipt["commit_id"])
        return found

    def usage(self) -> dict[str, Any]:
        object_bytes = 0
        object_count = 0
        for path in (self.root / "objects" / "sha256").rglob("*"):
            if path.is_file() and not path.is_symlink():
                object_bytes += path.stat().st_size
                object_count += 1
        commit_bytes = sum(
            path.stat().st_size
            for path in (self.root / "commits").glob("*.json")
            if path.is_file()
        )
        receipt_bytes = sum(
            path.stat().st_size
            for path in (self.root / "receipts").glob("*.json")
            if path.is_file()
        )
        return {
            "object_count": object_count,
            "object_bytes": object_bytes,
            "commit_bytes": commit_bytes,
            "receipt_bytes": receipt_bytes,
            "total_bytes": object_bytes + commit_bytes + receipt_bytes,
        }

