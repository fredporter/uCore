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

An edition may declare its readers.  When it does, both readers must be present and
must expose exactly the same ``mapping.topics`` ids: the modern reader lists them in
``readers.modern.topics`` and the teletext reader maps each one to a page in
``readers.teletext.page_map``.  Page and colour values mirror the shipped
``PUBLIC_LIBRARY_DEFS`` catalogue, so a manifest never claims a page today's reader
cannot draw.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.canon_guard import canon_roots
from app.core.settings import settings
from app.knowledge.config import is_within

log = logging.getLogger("ucore.knowledge.editions")

EDITION_SCHEMA = "ucore-knowledge-edition/1"
INSTALL_SCHEMA = "ucore-knowledge-install/1"
ACTIVE_SCHEMA = "ucore-knowledge-active/1"
INSTALL_MANIFEST_NAME = "install-manifest.json"
ACTIVE_POINTER_NAME = "active.json"
BASE_EDITIONS = ("core", "essential", "reference", "complete")
INTEREST_PREFIX = "interest:"
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Redistribution allow-list for a release edition (operator decision D3).
RELEASE_LICENCES = frozenset({"CC0-1.0", "public-domain", "CC-BY-4.0"})
REDISTRIBUTION_RELEASE = frozenset({"allowed"})
REDISTRIBUTION_CANDIDATE = frozenset({"allowed", "unknown"})
REVIEW_STATUSES = frozenset({"reviewed", "proposed", "quarantined"})

