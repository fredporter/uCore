"""K3 migration-preview tests: the script must never write.

``scripts/preview_user_vault_migration.py`` is the read-only half of the
existing-vault migration. These tests pin its dispositions (move_candidate,
conflict, manual_review, sandbox_conversion_review), the casefold
collision lane, loose root documents, symlinked-directory exclusion, and
the guarantee that a tree's hashes are identical before and after
``preview()``.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO_ROOT / "scripts" / "preview_user_vault_migration.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("preview_user_vault_migration", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


preview_mod = _load_module()


def _tree_hashes(root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            hashes[rel] = "symlink:" + path.readlink().as_posix()
        elif path.is_file():
            hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


@pytest.fixture()
def vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "Vault"
    root.mkdir()
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    monkeypatch.setattr(preview_mod.settings, "vault_root", root)
    return root, tasks, tmp_path / "workflows.db"


def _legacy_binder(vault: Path, binder_id: str) -> Path:
    folder = vault / "binders" / binder_id
    folder.mkdir(parents=True)
    (folder / "binder.json").write_text(json.dumps({"id": binder_id}), encoding="utf-8")
    return folder



def test_preview_is_read_only_over_a_mixed_vault(vault):
    root, tasks, database = vault
    _legacy_binder(root, "fieldwork")
    (root / "fieldwork").mkdir()
    _legacy_binder(root, "archive")
    _legacy_binder(root, "Sandbox")
    (root / "binders" / "active").mkdir(parents=True)
    (root / "scratch.md").write_text("scratch\n", encoding="utf-8")
    (root / "report.md").write_text("loose report\n", encoding="utf-8")
    outside = root.parent / "outside"
    outside.mkdir()
    (outside / "private.md").write_text("outside\n", encoding="utf-8")
    (root / "linked").symlink_to(outside, target_is_directory=True)
    (root / "missions").mkdir()
    (root / "missions" / "m.md").write_text("mission\n", encoding="utf-8")
    (tasks / "board").mkdir()
    (tasks / "board" / "t1.md").write_text("---\nbinder: Sandbox\n---\n\nbody\n", encoding="utf-8")
    (root / "fieldwork" / "note.md").write_text(
        "See [x](binders/fieldwork/note.md) and [[Sandbox/Home]]\n", encoding="utf-8"
    )

    before = _tree_hashes(root)
    tasks_before = _tree_hashes(tasks)
    report = preview_mod.preview(root, tasks, database)
    assert _tree_hashes(root) == before
    assert _tree_hashes(tasks) == tasks_before

    rows = {Path(row["source"]).name: row for row in report["legacy_binders"]}
    assert rows["fieldwork"]["status"] == "conflict"
    assert rows["fieldwork"]["target"] == str(root / "fieldwork")
    assert rows["archive"]["status"] == "move_candidate"
    assert rows["Sandbox"]["status"] == "sandbox_conversion_review"
    assert rows["active"]["status"] == "manual_review"
    assert rows["active"]["entries"] == []

    loose = {Path(row["source"]).name: row for row in report["loose_root_documents"]}
    assert loose["scratch.md"]["status"] == "move_candidate"
    assert loose["scratch.md"]["target"] == str(root / "Sandbox" / "scratch.md")
    assert loose["report.md"]["status"] == "move_candidate"

    assert report["vault"] == str(root)
    assert report["sandbox_tasks"] == [str(tasks / "board" / "t1.md")]
    assert report["sandbox_missions"] == []
    assert report["legacy_link_candidates"] == [{"path": "fieldwork/note.md", "line": 1}]
    assert "private.md" not in json.dumps(report)



def test_preview_marks_casefold_destination_collision(vault):
    root, tasks, database = vault
    _legacy_binder(root, "Fieldwork")
    (root / "fieldwork").mkdir()

    report = preview_mod.preview(root, tasks, database)

    rows = {Path(row["source"]).name: row for row in report["legacy_binders"]}
    assert rows["Fieldwork"]["status"] == "conflict"


def test_preview_loose_doc_conflicts_with_existing_sandbox_entry(vault):
    root, tasks, database = vault
    (root / "Sandbox").mkdir()
    (root / "Sandbox" / "draft.md").write_text("sandbox copy\n", encoding="utf-8")
    (root / "draft.md").write_text("loose copy\n", encoding="utf-8")
    (root / "other.txt").write_text("other loose copy\n", encoding="utf-8")

    before = _tree_hashes(root)
    report = preview_mod.preview(root, tasks, database)
    assert _tree_hashes(root) == before

    loose = {Path(row["source"]).name: row for row in report["loose_root_documents"]}
    assert loose["draft.md"]["status"] == "conflict"
    assert loose["other.txt"]["status"] == "move_candidate"


def test_preview_never_claims_retained_without_byte_proof(vault):
    root, tasks, database = vault
    _legacy_binder(root, "archive")
    (root / "loose.txt").write_text("loose\n", encoding="utf-8")

    report = preview_mod.preview(root, tasks, database)

    statuses = {row["status"] for row in report["legacy_binders"]}
    statuses |= {row["status"] for row in report["loose_root_documents"]}
    statuses |= {row["status"] for row in report["memory_collections"]}
    assert "retained" not in statuses
    assert statuses <= {
        "move_candidate", "conflict", "manual_review",
        "sandbox_conversion_review", "owner_review",
    }


def test_preview_reads_sandbox_missions_from_database(vault):
    root, tasks, database = vault
    database.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as conn:
        conn.execute("CREATE TABLE missions (id TEXT, binder TEXT)")
        conn.execute("INSERT INTO missions VALUES ('m-1', 'Sandbox'), ('m-2', 'other')")
        conn.commit()

    report = preview_mod.preview(root, tasks, database)

    assert report["sandbox_missions"] == ["m-1"]


def test_preview_refuses_a_missing_vault(vault):
    root, tasks, database = vault

    with pytest.raises(ValueError, match=r"Vault is unavailable"):
        preview_mod.preview(root / "absent", tasks, database)
