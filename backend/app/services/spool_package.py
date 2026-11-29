"""Portable SPOOL packages and safe UNFURL.

A package is an inspectable directory::

    spool-<source>-<kind>-<utc>.spool/
      manifest.json
      objects/<sha256>
      receipt.json

The manifest is self-contained (commits plus object descriptors) and carries a
canonical digest. Restore verifies every object, every base requirement and
every destination path before writing, stages into a sibling directory and
renames atomically into a separate destination. Nothing advances a head until
verification passes.

Spec: docs/plans/VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md
"""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.services.vault_history import (
    HistoryCorrupt,
    HistoryDivergence,
    VaultHistoryError,
    VaultHistoryStore,
    canonical_json,
    decode_object,
    safe_relative_path,
    sha256_bytes,
    uuid7,
)

MANIFEST_SCHEMA = "ucore.spool.manifest/1"
PACKAGE_FORMAT = "ucore.spool/1"
RECEIPT_KIND = "spool.export"
_OBJECT_FILE_RE = re.compile(r"^objects/([0-9a-f]{64})$")


class PackageError(VaultHistoryError):
    """Base error for package operations."""


class MissingBase(PackageError):
    """An incremental package needs a base that is not available."""

    def __init__(self, required: list[dict[str, Any]]) -> None:
        super().__init__(
            "missing base commits: " + ", ".join(item.get("commit_id", "?") for item in required)
        )
        self.required = required


class UnsafePath(PackageError):
    """A package or manifest tried to write outside its destination."""


class CorruptPackage(PackageError):
    """A package failed manifest, object or digest verification."""


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=UTC).isoformat()


def manifest_digest(manifest: dict[str, Any]) -> str:
    body = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    return sha256_bytes(canonical_json(body))


def _package_name(source_id: str, kind: str, moment: float) -> str:
    stamp = datetime.fromtimestamp(moment, tz=UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"spool-{source_id}-{kind}-{stamp}.spool"


def _reachable_ids(store: VaultHistoryStore, source_id: str, head: str) -> set[str]:
    return {commit["id"] for commit in store.commits(source_id, from_head=head)}


def build_manifest(
    store: VaultHistoryStore,
    source_id: str,
    *,
    kind: str = "complete",
    since_commit: str | None = None,
) -> dict[str, Any]:
    if kind not in {"complete", "incremental"}:
        raise PackageError("kind must be complete or incremental")
    ref = store.head(source_id)
    if ref is None:
        raise PackageError(f"no history for source {source_id}")
    head = ref["head"]
    all_commits = store.commits(source_id)
    commits = all_commits
    requires: list[dict[str, Any]] = []
    if kind == "incremental":
        if not since_commit:
            raise MissingBase([{"commit_id": "unspecified", "source_id": source_id}])
        base = store.read_commit(since_commit)
        if base.get("source_id") != source_id:
            raise PackageError("base commit belongs to another source")
        base_ids = _reachable_ids(store, source_id, since_commit)
        commits = [commit for commit in all_commits if commit["id"] not in base_ids]
        requires.append(
            {
                "source_id": source_id,
                "commit_id": since_commit,
                "commit_sha256": sha256_bytes(canonical_json(base)),
                "base_head": base["id"],
                "package_head": head,
            }
        )
        if not commits:
            raise PackageError("incremental package would be empty")

    base_payloads: set[str] = set()
    if kind == "incremental":
        for base_commit in store.commits(source_id, from_head=since_commit):
            base_payloads.add(base_commit["payload_sha256"])

    objects: dict[str, dict[str, Any]] = {}
    for commit in commits:
        sha = commit["payload_sha256"]
        if sha in objects or sha in base_payloads:
            # An incremental package carries only payloads the base lacks.
            continue
        object_path = store._object_path(sha)
        if not object_path.is_file():
            raise CorruptPackage(f"object missing from store: {sha}")
        blob = object_path.read_bytes()
        data, codec = decode_object(blob)
        if sha256_bytes(data) != sha:
            raise CorruptPackage(f"object digest mismatch in store: {sha}")
        objects[sha] = {
            "sha256": sha,
            "size": len(data),
            "stored_size": len(blob),
            "codec": codec,
            "file": f"objects/{sha}",
        }

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "format": PACKAGE_FORMAT,
        "kind": kind,
        "source_id": source_id,
        "created_at": _iso(store._clock()),
        "head": head,
        "commits": [
            {"commit": commit, "commit_sha256": sha256_bytes(canonical_json(commit))}
            for commit in commits
        ],
        "objects": [objects[sha] for sha in sorted(objects)],
        "requires_bases": requires,
        "totals": {
            "commit_count": len(commits),
            "object_count": len(objects),
            "logical_bytes": sum(item["size"] for item in objects.values()),
            "stored_bytes": sum(item["stored_size"] for item in objects.values()),
        },
    }
    manifest["manifest_sha256"] = manifest_digest(manifest)
    return manifest

