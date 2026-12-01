"""Library index: content hashes, in-place migration, and drift that is provable."""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from app.services import library_index


@pytest.fixture()
def index_db(tmp_path, monkeypatch):
    db = tmp_path / "library.db"
    monkeypatch.setattr(library_index, "INDEX_DB", db)
    monkeypatch.setattr(library_index, "INDEX_DIR", tmp_path)
    return db


@pytest.fixture()
def vault(tmp_path):
    root = tmp_path / "vault"
    (root / "notes").mkdir(parents=True)
    (root / "notes" / "a.md").write_text("# A\n\nfirst\n", encoding="utf-8")
    (root / "notes" / "b.md").write_text("# B\n\nsecond\n", encoding="utf-8")
    return root


def build(vault: Path) -> dict:
    return library_index.build_index(sources=["user"], vault_paths={"user": vault})


def test_a_scanned_entry_carries_the_hash_of_its_bytes(vault):
    entries = library_index._scan_source("user", vault)

    for entry in entries:
        expected = hashlib.sha256(Path(entry["path"]).read_bytes()).hexdigest()
        assert entry["content_sha256"] == expected


def test_the_column_exists_after_a_schema_build(index_db):
    conn = sqlite3.connect(str(index_db))
    library_index._ensure_schema(conn)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(library_entries)")}
    conn.close()

    assert "content_sha256" in columns


def test_an_older_index_is_migrated_in_place(index_db):
    """An index built before hashing existed must gain the column, not be abandoned."""
    conn = sqlite3.connect(str(index_db))
    conn.execute(
        """
        CREATE TABLE library_entries (
            id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, filename TEXT NOT NULL,
            source TEXT NOT NULL, vault_layer TEXT NOT NULL, binder TEXT, mission TEXT,
            tags_json TEXT, type TEXT, extension TEXT, size INTEGER,
            modified_at TEXT, created_at TEXT, is_readonly INTEGER, is_shared INTEGER,
            is_published INTEGER, frontmatter_json TEXT, preview TEXT, indexed_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    library_index._ensure_schema(conn)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(library_entries)")}
    conn.close()

    assert "content_sha256" in columns


def test_a_fresh_index_reports_itself_in_sync(index_db, vault):
    build(vault)

    report = library_index.verify_content()

    assert report["in_sync"] is True
    assert report["checked"] == 2
    assert report["changed_total"] == 0


def test_an_edit_that_preserves_mtime_is_still_caught(index_db, vault):
    build(vault)
    target = vault / "notes" / "a.md"
    stat = target.stat()
    target.write_text("# A\n\nchanged\n", encoding="utf-8")
    # Restore the original timestamps: an mtime-only check would call this unchanged.
    import os

    os.utime(target, (stat.st_atime, stat.st_mtime))

    report = library_index.verify_content()

    assert report["in_sync"] is False
    assert report["changed_total"] == 1
    assert report["changed"][0]["path"].endswith("a.md")


def test_a_deleted_file_is_reported_missing(index_db, vault):
    build(vault)
    (vault / "notes" / "b.md").unlink()

    report = library_index.verify_content()

    assert report["missing_total"] == 1
    assert report["missing"][0].endswith("b.md")


def test_total_entries_counts_the_table_not_the_last_run(index_db, vault, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "c.md").write_text("# C\n", encoding="utf-8")

    library_index.build_index(sources=["user"], vault_paths={"user": vault})
    library_index.build_index(sources=["shared"], vault_paths={"shared": other})

    conn = sqlite3.connect(str(index_db))
    stored = dict(conn.execute("SELECT key, value FROM index_meta"))
    rows = conn.execute("SELECT COUNT(*) FROM library_entries").fetchone()[0]
    conn.close()

    assert rows == 3
    assert stored["total_entries"] == "3"


def test_a_workspace_nested_inside_another_is_not_indexed_twice(index_db, tmp_path, monkeypatch):
    """``~/Public`` and ``~/Public/global-knowledge`` were both registered: 248 docs twice."""
    outer = tmp_path / "Public"
    inner = outer / "global-knowledge"
    (inner / "water").mkdir(parents=True)
    (outer / "readme.md").write_text("# Outer\n", encoding="utf-8")
    (inner / "water" / "rain.md").write_text("# Rain\n", encoding="utf-8")
    (inner / "readme.md").write_text("# Canon\n", encoding="utf-8")

    monkeypatch.setattr(
        library_index,
        "list_workspaces",
        lambda: [
            {"workspace_id": "pub", "source": "public", "path": str(outer)},
            {"workspace_id": "gk", "source": "global-knowledge", "path": str(inner)},
        ],
    )
    monkeypatch.setattr(library_index, "VAULT_PATHS", {})

    result = library_index.build_index()

    assert result["skipped_nested"][0]["source"] == "global-knowledge"
    assert result["stored_rows"] == 3
    paths = [
        row[0]
        for row in sqlite3.connect(str(index_db)).execute("SELECT path FROM library_entries")
    ]
    assert len(paths) == len(set(paths))


def test_hidden_directories_are_not_indexed(index_db, tmp_path):
    """``~/Public/.local`` was in search results beside real canon."""
    root = tmp_path / "Public"
    (root / ".local" / "transport").mkdir(parents=True)
    (root / ".local" / "transport" / "README.md").write_text("# internal\n", encoding="utf-8")
    (root / "water").mkdir()
    (root / "water" / "rain.md").write_text("# Rain\n", encoding="utf-8")

    library_index.build_index(sources=["public"], vault_paths={"public": root})

    filenames = [
        row[0]
        for row in sqlite3.connect(str(index_db)).execute(
            "SELECT filename FROM library_entries"
        )
    ]
    assert filenames == ["rain.md"]


def test_a_retired_source_is_pruned_on_a_full_build(index_db, vault, tmp_path, monkeypatch):
    """7 732 rows for a source nobody scans any more made 65% of the index point nowhere."""
    retired = tmp_path / "retired"
    retired.mkdir()
    (retired / "old-a.md").write_text("# Old A\n", encoding="utf-8")
    (retired / "old-b.md").write_text("# Old B\n", encoding="utf-8")
    library_index.build_index(sources=["code"], vault_paths={"code": retired})
    conn = sqlite3.connect(str(index_db))
    assert conn.execute(
        "SELECT COUNT(*) FROM library_entries WHERE source = 'code'"
    ).fetchone()[0] == 2
    conn.close()

    # A full build consults the globals; pin both so the test never reads the real vaults.
    monkeypatch.setattr(library_index, "VAULT_PATHS", {"user": vault})
    monkeypatch.setattr(library_index, "list_workspaces", lambda: [])
    result = library_index.build_index()

    conn = sqlite3.connect(str(index_db))
    remaining = {
        row[0] for row in conn.execute("SELECT DISTINCT source FROM library_entries")
    }
    conn.close()
    assert "code" not in remaining
    assert result["pruned"] == 2
