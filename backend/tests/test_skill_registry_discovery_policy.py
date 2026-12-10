from __future__ import annotations

import json

from app.skills import registry


def test_registry_does_not_scan_runtime_user_python(monkeypatch, tmp_path):
    marker = tmp_path / "executed"
    user_skills = tmp_path / "skills"
    user_skills.mkdir()
    (user_skills / "side_effect.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')\n",
        encoding="utf-8",
    )
    builtin = tmp_path / "builtin"
    builtin.mkdir()
    catalogue = tmp_path / "catalogue.json"
    catalogue.write_text(json.dumps({"version": 2, "modules": []}), encoding="utf-8")
    monkeypatch.setattr(registry, "BUILTIN_SKILL_PATH", builtin)
    monkeypatch.setattr(registry, "CATALOGUE_PATH", catalogue)

    assert registry._discover() == {}
    assert not marker.exists()


def test_catalogue_covers_every_builtin_module():
    entries = registry._catalogue_modules()

    assert entries
    assert all(entry["owner"] for entry in entries)
    assert all(entry["risk"] for entry in entries)
    assert all(isinstance(entry["allowed_roots"], list) for entry in entries)


def test_catalogue_v2_carries_the_reviewed_roll_up():
    """A06 D2/D4/D6: version, licence, review, optional and requires per module."""
    entries = registry._catalogue_modules()
    scheduler_bound = {
        "backup.py", "vault_sync.py", "tasker_sync.py", "docs_mirror_sync.py",
        "brain_sync.py", "clipboard_maintenance.py", "skill_nuggets_and_spool.py",
        "flow_dedupe.py", "spool_compact.py", "engineering_reconcile.py",
    }

    for entry in entries:
        assert entry["version"] == "1.0.0"
        assert entry["provenance"] == "builtin"
        assert entry["licence"] == "Apache-2.0"
        assert entry["review_status"] == "reviewed"
        assert entry["reviewed_at"] == "2026-12-10"
        assert isinstance(entry["optional"], bool)
        assert set(entry["requires"]) >= {
            "extensions", "apps", "capabilities", "host_tools"
        }
    # `spool_prune` shares the nuggets/spool module with optional siblings, so
    # the module roll-up marks that file optional; per-skill projection below
    # is what operators toggle.
    assert {e["module"] for e in entries if not e["optional"]} == (
        scheduler_bound - {"skill_nuggets_and_spool.py"}
    )

    listed = {skill["id"]: skill for skill in registry.list_skills()}
    assert listed["backup"]["optional"] is False
    assert listed["spool_prune"]["optional"] is True
    # Host-tool dependencies travel with the manifest (D6), not in requires.
    assert listed["ollama_health"]["requires"]["host_tools"] == ["ollama"]
    assert listed["ask_vault"]["requires"]["capabilities"] == ["knowledge.search"]