def export_package(
    store: VaultHistoryStore,
    source_id: str,
    destination: Path | str,
    *,
    kind: str = "complete",
    since_commit: str | None = None,
) -> dict[str, Any]:
    """Write a verified complete or incremental package."""
    manifest = build_manifest(store, source_id, kind=kind, since_commit=since_commit)
    parent = Path(destination).expanduser()
    package = parent / _package_name(source_id, kind, store._clock())
    if package.exists():
        raise PackageError(f"package already exists: {package}")
    package.mkdir(parents=True)
    try:
        (package / "objects").mkdir()
        for entry in manifest["objects"]:
            source = store._object_path(entry["sha256"])
            target = package / entry["file"]
            shutil.copyfile(source, target)
            if target.stat().st_size != entry["stored_size"]:
                raise CorruptPackage(f"copied object size mismatch: {entry['sha256']}")
        (package / "manifest.json").write_bytes(canonical_json(manifest) + b"\n")
        receipt = {
            "schema": "ucore.preservation.receipt/1",
            "kind": RECEIPT_KIND,
            "receipt_id": uuid7(int(store._clock() * 1000)),
            "created_at": _iso(store._clock()),
            "package": str(package),
            "source_id": source_id,
            "package_kind": kind,
            "manifest_sha256": manifest["manifest_sha256"],
            "head": manifest["head"],
            "requires_bases": manifest["requires_bases"],
            "byte_accounting": {
                "logical_bytes": manifest["totals"]["logical_bytes"],
                "stored_bytes": manifest["totals"]["stored_bytes"],
                "package_bytes": sum(
                    path.stat().st_size for path in package.rglob("*") if path.is_file()
                ),
                "object_count": manifest["totals"]["object_count"],
                "commit_count": manifest["totals"]["commit_count"],
            },
        }
        (package / "receipt.json").write_bytes(canonical_json(receipt) + b"\n")
        store._write_receipt(receipt)
        return receipt
    except Exception:
        shutil.rmtree(package, ignore_errors=True)
        raise


