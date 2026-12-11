"""K10 S5 stage skills: thin adapters pinned to pure-core stage output.

Roots are injected by patching the pipeline's default-roots seam to a
``tmp_path`` mini-vault; production skills resolve ``settings.vault_paths()``.
"""
from __future__ import annotations

import pytest

from app.services import curation_pipeline as cur

REFS = [{"root": "user", "path": "a.md"}, {"root": "user", "path": "b.md"}]
SKILL_IDS = {
    "inventory": "curate_inventory", "normalize": "curate_normalize",
    "classify": "curate_classify", "reconcile": "curate_reconcile",
    "validate": "curate_validate",
}


@pytest.fixture()
def vaults(tmp_path, monkeypatch):
    user = tmp_path / "vault"
    shared = tmp_path / "shared"
    user.mkdir()
    shared.mkdir()
    (user / "a.md").write_text("---\ntitle: A\nlicence: CC-BY-4.0\n---\n\n# A\n\nBody.\n", encoding="utf-8")
    (user / "b.md").write_text("# B\n\nBody.\n", encoding="utf-8")
    roots = {"user": user, "shared": shared}
    monkeypatch.setattr(cur, "_default_roots", lambda: roots)
    return roots


@pytest.mark.asyncio
async def test_skill_output_equals_pipeline_stage_output(vaults):
    from app.skills.registry import run_skill_by_id

    for stage, skill_id in SKILL_IDS.items():
        result = await run_skill_by_id(skill_id, refs=REFS)
        assert result["success"] is True, skill_id
        assert result["stage"] == stage and result["dry_run"] is True
        expected = cur._STAGE_FUNCS[stage](REFS)
        assert result["items"] == expected, skill_id


@pytest.mark.asyncio
async def test_skill_refuses_traversal_ref(vaults):
    from app.skills.registry import run_skill_by_id

    result = await run_skill_by_id("curate_inventory", refs=[{"root": "user", "path": "../x.md"}])
    assert result["success"] is False
    assert "traversal" in result["error"]


@pytest.mark.asyncio
async def test_disabled_skill_refused_before_run(vaults, monkeypatch):
    from app.skills import registry

    monkeypatch.setattr("app.skills.state.is_skill_enabled", lambda skill_id: False)
    result = await registry.run_skill_by_id("curate_inventory", refs=REFS)
    assert result["success"] is False
    assert "disabled" in result["error"]
    assert result["enabled"] is False


def test_curation_skills_listed_with_manifest_fields():
    from app.skills.registry import list_skills

    listed = {s["id"]: s for s in list_skills() if s["id"].startswith("curate_")}
    assert set(listed) == set(SKILL_IDS.values())
    for skill in listed.values():
        assert skill["version"] == "1.0.0"
        assert skill["provenance"] == "builtin"
        assert skill["enabled"] is True
        assert skill["owner"] == "uKnowledge"
        assert skill["lane"] == "knowledge"
