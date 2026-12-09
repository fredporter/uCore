"""Knowledge edition manifest contract.

uCore installs a published edition; it does not compile one.  This module is the
single reader and validator of the manifest contract that uCore-Publish owns:
manifest shape, payload digests, licence inventory and topic mapping.  It never
writes outside the paths a caller passes in, and it has no default destination
that points at canon.

Edition identities follow the documented model:

    core | essential | reference | complete | interest:<slug>

Manifests validated with ``release=True`` (the default) are release editions:
their licences must be on the redistribution allow-list and every file carries a
review status.  ``release=False`` is the candidate/quarantine lane where an
``unknown`` redistribution state may still be recorded.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.knowledge.config import is_within

log = logging.getLogger("ucore.knowledge.editions")

EDITION_SCHEMA = "ucore-knowledge-edition/1"
BASE_EDITIONS = ("core", "essential", "reference", "complete")
INTEREST_PREFIX = "interest:"

# Redistribution allow-list for a release edition (operator decision D3).
RELEASE_LICENCES = frozenset({"CC0-1.0", "public-domain", "CC-BY-4.0"})
REDISTRIBUTION_RELEASE = frozenset({"allowed"})
REDISTRIBUTION_CANDIDATE = frozenset({"allowed", "unknown"})
REVIEW_STATUSES = frozenset({"reviewed", "proposed", "quarantined"})

MANIFEST_SUFFIXES = frozenset(
    {".md", ".json", ".txt", ".csv", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
)

# Keys this module derives; they must never feed back into the manifest digest.
_DERIVED_KEYS = frozenset({"digest", "payload_files", "totals"})
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class EditionManifestError(ValueError):
    """Raised when an edition manifest is missing, unreadable or invalid.

    The message always begins with the offending field path, for example
    ``packs[0].files[1].sha256: ...``.
    """


def _fail(field: str, message: str) -> None:
    raise EditionManifestError(f"{field}: {message}")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_mapping(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(field, "must be an object")
    return value


def _require_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        _fail(field, "must be a list")
    return value


def _require_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(field, "must be a non-empty string")
    return value.strip()


def _require_int(value: Any, field: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(field, "must be an integer")
    if minimum is not None and value < minimum:
        _fail(field, f"must be at least {minimum}")
    return value


def _require_slug(value: Any, field: str) -> str:
    text = _require_text(value, field)
    if not _SLUG_RE.match(text):
        _fail(field, "must be a lowercase identifier of letters, digits, dot, dash or underscore")
    return text


def _require_timestamp(value: Any, field: str) -> str:
    text = _require_text(value, field)
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        _fail(field, "must be an ISO-8601 timestamp")
    return text


def manifest_digest(manifest: dict[str, Any]) -> str:
    """Return the sha256 of the canonical manifest JSON (derived keys removed)."""
    if not isinstance(manifest, dict):
        raise EditionManifestError("manifest: must be a JSON object")
    payload = {key: value for key, value in manifest.items() if key not in _DERIVED_KEYS}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_edition_name(value: Any, field: str = "edition") -> str:
    text = _require_text(value, field)
    if text in BASE_EDITIONS:
        return text
    if text.startswith(INTEREST_PREFIX):
        slug = text[len(INTEREST_PREFIX) :]
        if not slug:
            _fail(field, "interest editions need a slug, for example 'interest:astronomy'")
        _require_slug(slug, field)
        return text
    _fail(field, f"must be one of {', '.join(BASE_EDITIONS)} or interest:<slug>")
    return text  # unreachable; keeps type checkers satisfied


def _validate_relative_path(value: Any, field: str) -> str:
    text = _require_text(value, field)
    if "\\" in text:
        _fail(field, "must use forward slashes")
    if text.startswith("/"):
        _fail(field, "must be a relative path")
    parts = text.split("/")
    if any(part in ("", ".", "..") for part in parts):
        _fail(field, f"must not contain empty, '.' or '..' segments: {text}")
    suffix = Path(text).suffix.lower()
    if suffix not in MANIFEST_SUFFIXES:
        _fail(field, f"unsupported payload suffix '{suffix or '(none)'}'")
    return text


def _check_payload_path(rel_path: str, payload_root: Path, field: str) -> None:
    root = Path(payload_root).expanduser().resolve()
    candidate = (root / rel_path).resolve()
    if not is_within(candidate, root):
        _fail(field, f"'{rel_path}' resolves outside the payload root")
    if not candidate.is_file():
        _fail(field, f"'{rel_path}' is missing from the payload root")


def _validate_topics(mapping: Any) -> list[dict[str, Any]]:
    mapping = _require_mapping(mapping, "mapping")
    raw_topics = _require_list(mapping.get("topics"), "mapping.topics")
    if not raw_topics:
        _fail("mapping.topics", "must list at least one topic")
    topics: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_topics):
        field = f"mapping.topics[{index}]"
        topic = _require_mapping(raw, field)
        topic_id = _require_slug(topic.get("id"), f"{field}.id")
        if topic_id in seen:
            _fail(f"{field}.id", f"duplicate topic id '{topic_id}'")
        seen.add(topic_id)
        entry: dict[str, Any] = {"id": topic_id}
        if "title" in topic:
            entry["title"] = _require_text(topic["title"], f"{field}.title")
        if "path" in topic:
            entry["path"] = _validate_relative_path(topic["path"], f"{field}.path")
        topics.append(entry)
    return topics


def _validate_licences(raw: Any, field: str, *, release: bool) -> list[dict[str, Any]]:
    licences = _require_list(raw, field)
    if not licences:
        _fail(field, "must list at least one licence")
    allowed_states = REDISTRIBUTION_RELEASE if release else REDISTRIBUTION_CANDIDATE
    inventory: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(licences):
        entry_field = f"{field}[{index}]"
        entry = _require_mapping(item, entry_field)
        licence_id = _require_text(entry.get("id"), f"{entry_field}.id")
        if licence_id in seen:
            _fail(f"{entry_field}.id", f"duplicate licence id '{licence_id}'")
        seen.add(licence_id)
        if release and licence_id not in RELEASE_LICENCES:
            _fail(f"{entry_field}.id", f"'{licence_id}' is not on the release licence allow-list")
        redistribution = _require_text(
            entry.get("redistribution"), f"{entry_field}.redistribution"
        )
        if redistribution not in allowed_states:
            _fail(
                f"{entry_field}.redistribution",
                f"'{redistribution}' is not permitted "
                f"({'release edition' if release else 'candidate edition'})",
            )
        inventory.append(
            {
                "id": licence_id,
                "redistribution": redistribution,
                "attribution": _require_text(entry.get("attribution"), f"{entry_field}.attribution"),
            }
        )
    return inventory


def _validate_packs(
    raw_packs: Any,
    *,
    release: bool,
    payload_root: Path | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    packs = _require_list(raw_packs, "packs")
    if not packs:
        _fail("packs", "must list at least one pack")

    normalized: list[dict[str, Any]] = []
    payload_files: dict[str, dict[str, Any]] = {}
    pack_ids: list[str] = []

    for pack_index, raw_pack in enumerate(packs):
        field = f"packs[{pack_index}]"
        pack = _require_mapping(raw_pack, field)
        pack_id = _require_slug(pack.get("pack_id"), f"{field}.pack_id")
        if pack_id in pack_ids:
            _fail(f"{field}.pack_id", f"duplicate pack id '{pack_id}'")
        pack_ids.append(pack_id)
        pack_edition = _validate_edition_name(pack.get("edition"), f"{field}.edition")
        licences = _validate_licences(pack.get("licences"), f"{field}.licences", release=release)
        licence_ids = {item["id"] for item in licences}

        raw_files = _require_list(pack.get("files"), f"{field}.files")
        if not raw_files:
            _fail(f"{field}.files", "must list at least one file")

        files: list[dict[str, Any]] = []
        for file_index, raw_file in enumerate(raw_files):
            file_field = f"{field}.files[{file_index}]"
            entry = _require_mapping(raw_file, file_field)
            rel_path = _validate_relative_path(entry.get("path"), f"{file_field}.path")
            digest = _require_text(entry.get("sha256"), f"{file_field}.sha256").lower()
            if not _SHA256_RE.match(digest):
                _fail(f"{file_field}.sha256", "must be 64 hexadecimal characters")
            size = _require_int(entry.get("bytes"), f"{file_field}.bytes", minimum=0)
            licence_id = _require_text(entry.get("licence"), f"{file_field}.licence")
            if licence_id not in licence_ids:
                _fail(
                    f"{file_field}.licence",
                    f"'{licence_id}' is not in {field}.licences",
                )
            review_status = _require_text(entry.get("review_status"), f"{file_field}.review_status")
            if review_status not in REVIEW_STATUSES:
                _fail(
                    f"{file_field}.review_status",
                    f"must be one of {', '.join(sorted(REVIEW_STATUSES))}",
                )
            if payload_root is not None:
                _check_payload_path(rel_path, payload_root, f"{file_field}.path")
            record = {
                "path": rel_path,
                "sha256": digest,
                "bytes": size,
                "licence": licence_id,
                "source": _require_text(entry.get("source"), f"{file_field}.source"),
                "review_status": review_status,
            }
            files.append(record)
            shared = payload_files.get(rel_path)
            if shared is None:
                payload_files[rel_path] = dict(record, pack_id=pack_id)
            elif (
                shared["sha256"],
                shared["bytes"],
                shared["licence"],
            ) != (digest, size, licence_id):
                _fail(
                    f"{file_field}.path",
                    f"'{rel_path}' is listed by packs '{shared['pack_id']}' and "
                    f"'{pack_id}' with different bytes",
                )

        expected_bytes = sum(record["bytes"] for record in files)
        totals: dict[str, int] = {}
        for key in ("download_bytes", "installed_bytes"):
            declared = _require_int(pack.get(key), f"{field}.{key}", minimum=0)
            if declared != expected_bytes:
                _fail(
                    f"{field}.{key}",
                    f"declared {declared} does not match recomputed {expected_bytes}",
                )
            totals[key] = expected_bytes

        normalized.append(
            {
                "pack_id": pack_id,
                "edition": pack_edition,
                "depends_on": [
                    _require_slug(value, f"{field}.depends_on[{index}]")
                    for index, value in enumerate(
                        _require_list(pack.get("depends_on", []), f"{field}.depends_on")
                    )
                ],
                "download_bytes": totals["download_bytes"],
                "installed_bytes": totals["installed_bytes"],
                "licences": licences,
                "files": files,
            }
        )

    # depends_on must resolve inside the manifest and must not form a cycle.
    known = set(pack_ids)
    for index, pack in enumerate(normalized):
        for dependency in pack["depends_on"]:
            if dependency not in known:
                _fail(f"packs[{index}].depends_on", f"unknown pack '{dependency}'")
            if dependency == pack["pack_id"]:
                _fail(f"packs[{index}].depends_on", "a pack cannot depend on itself")

    _check_pack_cycles(normalized)
    return normalized, list(payload_files.values())


def _check_pack_cycles(packs: list[dict[str, Any]]) -> None:
    graph = {pack["pack_id"]: list(pack["depends_on"]) for pack in packs}
    visiting: set[str] = set()
    visited: set[str] = set()

    def walk(node: str, trail: list[str]) -> None:
        if node in visited:
            return
        if node in visiting:
            _fail("packs", f"dependency cycle: {' -> '.join([*trail, node])}")
        visiting.add(node)
        for dependency in graph.get(node, []):
            walk(dependency, [*trail, node])
        visiting.discard(node)
        visited.add(node)

    for pack_id in graph:
        walk(pack_id, [])


def validate_manifest(
    manifest: Any,
    *,
    release: bool = True,
    payload_root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate an edition manifest and return it with derived totals and digest."""
    manifest = _require_mapping(manifest, "manifest")
    if _require_text(manifest.get("schema"), "schema") != EDITION_SCHEMA:
        _fail("schema", f"must be '{EDITION_SCHEMA}'")
    edition_id = _require_slug(manifest.get("edition_id"), "edition_id")
    edition = _validate_edition_name(manifest.get("edition"))
    version = _require_text(manifest.get("version"), "version")
    released_at = _require_timestamp(manifest.get("released_at"), "released_at")
    schema_version = _require_int(manifest.get("schema_version"), "schema_version", minimum=1)

    compatibility = _require_mapping(manifest.get("reader_compatibility"), "reader_compatibility")
    if not compatibility:
        _fail("reader_compatibility", "must declare at least one reader")
    for reader, value in compatibility.items():
        _require_text(reader, "reader_compatibility")
        _require_text(value, f"reader_compatibility.{reader}")

    topics = _validate_topics(manifest.get("mapping"))
    packs, payload_files = _validate_packs(
        manifest.get("packs"),
        release=release,
        payload_root=Path(payload_root) if payload_root is not None else None,
    )

    payload_paths = {entry["path"] for entry in payload_files}
    for index, topic in enumerate(topics):
        if "path" in topic and topic["path"] not in payload_paths:
            _fail(f"mapping.topics[{index}].path", f"'{topic['path']}' is not an edition file")

    totals = {
        "packs": len(packs),
        "files": len(payload_files),
        "bytes": sum(entry["bytes"] for entry in payload_files),
    }
    digest = manifest_digest(manifest)

    normalized = dict(manifest)
    normalized.update(
        {
            "schema": EDITION_SCHEMA,
            "edition_id": edition_id,
            "edition": edition,
            "version": version,
            "released_at": released_at,
            "schema_version": schema_version,
            "reader_compatibility": dict(compatibility),
            "mapping": {"topics": topics},
            "packs": packs,
            "payload_files": payload_files,
            "totals": totals,
            "digest": digest,
        }
    )
    return normalized