def load_manifest(package: Path | str) -> dict[str, Any]:
    path = Path(package).expanduser() / "manifest.json"
    if not path.is_file():
        raise CorruptPackage(f"manifest missing: {path}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CorruptPackage(f"manifest is unreadable: {exc}") from exc
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise CorruptPackage("manifest schema mismatch")
    if manifest.get("format") != PACKAGE_FORMAT:
        raise CorruptPackage("unsupported package format")
    if manifest.get("kind") not in {"complete", "incremental"}:
        raise CorruptPackage("manifest kind is invalid")
    if manifest.get("manifest_sha256") != manifest_digest(manifest):
        raise CorruptPackage("manifest digest mismatch")
    if not isinstance(manifest.get("commits"), list) or not isinstance(
        manifest.get("objects"), list
    ):
        raise CorruptPackage("manifest lists are malformed")
    return manifest
def _validate_object_entries(manifest: dict[str, Any]) -> None:
    seen: set[str] = set()
    for entry in manifest["objects"]:
        if not isinstance(entry, dict):
            raise CorruptPackage("object entry is not an object")
        sha = entry.get("sha256")
        match = _OBJECT_FILE_RE.match(str(entry.get("file", "")))
        if not sha or not match or match.group(1) != sha:
            raise UnsafePath(f"object entry has an unsafe file reference: {entry.get('file')}")
        if sha in seen:
            raise CorruptPackage(f"duplicate object entry: {sha}")
        seen.add(sha)


def _validate_commit_entries(manifest: dict[str, Any]) -> None:
    for entry in manifest["commits"]:
        commit = entry.get("commit") if isinstance(entry, dict) else None
        if not isinstance(commit, dict):
            raise CorruptPackage("commit entry is malformed")
        if sha256_bytes(canonical_json(commit)) != entry.get("commit_sha256"):
            raise CorruptPackage(f"commit digest mismatch: {commit.get('id')}")
        if commit.get("id") and not re.fullmatch(r"[0-9a-f-]{36}", str(commit["id"])):
            raise CorruptPackage("commit id is not a UUID")
        try:
            safe_relative_path(commit.get("path", ""))
        except VaultHistoryError as exc:
            raise UnsafePath(str(exc)) from exc


def verify_package(
    package: Path | str, *, store: VaultHistoryStore | None = None
) -> dict[str, Any]:
    """Verify manifest, objects, commits and base requirements."""
    root = Path(package).expanduser()
    manifest = load_manifest(root)
    _validate_object_entries(manifest)
    _validate_commit_entries(manifest)
    errors: list[str] = []
    verified = 0
    for entry in manifest["objects"]:
        path = root / entry["file"]
        if not path.is_file():
            errors.append(f"missing object file: {entry['sha256']}")
            continue
        blob = path.read_bytes()
        try:
            data, codec = decode_object(blob)
        except HistoryCorrupt as exc:
            errors.append(str(exc))
            continue
        if len(blob) != int(entry.get("stored_size", -1)):
            errors.append(f"stored size mismatch: {entry['sha256']}")
        if len(data) != int(entry.get("size", -1)):
            errors.append(f"logical size mismatch: {entry['sha256']}")
        if sha256_bytes(data) != entry["sha256"]:
            errors.append(f"payload digest mismatch: {entry['sha256']}")
        if codec != entry.get("codec"):
            errors.append(f"codec mismatch: {entry['sha256']}")
        verified += 1

    missing: list[dict[str, Any]] = []
    if manifest["kind"] == "incremental":
        bases = manifest.get("requires_bases") or []
        if not bases:
            errors.append("incremental package declares no base requirement")
        for base in bases:
            commit_id = base.get("commit_id")
            if store is None:
                missing.append(base)
                continue
            try:
                base_commit = store.read_commit(commit_id)
            except HistoryCorrupt:
                missing.append(base)
                continue
            if sha256_bytes(canonical_json(base_commit)) != base.get("commit_sha256"):
                errors.append(f"base commit digest mismatch: {commit_id}")
                continue
            for base_entry in store.commits(base["source_id"], from_head=commit_id):
                try:
                    store.payload_for(base_entry["id"])
                except HistoryCorrupt:
                    errors.append(
                        f"base payload unavailable: {base_entry['payload_sha256']}"
                    )
                    break

    if errors:
        raise CorruptPackage("; ".join(errors[:10]))
    return {
        "schema": "ucore.spool.verification/1",
        "ok": not missing,
        "manifest_sha256": manifest["manifest_sha256"],
        "kind": manifest["kind"],
        "source_id": manifest["source_id"],
        "head": manifest["head"],
        "objects_verified": verified,
        "missing_bases": missing,
        "requires_bases": manifest.get("requires_bases") or [],
        "totals": manifest["totals"],
    }

def _final_files(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Last commit per path wins, matching commit order."""
    files: dict[str, dict[str, Any]] = {}
    for entry in manifest["commits"]:
        commit = entry["commit"]
        files[commit["path"]] = {
            "path": commit["path"],
            "sha256": commit["payload_sha256"],
            "size": int(commit["original_bytes"]),
            "commit_id": commit["id"],
        }
    return [files[path] for path in sorted(files)]


def preview_restore(
    package: Path | str,
    destination: Path | str,
    *,
    store: VaultHistoryStore | None = None,
) -> dict[str, Any]:
    """Verify a package and describe exactly what a restore would write."""
    report = verify_package(package, store=store)
    manifest = load_manifest(package)
    target = Path(destination).expanduser()
    conflicts: list[str] = []
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        conflicts.append(f"destination is not empty: {target}")
    files = _final_files(manifest)
    return {
        "schema": "ucore.spool.preview/1",
        "ok": report["ok"] and not conflicts,
        "package": str(Path(package).expanduser()),
        "destination": str(target),
        "kind": manifest["kind"],
        "source_id": manifest["source_id"],
        "head": manifest["head"],
        "files": files,
        "file_count": len(files),
        "logical_bytes": sum(item["size"] for item in files),
        "missing_bases": report["missing_bases"],
        "requires_bases": report["requires_bases"],
        "conflicts": conflicts,
    }


def _safe_destination_path(stage: Path, relative: str) -> Path:
    rel = safe_relative_path(relative)
    target = stage / rel
    current = stage
    for part in rel.split("/")[:-1]:
        current = current / part
        if current.is_symlink():
            raise UnsafePath(f"restore path crosses a symbolic link: {relative}")
    if not target.resolve().is_relative_to(stage.resolve()):
        raise UnsafePath(f"restore path escapes the destination: {relative}")
    return target


def restore(
    package: Path | str,
    destination: Path | str,
    *,
    store: VaultHistoryStore | None = None,
) -> dict[str, Any]:
    """Restore into a separate destination after full verification.

    Writes into a sibling staging directory and renames it into place, so a
    failure never leaves a half-restored tree at the destination.
    """
    preview = preview_restore(package, destination, store=store)
    if preview["missing_bases"]:
        raise MissingBase(preview["missing_bases"])
    if preview["conflicts"]:
        raise PackageError("; ".join(preview["conflicts"]))
    root = Path(package).expanduser()
    target = Path(destination).expanduser()
    if root.resolve().is_relative_to(target.resolve()) or target.resolve().is_relative_to(
        root.resolve()
    ):
        raise UnsafePath("destination must not overlap the package")

    manifest = load_manifest(root)
    objects = {entry["sha256"]: entry for entry in manifest["objects"]}
    stage = target.parent / f".{target.name}.ucnew-{uuid7()}"
    stage.mkdir(parents=True)
    written: list[dict[str, Any]] = []
    try:
        for item in preview["files"]:
            entry = objects.get(item["sha256"])
            if entry is None:
                # Incremental package: this payload lives in the verified base.
                if store is None:
                    raise MissingBase(
                        [
                            {
                                "commit_id": item["commit_id"],
                                "payload_sha256": item["sha256"],
                            }
                        ]
                    )
                data = store.payload_for(item["commit_id"])
            else:
                blob = (root / entry["file"]).read_bytes()
                data, _codec = decode_object(blob)
            if sha256_bytes(data) != item["sha256"]:
                raise CorruptPackage(f"payload digest mismatch: {item['sha256']}")
            out = _safe_destination_path(stage, item["path"])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            if sha256_bytes(out.read_bytes()) != item["sha256"]:
                raise CorruptPackage(f"restored file failed verification: {item['path']}")
            written.append(item)
        os.replace(stage, target)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {
        "schema": "ucore.preservation.receipt/1",
        "kind": "spool.restore",
        "receipt_id": uuid7(),
        "created_at": _iso(datetime.now(UTC).timestamp()),
        "package": str(root),
        "destination": str(target),
        "source_id": preview["source_id"],
        "head": preview["head"],
        "files_restored": len(written),
        "verified_files": len(written),
        "byte_accounting": {
            "logical_bytes": sum(item["size"] for item in written),
            "staged_bytes": sum(item["size"] for item in written),
        },
    }

def import_package(
    package: Path | str,
    store: VaultHistoryStore,
    *,
    advance_head: bool = False,
) -> dict[str, Any]:
    """Install verified objects and commits; advance a head only on request."""
    root = Path(package).expanduser()
    report = verify_package(root, store=store)
    if report["missing_bases"]:
        raise MissingBase(report["missing_bases"])
    manifest = load_manifest(root)
    store._ensure()
    source_id = manifest["source_id"]
    added_objects = 0
    reused_objects = 0
    for entry in manifest["objects"]:
        target = store._object_path(entry["sha256"])
        if target.is_file():
            data, _ = decode_object(target.read_bytes())
            if sha256_bytes(data) != entry["sha256"]:
                raise CorruptPackage(f"existing object is corrupt: {entry['sha256']}")
            reused_objects += 1
            continue
        blob = (root / entry["file"]).read_bytes()
        data, _ = decode_object(blob)
        if sha256_bytes(data) != entry["sha256"]:
            raise CorruptPackage(f"payload digest mismatch: {entry['sha256']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)
        added_objects += 1

    added_commits = 0
    head_sha = ""
    for entry in manifest["commits"]:
        commit = entry["commit"]
        if commit["id"] == manifest["head"]:
            head_sha = entry["commit_sha256"]
        path = store._commit_path(commit["id"])
        if path.is_file():
            existing = store.read_commit(commit["id"])
            if sha256_bytes(canonical_json(existing)) != entry["commit_sha256"]:
                raise CorruptPackage(f"commit collision: {commit['id']}")
            continue
        store._write_commit(commit)
        added_commits += 1

    for entry in manifest["commits"]:
        commit = entry["commit"]
        if not store._object_path(commit["payload_sha256"]).is_file():
            raise MissingBase(
                [
                    {
                        "commit_id": commit["id"],
                        "payload_sha256": commit["payload_sha256"],
                    }
                ]
            )

    current = store.head(source_id)
    current_head = current["head"] if current else None
    if advance_head:
        base_ids = {base.get("commit_id") for base in manifest.get("requires_bases") or []}
        if current_head not in {None, manifest["head"]} and current_head not in base_ids:
            raise HistoryDivergence(source_id, manifest["head"], current_head)
        if current_head != manifest["head"]:
            store._advance_ref(source_id, current_head, manifest["head"], head_sha)

    receipt = {
        "schema": "ucore.preservation.receipt/1",
        "kind": "spool.import",
        "receipt_id": uuid7(int(store._clock() * 1000)),
        "created_at": _iso(store._clock()),
        "package": str(root),
        "source_id": source_id,
        "package_kind": manifest["kind"],
        "manifest_sha256": manifest["manifest_sha256"],
        "head": manifest["head"],
        "advanced_head": bool(advance_head),
        "byte_accounting": {
            "added_objects": added_objects,
            "reused_objects": reused_objects,
            "added_commits": added_commits,
        },
    }
    store._write_receipt(receipt)
    return receipt

