"""Shared artifact primitives for anything uCore installs.

One owner for the boring parts every installer needs: hashing bytes, writing JSON
so a reader never sees half a file, refusing a destination that lives inside the
repository, the Vault or canon, and the retain/restore pair that makes a rollback
restore real bytes instead of flipping a pointer.

The knowledge edition installer keeps its own copy of these helpers today. It is
not edited from here: ``backend/app/knowledge/editions.py`` is the K03 surface and
its next touch should delegate to this module rather than keep two copies alive.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence

CHUNK_BYTES = 1 << 20


class ArtifactRootRefused(PermissionError):
    """Raised when a staging or install root is not a permitted destination."""


class ArtifactVerificationFailed(ValueError):
    """Raised when retained or installed bytes do not match their recorded digest."""


def sha256_bytes(data: bytes) -> str:
    """Return the sha256 of ``data`` as lowercase hex."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    """Return the sha256 of a file's bytes as lowercase hex."""
    digest = hashlib.sha256()
    with Path(path).expanduser().open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json_atomic(target: str | Path, payload: dict[str, Any]) -> None:
    """Write JSON through a temp file plus ``os.replace``; readers never see a partial file."""
    destination = Path(target).expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=str(destination.parent),
        prefix=f".{destination.name}.",
        suffix=".tmp",
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, destination)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


def is_within(path: str | Path, root: str | Path) -> bool:
    """Return whether a resolved path is ``root`` itself or one of its descendants."""
    try:
        Path(path).expanduser().resolve().relative_to(Path(root).expanduser().resolve())
    except ValueError:
        return False
    return True


def refuse_unsafe_root(
    path: str | Path,
    guarded_roots: Iterable[tuple[str, str | Path]],
    *,
    kind: str,
) -> Path:
    """Resolve ``path`` and refuse it when it sits inside one of ``guarded_roots``.

    ``guarded_roots`` is ``(label, root)`` pairs so the refusal names the place it
    protected, for example ``install root: refusing /…/uCore/apps inside the
    repository``.
    """
    resolved = Path(path).expanduser().resolve()
    for label, root in guarded_roots:
        if is_within(resolved, Path(root).expanduser()):
            raise ArtifactRootRefused(f"{kind}: refusing {resolved} inside {label}")
    return resolved


def retain_previous(
    source_root: str | Path,
    retained_root: str | Path,
    files: Sequence[dict[str, Any]],
) -> list[str]:
    """Copy recorded files from a live tree into a retained tree.

    Only files the caller recorded are copied, and a copy that already matches its
    digest is left alone. Returns the relative paths that are now retained.
    """
    source = Path(source_root).expanduser()
    target_root = Path(retained_root).expanduser()
    retained: list[str] = []
    for entry in files:
        if not isinstance(entry, dict):
            continue
        rel_path = entry.get("path")
        expected = entry.get("sha256")
        if not isinstance(rel_path, str) or not rel_path:
            continue
        origin = (source / rel_path).resolve()
        if not is_within(origin, source) or not origin.is_file():
            continue
        destination = target_root / rel_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_file() and sha256_file(destination) == expected:
            retained.append(rel_path)
            continue
        destination.write_bytes(origin.read_bytes())
        retained.append(rel_path)
    return retained


def restore_previous(
    retained_root: str | Path,
    destination: str | Path,
    files: Sequence[dict[str, Any]],
) -> list[str]:
    """Copy retained bytes back onto a destination, verifying every file first.

    Nothing is written until every retained file has been re-hashed, so a refused
    restore never half-applies.
    """
    retained = Path(retained_root).expanduser().resolve()
    target_root = Path(destination).expanduser()
    staged: list[tuple[str, bytes]] = []
    for entry in files:
        if not isinstance(entry, dict):
            continue
        rel_path = entry.get("path")
        expected = entry.get("sha256")
        if not isinstance(rel_path, str) or not rel_path or not isinstance(expected, str):
            raise ArtifactVerificationFailed(f"files: malformed entry {rel_path!r}")
        origin = (retained / rel_path).resolve()
        if not is_within(origin, retained) or not origin.is_file():
            raise ArtifactVerificationFailed(f"{rel_path}: retained file is missing")
        data = origin.read_bytes()
        if sha256_bytes(data) != expected:
            raise ArtifactVerificationFailed(
                f"{rel_path}: retained bytes do not match the recorded digest"
            )
        staged.append((rel_path, data))

    restored: list[str] = []
    for rel_path, data in staged:
        target = target_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        restored.append(rel_path)
    return restored
