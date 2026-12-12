"""Unified Library Index — consolidates all vault sources into a
single searchable index under ``$UDOS_HOME/indices``.

Vault topology (3 types, see backend/app/api/vault_api.py) — every root is
resolved from settings (env > ``$UDOS_HOME/data/vault_paths.json`` > the
documented defaults ``~/Documents/Vault`` / ``~/Documents/Shared`` / ``~/Public``):
  user   -> settings.vault_root          (personal vault)
  shared -> settings.shared_vault_root   (team vaults)
  public -> settings.public_vault_root   (published/system/community vaults)

Note: ~/Code/ is NOT a vault — it is the Developer Lane codebase.

The index is stored as SQLite at ``$UDOS_HOME/indices/library.db`` with
FTS5 for full-text search across all sources.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.services.office_files import DOCS, EXTERNAL_ONLY, SHEETS, SLIDES

log = logging.getLogger("ucore.library_index")

INDEX_DIR = settings.udos_home / "indices"
INDEX_DB = INDEX_DIR / "library.db"

def get_default_vault_paths() -> dict[str, Path]:
    paths = {
        "user": settings.vault_root,
        "shared": settings.shared_vault_root,
        "public": settings.public_vault_root,
    }
    # Add educational & revival manuals if present
    ucode_manual = settings.udos_root / "uCode" / "docs" / "manual"
    if ucode_manual.exists():
        paths["manual"] = ucode_manual
    sonic_manual = settings.udos_root / "SonicScrewdriver" / "docs" / "manual"
    if sonic_manual.exists():
        paths["sonic"] = sonic_manual
    return paths

VAULT_PATHS = get_default_vault_paths()

SUPPORTED_EXTENSIONS = DOCS | SHEETS | SLIDES | {
    ".md", ".yaml", ".yml", ".json", ".txt", ".csv", ".py",
    ".ts", ".tsx", ".js", ".jsx", ".vue",
}
EXCLUDE_DIRS = {
    ".git", "node_modules", "__pycache__", ".next",
    ".obsidian", ".vscode", "dist", ".mypy_cache",
    ".pytest_cache", ".venv", "venv", "Originals",
    # Machine-written Feed state, not knowledge: ``Memory/Activity`` changes on every
    # vault sync, so indexing it made the content-hash gate flap on schedule rather than
    # on change. The activity is already pruned by ``activity_prune`` and belongs to Feed.
    "Activity",
}

# Additional workspaces (user-registered vaults/folders) ---------------
WORKSPACES_FILE = settings.udos_home / "workspaces.json"
# Workspaces may only be selected from the shared/public vault roots.
WORKSPACE_ROOTS = [settings.shared_vault_root, settings.public_vault_root]


def _within_workspace_roots(path: Path) -> bool:
    try:
        resolved = path.expanduser().resolve()
    except Exception:
        return False
    for root in WORKSPACE_ROOTS:
        try:
            if resolved.is_relative_to(root.expanduser().resolve()):
                return True
        except Exception:
            continue
    return False


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return slug or "workspace"


def _load_workspaces() -> list[dict[str, Any]]:
    if not WORKSPACES_FILE.exists():
        return []
    try:
        data = json.loads(WORKSPACES_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_workspaces(workspaces: list[dict[str, Any]]) -> None:
    WORKSPACES_FILE.parent.mkdir(parents=True, exist_ok=True)
    WORKSPACES_FILE.write_text(
        json.dumps(workspaces, indent=2), encoding="utf-8",
    )


def list_workspaces() -> list[dict[str, Any]]:
    workspaces: list[dict[str, Any]] = []
    for ws in _load_workspaces():
        path = Path(str(ws.get("path") or "")).expanduser()
        name = str(ws.get("name") or "") or path.name or "Workspace"
        workspaces.append({
            "name": name,
            "path": str(path),
            "source": str(ws.get("source") or _slugify(name)),
            "exists": path.exists() and path.is_dir(),
        })
    return workspaces


def register_workspace(name: str, path_value: str) -> dict[str, Any]:
    """Register an existing vault/folder as an additional workspace."""
    path = Path(path_value).expanduser()
    if not path.exists() or not path.is_dir():
        raise ValueError(f"Not an existing directory: {path}")
    if not _within_workspace_roots(path):
        raise ValueError(
            "Workspaces must live under the configured shared or public vault root",
        )
    safe_name = (name or "").strip() or path.name or "Workspace"
    source = _slugify(safe_name)
    workspaces = [
        w for w in _load_workspaces()
        if str(w.get("path") or "") != str(path)
        or (w.get("source") or "") != source
    ]
    workspaces.append({
        "name": safe_name,
        "path": str(path),
        "source": source,
    })
    _save_workspaces(workspaces)

    # Index the workspace files immediately so they appear in the sidebar.
    count = _index_source_entries(source, path)

    return {
        "name": safe_name,
        "path": str(path),
        "source": source,
        "files": count,
    }


def _index_source_entries(source: str, root: Path) -> int:
    """Scan a source root and upsert all its entries into the index."""
    entries = _scan_source(source, root)
    conn = sqlite3.connect(str(INDEX_DB))
    _ensure_schema(conn)
    for entry in entries:
        _upsert_entry(conn, entry)
    conn.commit()
    conn.close()
    return len(entries)


def remove_workspace(source: str) -> dict[str, Any]:
    """Unregister an added workspace (files on disk are left untouched)."""
    workspaces = [
        w for w in _load_workspaces()
        if (w.get("source") or "") != source
    ]
    _save_workspaces(workspaces)
    return {"status": "ok", "source": source}


def workspace_root(source: str) -> Path | None:
    """Resolve the filesystem root for a source (user vault or added workspace)."""
    if source == "user":
        return settings.vault_root
    for ws in list_workspaces():
        if ws.get("source") == source:
            return Path(ws["path"])
    return None


def create_workspace_file(
    source: str, title: str, filename: str, binder: str, content: str,
) -> dict[str, Any]:
    """Create a markdown file (optionally inside a binder subfolder) in a workspace."""
    root = workspace_root(source)
    if root is None:
        raise ValueError(f"Unknown workspace: {source}")
    if not root.exists():
        raise ValueError(f"Workspace path does not exist: {root}")

    clean_title = (title or "").strip() or "Untitled"
    safe_name = (filename or "").strip() or (
        re.sub(r"[^a-zA-Z0-9._ -]+", "-", clean_title).strip().replace(" ", "-")
        + ".md"
    )
    if not safe_name.lower().endswith(".md"):
        safe_name += ".md"
    if any(part in safe_name for part in ("..", "/", "\\")):
        raise ValueError("Invalid filename")

    safe_binder = (binder or "").strip()
    if any(part in safe_binder for part in ("..", "/", "\\")):
        raise ValueError("Invalid binder name")

    target = root
    if source == "user":
        if safe_binder:
            from app.flow.binder_engine import get_binder_documents_dir

            target = get_binder_documents_dir(safe_binder)
        else:
            target = root / "Sandbox"
    elif safe_binder:
        target = root / safe_binder
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("Destination must remain within the workspace")
    target.mkdir(parents=True, exist_ok=True)

    body = content or f"# {clean_title}\n\n"
    out = target / safe_name
    out.write_text(body, encoding="utf-8")

    _index_source_entries(source, root)
    return {
        "status": "ok",
        "path": str(out),
        "source": source,
        "binder": safe_binder or None,
    }


def browse_directory(path_value: str) -> dict[str, Any]:
    """List subdirectories for the Add-Workspace picker, restricted to the
    configured shared/public roots. Returns dirs as {name, path} with absolute paths."""
    requested = Path(path_value or "").expanduser()

    def roots_view() -> dict[str, Any]:
        return {
            "path": "",
            "parent": None,
            "name": "Workspaces",
            "dirs": [
                {"name": root.name, "path": str(root)}
                for root in WORKSPACE_ROOTS
            ],
        }

    if not path_value.strip() or not requested.exists():
        return roots_view()
    if not _within_workspace_roots(requested):
        return roots_view()
    if not requested.is_dir():
        requested = requested.parent

    try:
        dirs = sorted(
            (
                d for d in requested.iterdir()
                if d.is_dir() and not d.name.startswith((".", "@", "_"))
            ),
            key=lambda d: d.name.lower(),
        )
    except Exception:
        dirs = []

    root = next(
        (
            r for r in WORKSPACE_ROOTS
            if requested.resolve().is_relative_to(r.expanduser().resolve())
        ),
        None,
    )
    parent = str(requested.parent) if root is not None and requested != root else None
    return {
        "path": str(requested),
        "parent": parent,
        "name": requested.name or str(requested),
        "dirs": [{"name": d.name, "path": str(d)} for d in dirs],
    }


FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


# Schema -------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS library_entries (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    source TEXT NOT NULL,
    vault_layer TEXT NOT NULL,
    binder TEXT,
    mission TEXT,
    tags_json TEXT,
    type TEXT DEFAULT 'file',
    extension TEXT,
    size INTEGER DEFAULT 0,
    content_sha256 TEXT,
    modified_at TEXT,
    created_at TEXT,
    is_readonly INTEGER DEFAULT 0,
    is_shared INTEGER DEFAULT 0,
    is_published INTEGER DEFAULT 0,
    frontmatter_json TEXT,
    preview TEXT,
    indexed_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS library_fts
USING fts5(
    id UNINDEXED,
    filename,
    title,
    preview,
    body,
    tags,
    source UNINDEXED,
    path UNINDEXED
);

CREATE TABLE IF NOT EXISTS index_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


# Frontmatter --------------------------------------------------------

def _parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """Extract YAML frontmatter. Returns (frontmatter, body)."""
    match = FRONTMATTER_RE.match(content)
    if not match:
        return {}, content
    body = content[match.end():]
    try:
        import yaml
        fm = yaml.safe_load(match.group(1))
        if not isinstance(fm, dict):
            fm = {}
    except Exception:
        fm = {}
    return fm, body


def _knowledge_metadata(
    frontmatter: dict, body: str, topic_folder: str = "",
) -> dict:
    """Project authored metadata and legacy guide headers into the index."""
    header_match = re.match(
        r"\s*(?:#[ \t][^\r\n]+\r?\n\s*)?"
        r"((?:\*\*(?:Topic|Category|Difficulty|Generated):\*\*[^\r\n]*\r?\n?)+)",
        body[:1200],
    )
    header = header_match[1] if header_match else ""
    legacy = dict(re.findall(
        r"(?m)^\*\*(Topic|Category|Difficulty|Generated):\*\*\s+([^\r\n]+)", header,
    ))
    origin = frontmatter.get("origin")
    origin = origin if isinstance(origin, dict) else {}
    references = frontmatter.get("related") or frontmatter.get("references") or []
    if isinstance(references, str):
        references = [references]
    from app.services.doclang_bridge import extract_wiki_links

    references = [item for item in references if isinstance(item, str)] if isinstance(references, list) else []
    references.extend(link["target"] for link in extract_wiki_links(body[:500000]) if link["target"])
    needs = frontmatter.get("needs", [])
    needs = [item for item in needs if isinstance(item, str)] if isinstance(needs, list) else []
    if topic_folder and re.search(r"\[Placeholder\s*-", body, re.IGNORECASE):
        needs.append("enhancement")
    if topic_folder == "contributor" and body.strip() and not re.search(r"(?m)^#\s", body):
        needs.append("formatting")
    topic = frontmatter.get("topic") or frontmatter.get("category")
    topic = topic or legacy.get("Topic") or legacy.get("Category") or topic_folder
    return {
        "uid": str(frontmatter.get("uid") or ""),
        "topic": str(topic or "").strip(),
        "difficulty": str(frontmatter.get("difficulty") or legacy.get("Difficulty") or ""),
        "origin_date": str(origin.get("date") or frontmatter.get("origin_date")
                           or legacy.get("Generated") or frontmatter.get("created") or ""),
        "origin_time": str(origin.get("time") or frontmatter.get("origin_time") or ""),
        "origin_place": str(origin.get("place") or frontmatter.get("origin_place") or ""),
        "version": str(frontmatter.get("version") or ""),
        "revision": str(frontmatter.get("revision") or ""),
        "status": str(frontmatter.get("status") or ("Needs review" if needs else "")),
        "needs": list(dict.fromkeys(needs)),
        "references": list(dict.fromkeys(references)),
    }


def _get_preview(content: str, max_chars: int = 300) -> str:
    """Extract first paragraph as preview."""
    clean = FRONTMATTER_RE.sub("", content)
    lines = []
    for line in clean.split("\n"):
        stripped = line.strip()
        if stripped:
            lines.append(stripped)
        if len("\n".join(lines)) > max_chars:
            break
    return "\n".join(lines)[:max_chars]


# Scanner ------------------------------------------------------------

def _sha256_file(path: Path) -> str:
    """Content identity for an indexed file.

    Read in chunks so a large archive costs memory nothing extra; the hash is of the
    bytes on disk, which is what makes "the index still describes this file" a fact
    rather than an assumption about mtime.
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _scan_source(source: str, base_path: Path) -> list[dict[str, Any]]:
    """Scan a single vault source for indexable files."""
    import os

    entries: list[dict[str, Any]] = []
    if not base_path.exists():
        log.debug("Source path missing: %s", base_path)
        return entries

    source_layer = source.title()

    for root, dirs, files in os.walk(base_path):
        # Hidden directories are not knowledge: they are runtime state (``.local``), tool
        # metadata (``.git``, ``.obsidian``) or intake caches. Indexing them put
        # ``~/Public/.local/transport/README.md`` into search results beside real canon.
        dirs[:] = [
            d for d in dirs
            if d not in EXCLUDE_DIRS and not d.startswith(".")
        ]

        for fname in files:
            fpath = Path(root) / fname
            ext = fpath.suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS or fpath.is_symlink():
                continue

            try:
                stat = fpath.stat()
                content = "" if ext in EXTERNAL_ONLY else fpath.read_text(
                    encoding="utf-8", errors="replace",
                )
                digest = _sha256_file(fpath)
            except Exception:
                continue

            fm, body = (
                _parse_frontmatter(content)
                if ext == ".md"
                else ({}, content)
            )
            tags = fm.get("tags", [])
            if isinstance(tags, str):
                tags = [tags]
            tags = [str(t) for t in tags] if isinstance(tags, list) else []

            # Add folder-based tags
            rel_parent = fpath.relative_to(base_path).parent
            for part in rel_parent.parts:
                if part not in (".", "") and not part.startswith("_"):
                    if part not in tags:
                        tags.append(part)

            parts = fpath.relative_to(base_path).parts
            topic_folder = parts[1] if source == "public" and len(parts) > 2 and parts[0] == "global-knowledge" else ""
            if ext == ".md":
                fm = {**fm, "_knowledge_index": _knowledge_metadata(fm, body, topic_folder)}

            entry_id = f"{source}:{fpath.relative_to(base_path)}"
            entry_id = re.sub(r"[^a-zA-Z0-9_:./-]", "_", entry_id)

            # Public vault contents are read-only
            is_readonly = (source == "public")

            title = fm.get("title") or fpath.stem.replace("-", " ").replace("_", " ").title()

            entries.append({
                "id": entry_id,
                "path": str(fpath),
                "filename": fpath.name,
                "title": title,
                "source": source,
                "vault_layer": source_layer,
                "binder": (
                    str(fm.get("binder") or "") or None
                ),
                "mission": str(fm.get("mission") or "") or None,
                "tags": tags,
                "type": "file",
                "extension": ext[1:] if ext else "",
                "size": stat.st_size,
                "content_sha256": digest,
                "modified_at": datetime.fromtimestamp(
                    stat.st_mtime, tz=UTC,
                ).isoformat(),
                "created_at": datetime.fromtimestamp(
                    stat.st_ctime, tz=UTC,
                ).isoformat(),
                "is_readonly": is_readonly,
                "is_shared": source == "shared",
                "is_published": source == "public",
                "frontmatter": fm,
                "preview": _get_preview(body),
                "body": body[:500000],
            })

    log.info("Scanned %s: %d files", source, len(entries))
    return entries