def load_manifest(
    path: str | Path,
    *,
    release: bool = True,
    payload_root: str | Path | None = None,
) -> dict[str, Any]:
    """Read and validate a manifest file from disk."""
    manifest_path = Path(path).expanduser()
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise EditionManifestError(f"manifest: not found: {manifest_path}") from None
    except (OSError, json.JSONDecodeError) as exc:
        raise EditionManifestError(f"manifest: unreadable JSON: {exc}") from exc
    return validate_manifest(raw, release=release, payload_root=payload_root)


def describe_edition(
    manifest: dict[str, Any],
    *,
    release: bool = True,
    payload_root: str | Path | None = None,
) -> dict[str, Any]:
    """Return the operator-facing summary of a manifest."""
    validated = (
        manifest
        if isinstance(manifest, dict) and "payload_files" in manifest
        else validate_manifest(manifest, release=release, payload_root=payload_root)
    )
    licences = sorted({licence["id"] for pack in validated["packs"] for licence in pack["licences"]})
    return {
        "schema": validated["schema"],
        "edition_id": validated["edition_id"],
        "edition": validated["edition"],
        "version": validated["version"],
        "released_at": validated["released_at"],
        "schema_version": validated["schema_version"],
        "digest": validated["digest"],
        "packs": [
            {
                "pack_id": pack["pack_id"],
                "edition": pack["edition"],
                "files": len(pack["files"]),
                "installed_bytes": pack["installed_bytes"],
                "depends_on": list(pack["depends_on"]),
            }
            for pack in validated["packs"]
        ],
        "totals": dict(validated["totals"]),
        "topics": [topic["id"] for topic in validated["mapping"]["topics"]],
        "licences": licences,
        "readers": sorted(validated.get("readers", {}).keys()),
    }