MANIFEST_SUFFIXES = frozenset(
    {".md", ".json", ".txt", ".csv", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
)

# Reader parity mirrors today's readers. The teletext page/colour values are the
# PUBLIC_LIBRARY_DEFS constants in frontend-vue/src/grid-core/teletext/catalogue.ts,
# so the first manifest is compatible with the reader that ships today. Widening
# them is a reader change first and a constant change second.
TELETEXT_LIBRARY_PAGES = frozenset({200, 300, 400})
TELETEXT_LIBRARY_COLOURS = frozenset({2, 3, 6})
READER_NAMES = ("modern", "teletext")

# Keys this module derives; they must never feed back into the manifest digest.
_DERIVED_KEYS = frozenset({"digest", "payload_files", "totals"})
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class EditionManifestError(ValueError):
    """Raised when an edition manifest is missing, unreadable or invalid.

    The message always begins with the offending field path, for example
    ``packs[0].files[1].sha256: ...``.
    """


class EditionVerificationFailed(ValueError):
    """Raised when staged or installed bytes do not match their recorded digest."""


class EditionDestinationRefused(PermissionError):
    """Raised when an install destination is not a permitted root."""


class EditionRollbackUnavailable(ValueError):
    """Raised when there is no recorded previous edition to restore."""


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


def _validate_readers(raw: Any, topics: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate the declared readers and their shared topic mapping.

    ``readers`` is optional, but when an edition declares readers both must be
    present and both must expose exactly the same ``mapping.topics`` ids: the
    modern and teletext readers read one edition and one mapping standard.
    """
    readers = _require_mapping(raw, "readers")
    if not readers:
        _fail("readers", "must declare at least one reader")
    for name in readers:
        if name not in READER_NAMES:
            _fail(f"readers.{name}", f"unknown reader; expected one of {', '.join(READER_NAMES)}")

    topic_ids = {topic["id"] for topic in topics}
    normalized: dict[str, Any] = {}

    # Modern reader: an explicit topic list (the teletext equivalent is page_map).
    field = "readers.modern"
    if "modern" not in readers:
        _fail(field, "must be declared; readers requires both modern and teletext")
    modern_config = _require_mapping(readers["modern"], field)
    raw_topics = _require_list(modern_config.get("topics"), f"{field}.topics")
    if not raw_topics:
        _fail(f"{field}.topics", "must reference at least one mapping topic")
    modern_ids: list[str] = []
    for index, value in enumerate(raw_topics):
        topic_id = _require_slug(value, f"{field}.topics[{index}]")
        if topic_id not in topic_ids:
            _fail(f"{field}.topics[{index}]", f"'{topic_id}' is not in mapping.topics")
        if topic_id in modern_ids:
            _fail(f"{field}.topics[{index}]", f"duplicate topic id '{topic_id}'")
        modern_ids.append(topic_id)
    modern_entry: dict[str, Any] = {"topics": modern_ids}
    if "min_version" in modern_config:
        modern_entry["min_version"] = _require_text(
            modern_config["min_version"], f"{field}.min_version"
        )
    normalized["modern"] = modern_entry

    # Teletext reader: the page_map is the teletext topic list.
    teletext_field = "readers.teletext"
    if "teletext" not in readers:
        _fail(teletext_field, "must be declared; readers requires both modern and teletext")
    teletext = _require_mapping(readers["teletext"], teletext_field)
    page_map = _require_list(teletext.get("page_map"), f"{teletext_field}.page_map")
    if not page_map:
        _fail(f"{teletext_field}.page_map", "must map at least one topic to a teletext page")
    pages: list[dict[str, Any]] = []
    seen_pages: set[int] = set()
    for index, raw_entry in enumerate(page_map):
        field = f"{teletext_field}.page_map[{index}]"
        item = _require_mapping(raw_entry, field)
        topic_id = _require_slug(item.get("topic"), f"{field}.topic")
        if topic_id not in topic_ids:
            _fail(f"{field}.topic", f"'{topic_id}' is not in mapping.topics")
        page = _require_int(item.get("page"), f"{field}.page", minimum=0)
        if page not in TELETEXT_LIBRARY_PAGES:
            _fail(f"{field}.page", f"{page} is not one of the reader's library pages")
        colour = _require_int(item.get("colour"), f"{field}.colour", minimum=0)
        if colour not in TELETEXT_LIBRARY_COLOURS:
            _fail(f"{field}.colour", f"{colour} is not one of the reader's teletext colours")
        if page in seen_pages:
            _fail(f"{field}.page", f"duplicate teletext page {page}")
        if any(entry["topic"] == topic_id for entry in pages):
            _fail(f"{field}.topic", f"duplicate teletext topic '{topic_id}'")
        seen_pages.add(page)
        pages.append({"topic": topic_id, "page": page, "colour": colour})
    normalized["teletext"] = {"page_map": pages}

    teletext_ids = [entry["topic"] for entry in pages]
    for topic_id in modern_ids:
        if topic_id not in teletext_ids:
            _fail(
                f"{teletext_field}.page_map",
                f"'{topic_id}' is declared by readers.modern but has no teletext page",
            )
    for topic_id in teletext_ids:
        if topic_id not in modern_ids:
            _fail(
                "readers.modern.topics",
                f"'{topic_id}' has a teletext page but no modern reader entry",
            )
    return normalized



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

    readers: dict[str, Any] | None = None
    if manifest.get("readers") is not None:
        readers = _validate_readers(manifest.get("readers"), topics)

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
    if readers is not None:
        normalized["readers"] = readers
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


def editions_home() -> Path:
    """Mutable edition state stays under UDOS_HOME, never in the checkout."""
    return Path(settings.udos_home).expanduser() / "knowledge" / "editions"


def staging_root_for(edition_id: str) -> Path:
    """Default staging root for one edition under UDOS_HOME."""
    return editions_home() / "staging" / _require_slug(edition_id, "edition_id")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(target: Path, payload: dict[str, Any]) -> None:
    """Write JSON through a temp file plus os.replace; readers never see a partial file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, target)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


def _refuse_unsafe_root(path: str | Path, *, kind: str, allow_canon: bool = False) -> Path:
    resolved = Path(path).expanduser().resolve()
    guarded = (
        ("the repository", _REPO_ROOT),
        ("the Vault", settings.vault_root),
        ("the Shared Vault", settings.shared_vault_root),
    )
    for label, root in guarded:
        if is_within(resolved, Path(root).expanduser().resolve()):
            raise EditionDestinationRefused(f"{kind}: refusing {resolved} inside {label}")
    if not allow_canon and any(is_within(resolved, root) for root in canon_roots()):
        raise EditionDestinationRefused(
            f"{kind}: refusing {resolved} inside Layer 0 canon"
        )
    return resolved


def _staging_path(staged: str | Path | dict[str, Any]) -> Path:
    if isinstance(staged, dict):
        value = staged.get("staging_root")
        if not value:
            raise EditionVerificationFailed("staging_root: staged install recorded no root")
        return Path(str(value)).expanduser().resolve()
    if isinstance(staged, (str, Path)):
        return Path(staged).expanduser().resolve()
    raise EditionVerificationFailed("staging_root: pass a staged root or a stage() result")


def read_active(destination: str | Path) -> dict[str, Any] | None:
    """Return the recorded active edition for a destination, if any."""
    pointer = Path(destination).expanduser() / ACTIVE_POINTER_NAME
    if not pointer.is_file():
        return None
    try:
        data = json.loads(pointer.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def stage(
    manifest_path: str | Path,
    payload_root: str | Path,
    staging_root: str | Path | None = None,
    *,
    release: bool = True,
) -> dict[str, Any]:
    """Copy only manifest-listed files into a staging root, hashing on copy."""
    payload = Path(payload_root).expanduser().resolve()
    manifest = load_manifest(manifest_path, release=release, payload_root=payload)
    root = _refuse_unsafe_root(
        staging_root if staging_root is not None else staging_root_for(manifest["edition_id"]),
        kind="staging root",
    )
    root.mkdir(parents=True, exist_ok=True)

    files: list[dict[str, Any]] = []
    total_bytes = 0
    for entry in manifest["payload_files"]:
        source = payload / entry["path"]
        data = source.read_bytes()
        digest = _sha256_bytes(data)
        if digest != entry["sha256"]:
            raise EditionVerificationFailed(
                f"{entry['path']}: payload digest {digest} does not match manifest "
                f"{entry['sha256']}"
            )
        if len(data) != entry["bytes"]:
            raise EditionVerificationFailed(
                f"{entry['path']}: payload is {len(data)} bytes, manifest says {entry['bytes']}"
            )
        target = root / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        files.append(
            {
                "path": entry["path"],
                "sha256": digest,
                "bytes": len(data),
                "licence": entry["licence"],
                "source": entry["source"],
            }
        )
        total_bytes += len(data)

    licences: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pack in manifest["packs"]:
        for inventory in pack["licences"]:
            if inventory["id"] not in seen:
                seen.add(inventory["id"])
                licences.append(dict(inventory))

    install = {
        "schema": INSTALL_SCHEMA,
        "edition_id": manifest["edition_id"],
        "edition": manifest["edition"],
        "version": manifest["version"],
        "source_manifest_digest": manifest["digest"],
        "staged_at": _utcnow(),
        "files": files,
        "totals": {"files": len(files), "bytes": total_bytes},
        "licences": licences,
    }
    install_path = root / INSTALL_MANIFEST_NAME
    _write_json_atomic(install_path, install)
    log.info("Staged edition %s at %s", manifest["edition_id"], root)
    return {
        **install,
        "staging_root": str(root),
        "install_manifest": str(install_path),
        "install_digest": _sha256_file(install_path),
    }


def verify(staged: str | Path | dict[str, Any]) -> dict[str, Any]:
    """Re-hash a staged edition and compare every byte with its install manifest."""
    root = _staging_path(staged)
    manifest_path = root / INSTALL_MANIFEST_NAME
    if not manifest_path.is_file():
        raise EditionVerificationFailed(
            f"{INSTALL_MANIFEST_NAME}: missing in staging root {root}"
        )
    try:
        install = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EditionVerificationFailed(f"{INSTALL_MANIFEST_NAME}: unreadable: {exc}") from exc

    entries = install.get("files")
    if not isinstance(entries, list) or not entries:
        raise EditionVerificationFailed(f"{INSTALL_MANIFEST_NAME}: lists no files")

    files: list[dict[str, Any]] = []
    total_bytes = 0
    for entry in entries:
        if not isinstance(entry, dict):
            raise EditionVerificationFailed(f"{INSTALL_MANIFEST_NAME}: malformed file entry")
        rel_path = str(entry.get("path") or "")
        expected = str(entry.get("sha256") or "")
        target = (root / rel_path).resolve()
        if not rel_path or not is_within(target, root):
            raise EditionVerificationFailed(f"{rel_path or '(empty)'}: escapes the staging root")
        if not target.is_file():
            raise EditionVerificationFailed(f"{rel_path}: staged file is missing")
        actual = _sha256_file(target)
        if actual != expected:
            raise EditionVerificationFailed(
                f"{rel_path}: staged digest {actual} does not match {expected}"
            )
        size = target.stat().st_size
        if size != entry.get("bytes"):
            raise EditionVerificationFailed(
                f"{rel_path}: staged size {size} does not match {entry.get('bytes')}"
            )
        total_bytes += size
        files.append(
            {
                "path": rel_path,
                "sha256": actual,
                "bytes": size,
                "licence": entry.get("licence"),
            }
        )

    recorded_totals = install.get("totals") if isinstance(install.get("totals"), dict) else {}
    if recorded_totals.get("bytes") != total_bytes:
        raise EditionVerificationFailed(
            f"totals.bytes: recorded {recorded_totals.get('bytes')} does not match {total_bytes}"
        )

    return {
        "verified": True,
        "staging_root": str(root),
        "install_digest": _sha256_file(manifest_path),
        "edition_id": install.get("edition_id"),
        "edition": install.get("edition"),
        "version": install.get("version"),
        "source_manifest_digest": install.get("source_manifest_digest"),
        "files": files,
        "totals": {"files": len(files), "bytes": total_bytes},
        "licences": install.get("licences", []),
        "checked_at": _utcnow(),
    }


def _identity(active: dict[str, Any]) -> dict[str, Any]:
    keys = ("edition_id", "edition", "version", "digest", "install_digest", "activated_at")
    return {key: active.get(key) for key in keys}


def _retain_previous(destination: Path, active: dict[str, Any]) -> str | None:
    """Copy the previous edition's files under UDOS_HOME before activation."""
    entries = active.get("files")
    if not isinstance(entries, list) or not entries:
        return None
    label = f"{active.get('edition_id') or 'edition'}-{str(active.get('digest') or '')[:12]}"
    retained_root = editions_home() / "previous" / label
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        rel_path = entry.get("path")
        if not isinstance(rel_path, str) or not rel_path:
            continue
        source = destination / rel_path
        if not source.is_file():
            continue
        target = retained_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and _sha256_file(target) == entry.get("sha256"):
            continue
        target.write_bytes(source.read_bytes())
    return str(retained_root)


def _restore_previous(destination: Path, previous: dict[str, Any]) -> list[str]:
    """Copy a retained previous edition's files back onto its destination."""
    retained_value = previous.get("retained_at")
    if not retained_value:
        raise EditionRollbackUnavailable(
            "previous.retained_at: the previous edition was not retained, so rollback cannot restore its bytes"
        )
    retained_root = Path(str(retained_value)).expanduser().resolve()
    entries = previous.get("files")
    if not entries:
        raise EditionRollbackUnavailable("previous.files: the previous edition recorded no files")
    # Verify every retained byte before touching the destination, so a refused
    # rollback never half-applies.
    staged: list[tuple[str, bytes]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        rel_path = entry.get("path")
        expected = entry.get("sha256")
        if not isinstance(rel_path, str) or not rel_path or not isinstance(expected, str):
            raise EditionRollbackUnavailable(f"previous.files: malformed entry {rel_path!r}")
        source = (retained_root / rel_path).resolve()
        if not is_within(source, retained_root) or not source.is_file():
            raise EditionRollbackUnavailable(f"{rel_path}: retained previous file is missing")
        data = source.read_bytes()
        if _sha256_bytes(data) != expected:
            raise EditionVerificationFailed(
                f"{rel_path}: retained previous bytes do not match the recorded digest"
            )
        staged.append((rel_path, data))

    for rel_path, data in staged:
        target = destination / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return [rel_path for rel_path, _ in staged]


def activate(
    staged: str | Path | dict[str, Any],
    destination: str | Path,
    *,
    allow_canon: bool = False,
) -> dict[str, Any]:
    """Copy a verified staged edition into a destination and switch the pointer.

    ``destination`` is required: this module has no default that points at canon.
    Activation never deletes the prior tree; ``previous`` records it and its files
    are retained under ``editions_home()/previous``.

    ``allow_canon`` is the narrow canon exception (operator decision D2). Callers
    must hold ``manage_knowledge_canon`` before passing it; the API route enforces
    that gate.
    """
    root = _staging_path(staged)
    resolved = _refuse_unsafe_root(destination, kind="install destination", allow_canon=allow_canon)
    verification = verify(root)
    resolved.mkdir(parents=True, exist_ok=True)

    prior = read_active(resolved)
    previous: dict[str, Any] | None = None
    if prior:
        previous = {
            **_identity(prior),
            "files": prior.get("files", []),
            "totals": prior.get("totals", {}),
            "licences": prior.get("licences", []),
        }
        retained = _retain_previous(resolved, prior)
        if retained:
            previous["retained_at"] = retained

    for entry in verification["files"]:
        target = resolved / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((root / entry["path"]).read_bytes())

    active = {
        "schema": ACTIVE_SCHEMA,
        **_identity(
            {
                "edition_id": verification["edition_id"],
                "edition": verification["edition"],
                "version": verification["version"],
                "digest": verification["source_manifest_digest"],
                "install_digest": verification["install_digest"],
                "activated_at": _utcnow(),
            }
        ),
        "destination": str(resolved),
        "files": verification["files"],
        "totals": verification["totals"],
        "licences": verification["licences"],
        "previous": previous,
    }
    _write_json_atomic(resolved / ACTIVE_POINTER_NAME, active)
    log.info("Activated edition %s at %s", active["edition_id"], resolved)
    return {"active": active, "verified": verification}


def rollback(destination: str | Path, *, allow_canon: bool = False) -> dict[str, Any]:
    """Restore the recorded previous edition onto its destination.

    The retained previous bytes are copied back before the pointer flips, so the
    destination is verified immediately after a rollback. The tree that is rolled
    back from is retained under ``editions_home()/previous`` and never deleted, so a
    second rollback returns to it.
    """

    resolved = _refuse_unsafe_root(destination, kind="install destination", allow_canon=allow_canon)
    active = read_active(resolved)
    if not active:
        raise EditionRollbackUnavailable(f"{ACTIVE_POINTER_NAME}: no active edition at {resolved}")
    previous = active.get("previous")
    if not isinstance(previous, dict) or not previous.get("digest"):
        raise EditionRollbackUnavailable("previous: no previous edition recorded")

    rolled_back_from = {
        **_identity(active),
        "files": active.get("files", []),
        "totals": active.get("totals", {}),
        "licences": active.get("licences", []),
    }
    # Retain the live tree before its files are replaced, so a rollback is reversible.
    retained = _retain_previous(resolved, active)
    if retained:
        rolled_back_from["retained_at"] = retained

    restored_paths = _restore_previous(resolved, previous)

    restored = {
        "schema": ACTIVE_SCHEMA,
        **_identity(previous),
        "activated_at": _utcnow(),
        "destination": str(resolved),
        "files": previous.get("files", []),
        "totals": previous.get("totals", {}),
        "licences": previous.get("licences", []),
        "previous": rolled_back_from,
    }
    _write_json_atomic(resolved / ACTIVE_POINTER_NAME, restored)
    log.info("Rolled back edition at %s to %s", resolved, restored["edition_id"])
    return {
        "active": restored,
        "rolled_back_from": active.get("digest"),
        "rolled_back_to": restored.get("digest"),
        "restored_paths": restored_paths,
    }


def status(destination: str | Path) -> dict[str, Any]:
    """Report the active edition, its verification state, totals and licences."""
    resolved = Path(destination).expanduser().resolve()
    active = read_active(resolved)
    if not active:
        return {
            "destination": str(resolved),
            "active": None,
            "verified": None,
            "unverified_paths": [],
            "totals": {"files": 0, "bytes": 0},
            "licences": [],
            "previous": None,
        }

    unverified: list[str] = []
    entries = active.get("files") if isinstance(active.get("files"), list) else []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        rel_path = entry.get("path")
        if not isinstance(rel_path, str) or not rel_path:
            unverified.append(str(rel_path))
            continue
        target = resolved / rel_path
        if not target.is_file() or _sha256_file(target) != entry.get("sha256"):
            unverified.append(rel_path)

    return {
        "destination": str(resolved),
        "active": active,
        "verified": not unverified,
        "unverified_paths": unverified,
        "totals": active.get("totals", {"files": len(entries), "bytes": 0}),
        "licences": active.get("licences", []),
        "previous": active.get("previous"),
    }