# Index Builder ------------------------------------------------------

def _ensure_schema(conn: sqlite3.Connection) -> None:
    """Create tables if missing, add newer columns, and ensure FTS has body.

    ``content_sha256`` is added to existing databases in place: it is the marker that
    makes index freshness a comparison rather than an assumption, so an old index must
    gain the column rather than be rebuilt from scratch to get it.
    """
    conn.executescript(SCHEMA_SQL)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(library_entries)")}
    if "content_sha256" not in columns:
        log.info("Migrating library_entries to add content_sha256")
        conn.execute("ALTER TABLE library_entries ADD COLUMN content_sha256 TEXT")
        conn.commit()
    try:
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='library_fts'",
        ).fetchone()
        if row and "body" not in row[0]:
            log.info("Migrating library_fts schema to include body column")
            conn.execute("DROP TABLE IF EXISTS library_fts")
            conn.execute(
                """
                CREATE VIRTUAL TABLE library_fts
                USING fts5(
                    id UNINDEXED,
                    filename,
                    title,
                    preview,
                    body,
                    tags,
                    source UNINDEXED,
                    path UNINDEXED
                )
                """,
            )
    except Exception as e:
        log.warning("FTS schema check: %s", e)


def _upsert_entry(
    conn: sqlite3.Connection, entry: dict[str, Any],
) -> None:
    """Insert or replace a single entry + FTS row."""
    now = datetime.now(UTC).isoformat()
    tags_json = json.dumps(entry["tags"], default=str)
    fm_json = json.dumps(entry["frontmatter"], default=str)
    title = entry["frontmatter"].get("title") or entry["filename"]
    knowledge = entry["frontmatter"].get("_knowledge_index", {})
    index_terms = [*entry["tags"], knowledge.get("uid"), knowledge.get("topic"),
                   knowledge.get("status"), *knowledge.get("needs", [])]

    # Reclaim a path that is already owned by another source (e.g. an added
    # workspace overlapping a built-in vault) so the new source wins.
    existing = conn.execute(
        "SELECT id FROM library_entries WHERE path = ? AND id != ?",
        (entry["path"], entry["id"]),
    ).fetchone()
    if existing:
        conn.execute(
            "DELETE FROM library_fts WHERE id = ?", (existing[0],),
        )
        conn.execute(
            "DELETE FROM library_entries WHERE id = ?", (existing[0],),
        )

    conn.execute(
        """
        INSERT INTO library_entries
        (id, path, filename, source, vault_layer, binder, mission,
         tags_json, type, extension, size, content_sha256, modified_at, created_at,
         is_readonly, is_shared, is_published, frontmatter_json,
         preview, indexed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          path = excluded.path,
          filename = excluded.filename,
          source = excluded.source,
          vault_layer = excluded.vault_layer,
          binder = excluded.binder,
          mission = excluded.mission,
          tags_json = excluded.tags_json,
          extension = excluded.extension,
          size = excluded.size,
          content_sha256 = excluded.content_sha256,
          modified_at = excluded.modified_at,
          created_at = excluded.created_at,
          is_readonly = excluded.is_readonly,
          is_shared = excluded.is_shared,
          is_published = excluded.is_published,
          frontmatter_json = excluded.frontmatter_json,
          preview = excluded.preview,
          indexed_at = excluded.indexed_at
        """,
        (
            entry["id"], entry["path"], entry["filename"],
            entry["source"], entry["vault_layer"],
            entry["binder"], entry["mission"],
            tags_json, entry["type"], entry["extension"],
            entry["size"], entry.get("content_sha256"), entry["modified_at"],
            entry["created_at"],
            int(entry["is_readonly"]), int(entry["is_shared"]),
            int(entry["is_published"]), fm_json,
            entry["preview"], now,
        ),
    )

    # Update FTS
    conn.execute(
        "DELETE FROM library_fts WHERE id = ?", (entry["id"],),
    )
    conn.execute(
        """
        INSERT INTO library_fts
        (id, filename, title, preview, body, tags, source, path)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entry["id"], entry["filename"], title,
            entry["preview"], entry.get("body", ""),
            " ".join(term for term in index_terms if term),
            entry["source"], entry["path"],
        ),
    )


def build_index(
    sources: list[str] | None = None,
    vault_paths: dict[str, Path] | None = None,
) -> dict[str, Any]:
    """Build the unified library index from all vault sources."""
    paths = dict(vault_paths) if vault_paths is not None else dict(VAULT_PATHS)
    # Include user-registered additional workspaces (vaults/folders)
    # only for the default full build — not when a caller scopes paths.
    if vault_paths is None:
        for ws in list_workspaces():
            if ws.get("source"):
                paths[ws["source"]] = Path(ws["path"])

    # A workspace nested inside another indexes the same files twice: the registry here
    # holds both ``~/Public`` and ``~/Public/global-knowledge``, so all 248 canon
    # documents appeared under two sources and every search returned them twice. Keep
    # the outer workspace and skip the inner one rather than rewriting the user's config.
    skipped_nested: list[dict[str, str]] = []
    for source, path in list(paths.items()):
        for other_source, other_path in paths.items():
            if other_source == source:
                continue
            try:
                nested = path.resolve().is_relative_to(other_path.resolve())
            except (OSError, ValueError):
                continue
            if nested and path.resolve() != other_path.resolve():
                skipped_nested.append(
                    {"source": source, "path": str(path), "inside": other_source}
                )
                del paths[source]
                break
    if skipped_nested:
        log.info("Skipping nested workspaces: %s", skipped_nested)

    target_sources = sources or list(paths.keys())

    INDEX_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(INDEX_DB))
    _ensure_schema(conn)

    total_indexed = 0
    source_stats: list[dict[str, Any]] = []

    for source in target_sources:
        base_path = paths.get(source)
        if not base_path or not base_path.exists():
            source_stats.append({
                "source": source,
                "path": str(base_path) if base_path else None,
                "files": 0,
                "status": "missing",
            })
            continue

        entries = _scan_source(source, base_path)
        # Replace this source as one transaction so moved files lose their old references.
        conn.execute("DELETE FROM library_fts WHERE source = ?", (source,))
        conn.execute("DELETE FROM library_entries WHERE source = ?", (source,))
        for entry in entries:
            _upsert_entry(conn, entry)

        total_indexed += len(entries)
        source_stats.append({
            "source": source,
            "path": str(base_path),
            "files": len(entries),
            "status": "ok",
        })

    # A full build also prunes sources that are no longer configured, so the index
    # describes the current workspace set instead of accumulating orphans: 7 732 rows
    # for a source nobody scans any more made 65% of the index point at dead paths.
    pruned = 0
    if vault_paths is None:
        known = set(target_sources)
        for (source,) in conn.execute(
            "SELECT DISTINCT source FROM library_entries"
        ).fetchall():
            if source not in known:
                conn.execute("DELETE FROM library_fts WHERE source = ?", (source,))
                pruned += conn.execute(
                    "SELECT COUNT(*) FROM library_entries WHERE source = ?", (source,)
                ).fetchone()[0]
                conn.execute("DELETE FROM library_entries WHERE source = ?", (source,))
                log.info("Pruned index rows for retired source: %s", source)

    # Update meta. ``total_entries`` is what the table actually holds, not what this
    # run indexed: the row said 2 587 while the table held 10 071, because a scoped
    # build overwrote the total with its own count.
    now = datetime.now(UTC).isoformat()
    stored_total = conn.execute("SELECT COUNT(*) FROM library_entries").fetchone()[0]
    conn.execute(
        "INSERT OR REPLACE INTO index_meta (key, value) VALUES (?, ?)",
        ("last_build", now),
    )
    conn.execute(
        "INSERT OR REPLACE INTO index_meta (key, value) VALUES (?, ?)",
        ("total_entries", str(stored_total)),
    )

    conn.commit()
    conn.close()

    log.info(
        "Library index built: %d entries across %d sources",
        total_indexed, len(target_sources),
    )

    return {
        "status": "completed",
        "index_path": str(INDEX_DB),
        "total_indexed": total_indexed,
        "pruned": pruned,
        "skipped_nested": skipped_nested,
        "stored_rows": stored_total,
        "sources": source_stats,
        "timestamp": now,
    }


# Search -------------------------------------------------------------

def _format_fts_query(raw_query: str) -> str:
    """Format raw query into safe FTS5 query with prefix matching on the last term."""
    words = re.findall(r"[\w\-]+", raw_query)
    if not words:
        return ""
    if len(words) == 1:
        return f'"{words[0]}"*'
    terms = [f'"{w}"' for w in words[:-1]]
    terms.append(f'"{words[-1]}"*')
    return " ".join(terms)


def search(
    query: str,
    source: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Full-text search across the unified library index with multi-tier ranking and highlighting."""
    if not INDEX_DB.exists():
        return []

    conn = sqlite3.connect(str(INDEX_DB))
    conn.row_factory = sqlite3.Row

    rows: list[sqlite3.Row] = []
    clean_q = query.strip()
    if clean_q in {"", "*"}:
        if source:
            sql = """
                SELECT * FROM library_entries
                WHERE source = ?
                ORDER BY modified_at DESC, path ASC
                LIMIT ? OFFSET ?
            """
            rows = conn.execute(sql, (source, limit, offset)).fetchall()
        else:
            sql = """
                SELECT * FROM library_entries
                ORDER BY modified_at DESC, path ASC
                LIMIT ? OFFSET ?
            """
            rows = conn.execute(sql, (limit, offset)).fetchall()
    else:
        match_query = _format_fts_query(clean_q)
        if not match_query:
            conn.close()
            return []

        try:
            sql = """
                SELECT le.*,
                       fts.title as fts_title,
                       snippet(library_fts, -1, '<mark>', '</mark>', '...', 18) as snippet_html
                FROM library_entries le
                JOIN library_fts fts ON le.id = fts.id
                WHERE library_fts MATCH ?
            """
            params: list[Any] = [match_query]
            if source:
                sql += " AND le.source = ?"
                params.append(source)

            sql += """
                ORDER BY
                    CASE
                        WHEN lower(fts.title) = lower(?) THEN 1
                        WHEN lower(le.filename) = lower(?) THEN 2
                        WHEN lower(fts.title) LIKE ? || '%' THEN 3
                        WHEN lower(fts.title) LIKE '%' || ? || '%' THEN 4
                        ELSE 5
                    END,
                    rank
                LIMIT ?
            """
            params.extend([clean_q, clean_q, clean_q, clean_q, limit])
            rows = conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            # Fallback to direct MATCH without snippet/rank if old table schema
            fallback_sql = """
                SELECT le.* FROM library_entries le
                JOIN library_fts fts ON le.id = fts.id
                WHERE library_fts MATCH ?
            """
            fparams: list[Any] = [match_query]
            if source:
                fallback_sql += " AND le.source = ?"
                fparams.append(source)
            fallback_sql += " LIMIT ?"
            fparams.append(limit)
            try:
                rows = conn.execute(fallback_sql, fparams).fetchall()
            except Exception:
                rows = []

    results = []
    roots = get_default_vault_paths()
    for row in rows:
        path = Path(row["path"])
        reader_source = row["source"]
        if reader_source not in roots or not path.is_relative_to(roots[reader_source]):
            reader_source = next((name for name, root in roots.items() if path.is_relative_to(root)), None)
        relative_path = path.relative_to(roots[reader_source]).as_posix() if reader_source is not None else None
        title = ""
        fm = {}
        if "frontmatter_json" in row.keys() and row["frontmatter_json"]:
            try:
                fm = json.loads(row["frontmatter_json"])
                title = fm.get("title") or ""
            except (ValueError, AttributeError):
                fm = {}
        if not title and "fts_title" in row.keys() and row["fts_title"]:
            title = row["fts_title"]
        if not title:
            title = Path(row["filename"]).stem.replace("-", " ").replace("_", " ").title()

        snippet = (
            row["snippet_html"]
            if "snippet_html" in row.keys() and row["snippet_html"]
            else row["preview"]
        )

        results.append({
            "type": row["type"],
            "id": row["id"],
            "path": row["path"],
            "reader_source": "vault" if reader_source == "user" else reader_source,
            "relative_path": relative_path,
            "filename": row["filename"],
            "title": title,
            "source": row["source"],
            "vault_layer": row["vault_layer"],
            "binder": row["binder"],
            "mission": row["mission"],
            "is_readonly": bool(row["is_readonly"]),
            "knowledge": fm.get("_knowledge_index") or _knowledge_metadata(fm, ""),
            "tags": json.loads(row["tags_json"] or "[]"),
            "extension": row["extension"],
            "size": row["size"],
            "modified_at": row["modified_at"],
            "preview": row["preview"],
            "snippet": snippet,
        })

    conn.close()
    return results


# Stats --------------------------------------------------------------

def verify_content(limit: int = 50) -> dict[str, Any]:
    """Compare the index against the files it describes, by content hash.

    Freshness used to be a file mtime, which an edit, a copy or a backup restore can all
    preserve. With ``content_sha256`` the question has an answer: which indexed documents
    no longer match their bytes on disk, which files are missing, and which exist on disk
    without an index entry.
    """
    if not INDEX_DB.exists():
        return {"status": "not-built", "checked": 0, "changed": [], "missing": []}

    conn = sqlite3.connect(str(INDEX_DB))
    conn.row_factory = sqlite3.Row
    _ensure_schema(conn)  # migrates an older index in place to gain content_sha256
    rows = conn.execute(
        "SELECT path, content_sha256, source FROM library_entries"
    ).fetchall()
    conn.close()

    changed: list[dict[str, str]] = []
    missing: list[str] = []
    checked = 0
    for row in rows:
        path = Path(row["path"])
        if not path.is_file():
            missing.append(row["path"])
            continue
        if not row["content_sha256"]:
            continue  # indexed before hashing existed; a rebuild will fill it
        checked += 1
        if _sha256_file(path) != row["content_sha256"]:
            changed.append({"path": row["path"], "source": row["source"]})

    return {
        "status": "ok",
        "entries": len(rows),
        "checked": checked,
        "changed": changed[:limit],
        "changed_total": len(changed),
        "missing": missing[:limit],
        "missing_total": len(missing),
        "in_sync": not changed and not missing,
    }


def get_stats() -> dict[str, Any]:
    """Return index statistics."""
    if not INDEX_DB.exists():
        return {
            "status": "not-built",
            "index_path": str(INDEX_DB),
            "total_entries": 0,
            "db_size_bytes": 0,
            "by_source": {},
            "last_build": None,
            "last_indexed": None,
        }

    conn = sqlite3.connect(str(INDEX_DB))
    conn.row_factory = sqlite3.Row

    total = conn.execute(
        "SELECT COUNT(*) FROM library_entries",
    ).fetchone()[0]

    by_source: dict[str, int] = {}
    for row in conn.execute(
        "SELECT source, COUNT(*) as cnt FROM library_entries "
        "GROUP BY source ORDER BY cnt DESC",
    ).fetchall():
        by_source[row["source"]] = row["cnt"]

    last_build = conn.execute(
        "SELECT value FROM index_meta WHERE key = 'last_build'",
    ).fetchone()

    conn.close()

    db_size = INDEX_DB.stat().st_size if INDEX_DB.exists() else 0
    last_val = last_build[0] if last_build else None

    return {
        "status": "ok",
        "index_path": str(INDEX_DB),
        "total_entries": total,
        "db_size_bytes": db_size,
        "by_source": by_source,
        "last_build": last_val,
        "last_indexed": last_val,
    }
