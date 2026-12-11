"""ac963 S3: recipe compiler diagnostics."""
from __future__ import annotations

from app.services.recipe_compiler import STARTER_RECIPE, compile_recipe
from app.skills.registry import get_skill


def _lookup(skill_id):
    skill = get_skill(skill_id)
    return skill.meta if skill is not None else None


def test_starter_recipe_compiles():
    result = compile_recipe(STARTER_RECIPE, skill_lookup=_lookup)
    assert result["ok"] is True
    assert result["diagnostics"] == []
    assert result["inputs"] == {"FILE": "inbox.item"}
    assert result["outputs"] == {"PREVIEW": "inbox.preview"}
    assert result["steps"][0]["params"] == {"item": {"$ref": "FILE"}}
    assert result["steps"][1]["params"] == {"item": {"$ref": "VALIDATED"}}
    assert result["version_hash"]


def test_undeclared_variable_diagnostic():
    text = STARTER_RECIPE.replace("WITH item = $FILE", "WITH item = $NOPE")
    result = compile_recipe(text, skill_lookup=_lookup)
    assert result["ok"] is False
    assert any(d["code"] == "undeclared_variable" for d in result["diagnostics"])
    assert all("line" in d for d in result["diagnostics"])


def test_forward_reference_diagnostic():
    text = '''RECIPE "Fwd"\nVERSION 1\nINPUT $FILE AS inbox.item\nOUTPUT $PREVIEW AS inbox.preview\n\nSTEP "early"\n  USE inbox_preview\n  WITH item = $PREVIEW\n  INTO $VALIDATED\n'''
    result = compile_recipe(text, skill_lookup=_lookup)
    assert any(d["code"] == "forward_reference" for d in result["diagnostics"])


def test_unknown_skill_diagnostic():
    text = STARTER_RECIPE.replace("inbox_validate", "no_such_skill")
    result = compile_recipe(text, skill_lookup=_lookup)
    assert any(d["code"] == "unknown_skill" for d in result["diagnostics"])


def test_forbidden_server_param_diagnostic():
    text = 'RECIPE "X"\nVERSION 1\nINPUT $FILE AS inbox.item\nSTEP "s"\n  USE inbox_validate\n  WITH context = $FILE\n'
    result = compile_recipe(text, skill_lookup=_lookup)
    assert any(d["code"] == "forbidden_param" for d in result["diagnostics"])


def test_literal_type_mismatch_diagnostic():
    text = '''RECIPE "X"\nVERSION 2\nSTEP "s"\n  USE ollama_health\n  WITH deep = "not-a-bool"\n'''
    result = compile_recipe(text, skill_lookup=_lookup)
    assert any(d["code"] == "incompatible_type" for d in result["diagnostics"])


def test_interpolation_refused():
    text = 'RECIPE "X"\nVERSION 1\nINPUT $FILE AS inbox.item\nSTEP "s"\n  USE inbox_validate\n  WITH item = "prefix-$FILE"\n'
    result = compile_recipe(text, skill_lookup=_lookup)
    assert result["ok"] is False


def test_missing_headers_diagnostics():
    result = compile_recipe("STEP \"s\"\n  USE inbox_validate\n", skill_lookup=_lookup)
    codes = {d["code"] for d in result["diagnostics"]}
    assert "missing_recipe" in codes and "missing_version" in codes
