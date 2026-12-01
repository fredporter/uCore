"""Reference catalogue — a rebuildable search view over preserved references.

The catalogue is a projection, never a source of truth. Rebuild it from Vault history,
accepted edition manifests, Nugget records, publication receipts and SPOOL packages.
Deleting the SQLite file loses nothing but the index itself.

Layout: ``$UDOS_HOME/indices/references.db`` (FTS5), matching the other rebuildable
runtime indexes. Working sources, the Binder and the Public exports stay where they are;
the catalogue stores references and bounded extracts, never a corpus copy.

Every row keeps the revision and digests it names, so ``resolve_reference`` can refuse a
row whose history disappeared instead of quietly returning a "current" answer.

Spec: docs/plans/VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md (AV-02)
"""
from __future__ import annotations

import codecs
import gzip
import json
import logging
import re
import sqlite3
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable

from app.core.settings import settings
from app.services import reference_pins
from app.services.vault_history import HistoryCorrupt, VaultHistoryStore, canonical_json

log = logging.getLogger("ucore.reference_catalogue")

CATALOGUE_SCHEMA = "ucore.reference.catalogue/1"
ENTRY_SCHEMA = "ucore.reference.entry/1"

#: Events written by the Binder, Nugget and package paths map to catalogue kinds.
EVENT_KINDS = {
    "edition": "edition_output",
    "nugget": "nugget",
    "capture": "binder_source",
    "normalize": "binder_source",
    "import": "binder_source",
}
DEFAULT_EXTRACT_CHARS = 320

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS reference_entries (
    reference_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    scope TEXT NOT NULL,
    title TEXT NOT NULL,
    extract TEXT NOT NULL,
    citation_text TEXT NOT NULL,
    source_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    output_sha256 TEXT NOT NULL DEFAULT '',
    size INTEGER NOT NULL DEFAULT 0,
    path TEXT NOT NULL DEFAULT '',
    binder_id TEXT NOT NULL DEFAULT '',
    edition INTEGER,
    package TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'pinned',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reference_kind ON reference_entries(kind);
CREATE INDEX IF NOT EXISTS idx_reference_source ON reference_entries(source_id);
CREATE INDEX IF NOT EXISTS idx_reference_binder ON reference_entries(binder_id);
CREATE VIRTUAL TABLE IF NOT EXISTS reference_fts USING fts5(
    reference_id UNINDEXED,
    title,
    extract,
    citation_text,
    source_id,
    path
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def catalogue_path() -> Path:
    """Settings-resolved, rebuildable index location."""
    return Path(settings.udos_home) / "indices" / "references.db"


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else catalogue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _entry(
    *,
    reference_id: str,
    kind: str,
    title: str,
    extract: str,
    citation_text: str,
    source_id: str,
    revision: str,
    payload_sha256: str,
    output_sha256: str = "",
    size: int = 0,
    path: str = "",
    binder_id: str = "",
    edition: int | None = None,
    package: str = "",
    published_at: str = "",
    scope: str = "user",
    state: str = reference_pins.STATE_PINNED,
) -> dict[str, Any]:
    return {
        "reference_id": reference_id,
        "kind": kind,
        "scope": scope or "user",
        "title": title,
        "extract": extract,
        "citation_text": citation_text,
        "source_id": source_id,
        "revision": revision,
        "payload_sha256": payload_sha256,
        "output_sha256": output_sha256,
        "size": int(size or 0),
        "path": path,
        "binder_id": binder_id,
        "edition": edition,
        "package": package,
        "published_at": published_at,
        "state": state,
        "updated_at": _now(),
    }


def _excerpt(value: str, limit: int = DEFAULT_EXTRACT_CHARS) -> str:
    text = re.sub(r"\s+", " ", value or "").strip()
    return text[:limit]


# ── collectors ───────────────────────────────────────────────────────────


def _history_entries(
    store: VaultHistoryStore,
    *,
    scope: str = "user",
    max_entries: int = 5000,
) -> list[dict[str, Any]]:
    """One entry per committed revision, named by its own revision."""
    sources_file = store.root / "sources.json"
    registered: dict[str, Any] = {}
    if sources_file.is_file():
        try:
            registered = json.loads(sources_file.read_text(encoding="utf-8")).get("sources", {})
        except (OSError, ValueError):
            registered = {}

    entries: list[dict[str, Any]] = []
    for source_id in sorted(registered):
        try:
            head = store.head(source_id)
            commits = store.commits(source_id)
        except Exception as exc:  # noqa: BLE001 - a damaged source is skipped, not invented
            log.warning("Reference catalogue skipped history %s: %s", source_id, exc)
            continue
        head_revision = head.get("head") if head else None
        for commit in commits:
            if len(entries) >= max_entries:
                return entries
            revision = str(commit.get("id") or "")
            if not revision:
                continue
            event = str(commit.get("event") or "capture")
            entries.append(
                _entry(
                    reference_id=f"history:{source_id}:{revision}",
                    kind=EVENT_KINDS.get(event, "binder_source"),
                    title=Path(str(commit.get("path") or source_id)).name,
                    extract=_excerpt(
                        " ".join(
                            part
                            for part in (
                                str(commit.get("note") or ""),
                                f"{commit.get('original_bytes', 0)} bytes",
                                f"codec {commit.get('codec', '')}",
                                f"event {event}",
                            )
                            if part
                        )
                    ),
                    citation_text=f"{source_id}@{revision}",
                    source_id=source_id,
                    revision=revision,
                    payload_sha256=str(commit.get("payload_sha256") or ""),
                    size=int(commit.get("original_bytes") or 0),
                    path=str(commit.get("path") or ""),
                    published_at=str(commit.get("created_at") or ""),
                    scope=scope,
                    state=(
                        reference_pins.STATE_PINNED
                        if head_revision in (None, revision)
                        else reference_pins.STATE_REVISED
                    ),
                )
            )
    return entries


def _pin_entry(
    pin: dict[str, Any],
    *,
    state: str,
    title: str,
    extract: str,
    citation_text: str,
    binder_id: str = "",
    edition: int | None = None,
    published_at: str = "",
    scope: str = "user",
) -> dict[str, Any]:
    return _entry(
        reference_id=str(pin.get("reference_id") or ""),
        kind=str(pin.get("kind") or "binder_source"),
        title=title,
        extract=extract,
        citation_text=citation_text,
        source_id=str(pin.get("source_id") or ""),
        revision=str(pin.get("revision") or ""),
        payload_sha256=str(pin.get("payload_sha256") or ""),
        output_sha256=str(pin.get("output_sha256") or ""),
        size=int(pin.get("size") or 0),
        path=str(pin.get("path") or ""),
        binder_id=binder_id,
        edition=edition,
        published_at=published_at,
        scope=scope,
        state=state,
    )


def _binder_manifest_files(binders_root: Path) -> list[Path]:
    """Accepted edition manifests at the Vault root and in the legacy Binders folder."""
    if not binders_root.is_dir():
        return []
    found = {
        *binders_root.glob("*/editions/edition_*.manifest.json"),
        *binders_root.glob("Binders/*/editions/edition_*.manifest.json"),
    }
    return sorted(found)


def _binder_entries(
    store: VaultHistoryStore,
    binders_root: Path,
    *,
    scope: str = "user",
    max_entries: int = 2000,
    manifests: Iterable[Path] | None = None,
) -> list[dict[str, Any]]:
    """Index accepted editions from their own manifests, not from the draft."""
    entries: list[dict[str, Any]] = []
    for manifest_file in manifests if manifests is not None else _binder_manifest_files(binders_root):
        if len(entries) >= max_entries:
            return entries
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        binder_id = str(manifest.get("binder_id") or manifest_file.parents[1].name)
        edition = manifest.get("edition")
        edition_number = int(edition) if isinstance(edition, int) else None
        pins = [*(manifest.get("source_pins") or []), *(manifest.get("output_pins") or [])]
        has_verified_manifest = reference_pins.pins_verified(pins, manifest.get("pin_digest"))
        resolved = (
            reference_pins.resolve_pins(pins, store) if pins else {"state": "unavailable"}
        )
        entries.append(
            _entry(
                reference_id=f"edition:{binder_id}:{edition}",
                kind="edition_output",
                title=f"{binder_id} — edition {edition}",
                extract=_excerpt(
                    f"Edition {edition}; {manifest.get('sources_count', 0)} source(s); "
                    f"requirements verified: {bool(manifest.get('requirements_verified'))}"
                ),
                citation_text=f"{binder_id} edition {edition} @ {manifest.get('sha256', '')}",
                source_id=str(
                    (manifest.get("output_pins") or [{}])[0].get("source_id")
                    or f"edition:{binder_id}"
                ),
                revision=str((manifest.get("output_pins") or [{}])[0].get("revision") or ""),
                payload_sha256=str(manifest.get("sha256") or ""),
                output_sha256=str(manifest.get("sha256") or ""),
                binder_id=binder_id,
                edition=edition_number,
                published_at=str(manifest.get("created_at") or ""),
                scope=scope,
                state=resolved["state"],
            )
        )
        for pin in pins:
            entry = _pin_entry(
                pin,
                state=resolved["state"],
                title=f"{binder_id} {pin.get('reference_id', '')}",
                extract=_excerpt(
                    f"Pinned for {binder_id} edition {edition}; {pin.get('path', '')}"
                ),
                citation_text=f"{pin.get('reference_id', '')} @ {pin.get('revision', '')}",
                binder_id=binder_id,
                edition=edition_number,
                scope=scope,
            )
            entries.append(entry)
            if (
                has_verified_manifest
                and entry["kind"] == "binder_source"
                and edition_number
                and entry["reference_id"]
            ):
                # The same source label can point to different revisions across editions.
                entries.append({
                    **entry,
                    "reference_id": f"edition-source:{edition_number}:{entry['reference_id']}",
                })
    return entries


def _nugget_entries(
    store: VaultHistoryStore,
    nuggets_dir: Path,
    *,
    scope: str = "user",
    max_entries: int = 2000,
) -> list[dict[str, Any]]:
    """Index Nuggets by the citation they carry, ignoring unpinned legacy records."""
    entries: list[dict[str, Any]] = []
    if not nuggets_dir.is_dir():
        return entries
    for path in sorted(nuggets_dir.glob("nugget_*.json.gz"), reverse=True):
        if len(entries) >= max_entries:
            return entries
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, ValueError):
            continue
        citation = record.get("citation") or {}
        if not citation.get("revision"):
            continue
        extract = citation.get("extract") or {}
        component = record.get("component") or {}
        pin = {
            "kind": "nugget",
            "reference_id": citation.get("reference_id", ""),
            "source_id": citation.get("source_id", ""),
            "revision": citation.get("revision", ""),
            "payload_sha256": citation.get("payload_sha256", ""),
            "output_sha256": extract.get("sha256", ""),
            "path": citation.get("path", ""),
            "size": int(extract.get("byte_length") or 0),
        }
        resolved = reference_pins.resolve_pin(pin, store)
        entries.append(
            _entry(
                reference_id=pin["reference_id"],
                kind="nugget",
                title=str(component.get("id") or path.stem),
                extract=_excerpt(
                    str(extract.get("text") or f"inventory of {extract.get('files', 0)} file(s)")
                ),
                citation_text=f"{pin['reference_id']} @ {pin['revision']}",
                source_id=pin["source_id"],
                revision=pin["revision"],
                payload_sha256=pin["payload_sha256"],
                output_sha256=pin["output_sha256"],
                size=pin["size"],
                path=pin["path"],
                published_at=str(record.get("timestamp") or ""),
                scope=scope,
                state=resolved["state"],
            )
        )
    return entries


def _publication_entries(
    store: VaultHistoryStore,
    public_root: Path,
    *,
    scope: str = "user",
    max_entries: int = 2000,
) -> list[dict[str, Any]]:
    """Index what was actually distributed, from the immutable per-edition receipts."""
    entries: list[dict[str, Any]] = []
    editions_root = public_root / "editions"
    if not editions_root.is_dir():
        return entries
    for receipt_file in sorted(editions_root.glob("*/edition-*/receipt.json")):
        if len(entries) >= max_entries:
            return entries
        try:
            receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        binder_id = str(receipt.get("binder_id") or receipt_file.parents[1].name)
        edition = receipt.get("edition")
        revision = str(receipt.get("edition_pin") or "")
        source_id = str(receipt.get("edition_source_id") or "")
        if not source_id and revision:
            try:
                source_id = str(store.read_commit(revision).get("source_id") or "")
            except Exception:  # noqa: BLE001 - a missing commit reports unavailable below
                source_id = ""
        pin = {
            "kind": "publication",
            "reference_id": f"publication:{binder_id}:{edition}:{receipt.get('receipt_id', '')}",
            "source_id": source_id or f"edition:{binder_id}",
            "revision": revision,
            "payload_sha256": str(receipt.get("edition_sha256") or ""),
            "output_sha256": str(receipt.get("output_sha256") or ""),
            "path": str(receipt.get("output_path") or ""),
            "size": 0,
        }
        state = (
            reference_pins.resolve_pin(pin, store)["state"]
            if revision
            else reference_pins.STATE_UNAVAILABLE
        )
        entries.append(
            _entry(
                reference_id=pin["reference_id"],
                kind="publication",
                title=f"{binder_id} — edition {edition} published",
                extract=_excerpt(
                    f"Distributed edition {edition} to {receipt.get('target', 'local_static')}; "
                    f"output {receipt.get('output_sha256', '')[:12]}"
                ),
                citation_text=f"{binder_id} edition {edition} @ {receipt.get('edition_sha256', '')}",
                source_id=pin["source_id"],
                revision=revision,
                payload_sha256=pin["payload_sha256"],
                output_sha256=pin["output_sha256"],
                path=pin["path"],
                binder_id=binder_id,
                edition=int(edition) if isinstance(edition, int) else None,
                published_at=str(receipt.get("published_at") or ""),
                scope=scope,
                state=state,
            )
        )
    return entries


def _package_entries(
    packages: Iterable[Path | str],
    *,
    scope: str = "user",
    max_entries: int = 2000,
) -> list[dict[str, Any]]:
    """Index verified SPOOL packages, so an archive-only rebuild still searches."""
    from app.services.spool_package import load_manifest, verify_package

    entries: list[dict[str, Any]] = []
    for package in packages:
        if len(entries) >= max_entries:
            return entries
        root = Path(package).expanduser()
        try:
            verify_package(root)
            manifest = load_manifest(root)
        except Exception as exc:  # noqa: BLE001 - an unverified package is never indexed
            log.warning("Reference catalogue skipped package %s: %s", root, exc)
            continue
        for item in manifest.get("commits") or []:
            if len(entries) >= max_entries:
                return entries
            commit = item.get("commit") or {}
            revision = str(commit.get("id") or "")
            if not revision:
                continue
            event = str(commit.get("event") or "capture")
            package_name = root.name
            entries.append(
                _entry(
                    reference_id=f"spool:{package_name}:{revision}",
                    kind=EVENT_KINDS.get(event, "binder_source"),
                    title=Path(str(commit.get("path") or "package")).name,
                    extract=_excerpt(
                        f"Verified package {package_name}; "
                        f"{commit.get('original_bytes', 0)} bytes; event {event}"
                    ),
                    citation_text=f"{package_name} {revision}",
                    source_id=str(commit.get("source_id") or ""),
                    revision=revision,
                    payload_sha256=str(commit.get("payload_sha256") or ""),
                    size=int(commit.get("original_bytes") or 0),
                    path=str(commit.get("path") or ""),
                    package=str(root),
                    published_at=str(commit.get("created_at") or ""),
                    scope=scope,
                    state=reference_pins.STATE_PINNED,
                )
            )
    return entries


# ── rebuild, search and resolve ──────────────────────────────────────────


def _rank(entry: dict[str, Any]) -> tuple[int, int, int]:
    """Prefer a verified pin, then a Binder-attributed row, then the larger extract."""
    order = {
        reference_pins.STATE_PINNED: 2,
        reference_pins.STATE_REVISED: 1,
        reference_pins.STATE_UNAVAILABLE: 0,
    }
    return (order.get(entry["state"], 0), 1 if entry["binder_id"] else 0, len(entry["extract"]))


ENTRY_COLUMNS = (
    "reference_id",
    "kind",
    "scope",
    "title",
    "extract",
    "citation_text",
    "source_id",
    "revision",
    "payload_sha256",
    "output_sha256",
    "size",
    "path",
    "binder_id",
    "edition",
    "package",
    "published_at",
    "state",
    "updated_at",
)


def _insert(conn: sqlite3.Connection, entry: dict[str, Any]) -> None:
    placeholders = ", ".join("?" for _ in ENTRY_COLUMNS)
    conn.execute(
        f"INSERT OR REPLACE INTO reference_entries ({', '.join(ENTRY_COLUMNS)}) "
        f"VALUES ({placeholders})",
        tuple(entry[column] for column in ENTRY_COLUMNS),
    )
    conn.execute(
        """INSERT INTO reference_fts
           (reference_id, title, extract, citation_text, source_id, path)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            entry["reference_id"],
            entry["title"],
            entry["extract"],
            entry["citation_text"],
            entry["source_id"],
            entry["path"],
        ),
    )


def rebuild_catalogue(
    *,
    store: VaultHistoryStore | None = None,
    db_path: Path | str | None = None,
    binders_root: Path | str | None = None,
    nuggets_dir: Path | str | None = None,
    public_root: Path | str | None = None,
    packages: Iterable[Path | str] | None = None,
    scope: str = "user",
    max_entries: int = 5000,
) -> dict[str, Any]:
    """Rebuild the catalogue from archives. Idempotent and corpus-free."""
    history = store or VaultHistoryStore()
    entries: list[dict[str, Any]] = []
    entries.extend(_history_entries(history, scope=scope, max_entries=max_entries))
    entries.extend(
        _binder_entries(
            history,
            Path(binders_root) if binders_root else Path(settings.vault_root),
            scope=scope,
        )
    )
    entries.extend(
        _nugget_entries(
            history,
            Path(nuggets_dir) if nuggets_dir else Path(settings.udos_home) / "nuggets",
            scope=scope,
        )
    )
    entries.extend(
        _publication_entries(
            history,
            Path(public_root) if public_root else Path(settings.public_vault_root),
            scope=scope,
        )
    )
    entries.extend(_package_entries(packages or [], scope=scope))

    merged: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not entry["reference_id"] or not entry["revision"]:
            continue
        current = merged.get(entry["reference_id"])
        if current is None or _rank(entry) > _rank(current):
            merged[entry["reference_id"]] = entry

    path = Path(db_path) if db_path is not None else catalogue_path()
    conn = _connect(path)
    try:
        with conn:
            conn.execute("DELETE FROM reference_entries")
            conn.execute("DELETE FROM reference_fts")
            for entry in merged.values():
                _insert(conn, entry)
    finally:
        conn.close()

    kinds: dict[str, int] = {}
    states: dict[str, int] = {}
    for entry in merged.values():
        kinds[entry["kind"]] = kinds.get(entry["kind"], 0) + 1
        states[entry["state"]] = states.get(entry["state"], 0) + 1
    size = path.stat().st_size if path.is_file() else 0
    log.info("Reference catalogue rebuilt: %d entries from %d collected", len(merged), len(entries))
    return {
        "schema": CATALOGUE_SCHEMA,
        "db_path": str(path),
        "db_bytes": size,
        "entries": len(merged),
        "collected": len(entries),
        "kinds": kinds,
        "states": states,
        "sources": len({entry["source_id"] for entry in merged.values()}),
        "packages": [str(package) for package in (packages or [])],
        "timestamp": _now(),
    }


def _match_query(raw: str) -> str:
    words = re.findall(r"[\w\-]+", raw or "")
    if not words:
        return ""
    quoted = [f'"{word}"' for word in words[:-1]]
    quoted.append(f'"{words[-1]}"*')
    return " ".join(quoted)


def search_references(
    query: str,
    *,
    db_path: Path | str | None = None,
    scope: str | None = None,
    kind: str | None = None,
    binder_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Search by citation, title or extract. Scope filters before ranking."""
    path = Path(db_path) if db_path is not None else catalogue_path()
    if not path.is_file():
        return []
    conn = _connect(path)
    try:
        sql = "SELECT * FROM reference_entries"
        params: list[Any] = []
        match = _match_query(query)
        if match:
            sql += (
                " WHERE reference_id IN"
                " (SELECT reference_id FROM reference_fts WHERE reference_fts MATCH ?)"
            )
            params.append(match)
        else:
            sql += " WHERE 1=1"
        if scope:
            sql += " AND scope = ?"
            params.append(scope)
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        if binder_id:
            sql += " AND binder_id = ?"
            params.append(binder_id)
        sql += " ORDER BY kind, title LIMIT ?"
        params.append(max(1, min(int(limit), 500)))
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_reference(
    reference_id: str, *, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    path = Path(db_path) if db_path is not None else catalogue_path()
    if not path.is_file() or not reference_id:
        return None
    conn = _connect(path)
    try:
        row = conn.execute(
            "SELECT * FROM reference_entries WHERE reference_id = ?", (reference_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def _pin_from_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": entry["kind"],
        "reference_id": entry["reference_id"],
        "source_id": entry["source_id"],
        "revision": entry["revision"],
        "payload_sha256": entry["payload_sha256"],
        "output_sha256": entry["output_sha256"],
        "path": entry["path"],
        "size": entry["size"],
    }


def resolve_reference(
    reference_id: str,
    *,
    store: VaultHistoryStore | None = None,
    db_path: Path | str | None = None,
    include_preview: bool = False,
) -> dict[str, Any]:
    """Resolve a stored reference against the history or package it names."""
    entry = get_reference(reference_id, db_path=db_path)
    if entry is None:
        return {"reference_id": reference_id, "state": "missing", "verified": False}
    if entry.get("package"):
        from app.services.spool_package import load_manifest, verify_package

        package = Path(entry["package"])
        try:
            verify_package(package)
            manifest = load_manifest(package)
        except Exception as exc:  # noqa: BLE001 - a broken package is refused, not trusted
            return {
                "reference_id": reference_id,
                "state": reference_pins.STATE_UNAVAILABLE,
                "verified": False,
                "reason": f"package_unavailable: {exc}",
            }
        commits = [
            item.get("commit") or {}
            for item in manifest.get("commits") or []
            if (item.get("commit") or {}).get("id") == entry["revision"]
        ]
        if not commits:
            return {
                "reference_id": reference_id,
                "state": reference_pins.STATE_UNAVAILABLE,
                "verified": False,
                "reason": "commit_missing_from_package",
            }
        verified = commits[0].get("payload_sha256") == entry["payload_sha256"]
        return {
            "schema": reference_pins.PIN_SCHEMA,
            "reference_id": reference_id,
            "kind": entry["kind"],
            "source_id": entry["source_id"],
            "revision": entry["revision"],
            "payload_sha256": entry["payload_sha256"],
            "output_sha256": entry["output_sha256"],
            "head": None,
            "verified": bool(verified),
            "state": reference_pins.STATE_PINNED if verified else reference_pins.STATE_UNAVAILABLE,
            "reason": "" if verified else "payload_digest_mismatch",
            "package": str(package),
        }
    store = store or VaultHistoryStore()
    resolved = reference_pins.resolve_pin(_pin_from_entry(entry), store)
    if include_preview and resolved["verified"]:
        try:
            payload = store.payload_for(resolved["revision"])
            if sha256(payload).hexdigest() != resolved["payload_sha256"]:
                raise HistoryCorrupt("Pinned payload digest changed")
        except (HistoryCorrupt, OSError, ValueError):
            return {**resolved, "state": "unavailable", "verified": False, "reason": "payload_unavailable"}
        try:
            # Bound the response and omit binary payloads from the text reader.
            sample = payload[:16384]
            decoder = codecs.getincrementaldecoder("utf-8")()
            preview = decoder.decode(sample, final=len(sample) == len(payload))
            if "\0" not in preview:
                resolved["preview"] = preview
                resolved["preview_truncated"] = len(sample) < len(payload)
        except UnicodeDecodeError:
            pass
    resolved["title"] = entry["title"]
    resolved["citation_text"] = entry["citation_text"]
    return resolved


def refresh_binder_edition(
    manifest_path: Path, *, store: VaultHistoryStore | None = None,
    db_path: Path | None = None,
) -> None:
    """Index one committed edition without rescanning other archive sources."""
    entries = _binder_entries(
        store or VaultHistoryStore(), manifest_path.parent, manifests=[manifest_path]
    )
    if not entries:
        raise ValueError("The accepted edition manifest could not be indexed.")
    path = db_path or catalogue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect(path)
    try:
        with conn:
            for entry in entries:
                if entry["revision"]:
                    conn.execute("DELETE FROM reference_fts WHERE reference_id = ?", (entry["reference_id"],))
                    _insert(conn, entry)
    finally:
        conn.close()


def latest_binder_source_reference(
    binder_id: str, source_id: str | None = None, *, db_path: Path | str | None = None
) -> str:
    """Find a normalized Markdown source in the latest indexed Binder edition."""
    path = Path(db_path) if db_path is not None else catalogue_path()
    if not path.is_file():
        raise ValueError("The Binder reference catalogue needs to be built.")
    conn = _connect(path)
    try:
        rows = conn.execute(
            """
            SELECT reference_id
            FROM reference_entries
            WHERE binder_id = :binder AND scope = 'user' AND kind = 'binder_source'
              AND edition = (
                  SELECT MAX(edition) FROM reference_entries
                  WHERE binder_id = :binder AND scope = 'user' AND kind = 'edition_output'
                    AND reference_id = 'edition:' || :binder || ':' || edition
              )
              AND reference_id GLOB 'edition-source:*:normalized' AND package = ''
              AND (:source IS NULL OR source_id = :source)
            ORDER BY reference_id
            LIMIT 2
            """,
            {"binder": binder_id, "source": source_id},
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        raise ValueError("No matching Markdown source is indexed for the latest Binder edition.")
    if len(rows) > 1:
        raise ValueError("The latest Binder edition has multiple Markdown sources. Select a source ID.")
    return rows[0]["reference_id"]


def read_binder_source_excerpt(
    binder_id: str,
    reference_id: str,
    *,
    store: VaultHistoryStore | None = None,
    db_path: Path | str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Read a bounded, exact Markdown revision from a personal Binder edition."""
    entry = get_reference(reference_id, db_path=db_path)
    if (
        not entry
        or not reference_id.startswith("edition-source:")
        or entry["scope"] != "user"
        or entry["kind"] != "binder_source"
        or not entry["edition"]
        or entry["binder_id"] != binder_id
        or entry["package"]
        or Path(entry["path"]).suffix.lower() != ".md"
    ):
        raise ValueError("Choose an indexed Markdown source from the specified Binder edition.")

    history = store or VaultHistoryStore()
    pin = reference_pins.resolve_pin(_pin_from_entry(entry), history, verify_payload=False)
    if not pin["verified"]:
        raise ValueError("The pinned Binder source revision is unavailable.")
    commit = history.read_commit(pin["revision"])
    if not 0 < commit["original_bytes"] <= 32_000:
        raise ValueError("The pinned source is outside the excerpt size limit.")
    try:
        excerpt = history.payload_for(pin["revision"]).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("The pinned source is not UTF-8 Markdown.") from exc
    if not excerpt.strip() or len(excerpt) > 8000:
        raise ValueError("The pinned source must contain 1 to 8,000 characters.")

    return excerpt, {
        "binder_id": binder_id,
        "edition": entry["edition"],
        "reference_id": reference_id,
        "revision": pin["revision"],
        "payload_sha256": pin["payload_sha256"],
    }


def catalogue_stats(*, db_path: Path | str | None = None) -> dict[str, Any]:
    """Counts by kind and state plus the on-disk size, for receipts and health."""
    path = Path(db_path) if db_path is not None else catalogue_path()
    if not path.is_file():
        return {"schema": CATALOGUE_SCHEMA, "db_path": str(path), "entries": 0, "db_bytes": 0}
    conn = _connect(path)
    try:
        kinds = {
            row["kind"]: row["count"]
            for row in conn.execute(
                "SELECT kind, COUNT(*) AS count FROM reference_entries GROUP BY kind"
            )
        }
        states = {
            row["state"]: row["count"]
            for row in conn.execute(
                "SELECT state, COUNT(*) AS count FROM reference_entries GROUP BY state"
            )
        }
        total = conn.execute("SELECT COUNT(*) AS count FROM reference_entries").fetchone()["count"]
    finally:
        conn.close()
    return {
        "schema": CATALOGUE_SCHEMA,
        "db_path": str(path),
        "db_bytes": path.stat().st_size,
        "entries": total,
        "kinds": kinds,
        "states": states,
    }
