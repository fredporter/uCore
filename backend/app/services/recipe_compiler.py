"""Recipe compiler (ac963 S3) - plain-text recipes to workflow steps.

Grammar (sprint S3 only; no branching, no arbitrary code):

    RECIPE "Preview incoming document"
    VERSION 1
    INPUT $FILE AS inbox.item
    OUTPUT $PREVIEW AS inbox.preview

    STEP "Validate the original"
      USE inbox_validate
      WITH item = $FILE
      INTO $VALIDATED

``$VAR`` is allowed only as a whole parameter value (no string
interpolation). Compiled steps encode a variable reference as
``{"$ref": "FILE"}``; the workflow executor resolves it against the run
environment (run input + earlier ``INTO`` outputs) under the admitted
owner. Diagnostics carry line numbers for every refusal class.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

VAR_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
VAR_REF = re.compile(r"^\$([A-Z][A-Z0-9_]*)$")
PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
TYPE_NAME = re.compile(r"^[a-z][a-z0-9_.]*$")
SKILL_REF = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")

#: Binder between a declared recipe type and the skill param that carries it.
#: ``inbox.item`` values are item ids at run input and validated refs after
#: ``inbox_validate``; both are strings to the registry's typed params.
TYPE_TO_PARAM_TYPE = {"inbox.item": "string", "inbox.preview": "string", "string": "string"}


def recipe_version_hash(recipe_text: str) -> str:
    return hashlib.sha256(recipe_text.encode("utf-8")).hexdigest()


def _type_matches(expected: str, value: Any) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected in ("boolean", "bool"):
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    return True


def _literal(token: str, line: int, diagnostics: list[dict[str, Any]]) -> Any:
    token = token.strip()
    if token.startswith("$"):
        match = VAR_REF.match(token)
        if not match:
            diagnostics.append({"line": line, "code": "invalid_variable", "message": f"Variable references must be whole values like $FILE (got '{token}')"})
            return None
        return {"$ref": match.group(1)}
    if "$" in token:
        diagnostics.append({"line": line, "code": "invalid_variable", "message": "'$' variables may only appear as a whole parameter value (no interpolation)"})
        return None
    if len(token) >= 2 and token[0] == '"' and token[-1] == '"':
        return token[1:-1]
    if token in ("true", "false"):
        return token == "true"
    if re.fullmatch(r"-?\d+", token):
        return int(token)
    if re.fullmatch(r"-?\d+\.\d+", token):
        return float(token)
    if token:
        return token  # bare word literal
    diagnostics.append({"line": line, "code": "missing_value", "message": "Missing parameter value"})
    return None


def compile_recipe(recipe_text: str, *, skill_lookup) -> dict[str, Any]:
    """Compile recipe text. ``skill_lookup(skill_id) -> meta|None``.

    Returns ``{ok, name, version, version_hash, inputs, outputs, steps,
    diagnostics}``. ``ok`` is False when any diagnostic was raised; steps
    are still returned for review display.
    """
    from app.skills.registry import SERVER_RUN_FIELDS

    diagnostics: list[dict[str, Any]] = []
    lines = recipe_text.splitlines()
    name: str | None = None
    version: str | None = None
    inputs: dict[str, str] = {}
    outputs: dict[str, str] = {}
    steps: list[dict[str, Any]] = []
    declared: dict[str, str] = {}  # var -> type (inputs + outputs)
    produced: dict[str, str] = {}  # var -> skill id that produced it
    current: dict[str, Any] | None = None

    def _diag(line: int, code: str, message: str) -> None:
        diagnostics.append({"line": line, "code": code, "message": message})

    def _finish_step() -> None:
        nonlocal current
        if current is None:
            return
        if not current.get("skill_id"):
            _diag(current["line"], "missing_use", f"STEP '{current.get('title')}' has no USE skill")
        steps.append({"type": "skill", "skill_id": current.get("skill_id") or "", "params": current.get("params") or {}, "_into": current.get("into")})
        current = None

    for lineno, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        upper = line.upper()
        if upper.startswith("RECIPE"):
            _finish_step()
            match = re.fullmatch(r'RECIPE\s+"([^"]+)"\s*', line, re.IGNORECASE)
            if not match:
                _diag(lineno, "invalid_recipe_header", 'RECIPE must be followed by a quoted title: RECIPE "..."')
            else:
                name = match.group(1)
            continue
        if upper.startswith("VERSION"):
            match = re.fullmatch(r"VERSION\s+(\S+)\s*", line, re.IGNORECASE)
            if not match:
                _diag(lineno, "invalid_version", "VERSION must name a version token")
            else:
                version = match.group(1)
            continue
        if upper.startswith("INPUT") or upper.startswith("OUTPUT"):
            _finish_step()
            kind = "input" if upper.startswith("INPUT") else "output"
            match = re.fullmatch(r"(INPUT|OUTPUT)\s+\$(\w+)\s+AS\s+(\S+)\s*", line, re.IGNORECASE)
            if not match:
                _diag(lineno, f"invalid_{kind}", f"{kind.upper()} must be: {kind.upper()} $NAME AS type")
                continue
            var, rtype = match.group(2).upper(), match.group(3)
            if not VAR_NAME.match(var):
                _diag(lineno, "invalid_variable", f"Variable name '{var}' must be UPPER_SNAKE")
                continue
            if not TYPE_NAME.match(rtype):
                _diag(lineno, "invalid_type", f"Type '{rtype}' is not a valid type name")
                continue
            if var in declared:
                _diag(lineno, "duplicate_variable", f"Variable ${var} is already declared")
                continue
            declared[var] = rtype
            (inputs if kind == "input" else outputs)[var] = rtype
            continue
        if upper.startswith("STEP"):
            _finish_step()
            match = re.fullmatch(r'STEP\s+"([^"]*)"\s*', line, re.IGNORECASE)
            if not match:
                _diag(lineno, "invalid_step", 'STEP must be followed by a quoted title: STEP "..."')
                continue
            current = {"title": match.group(1), "line": lineno, "params": {}, "into": None, "skill_id": None}
            continue
        if current is None:
            _diag(lineno, "unexpected_line", f"Unexpected line outside a STEP: '{line}'")
            continue
        if upper.startswith("USE"):
            match = re.fullmatch(r"USE\s+(\S+)\s*", line, re.IGNORECASE)
            if not match or not SKILL_REF.match(match.group(1)):
                _diag(lineno, "invalid_use", "USE must name one skill id")
                continue
            skill_id = match.group(1)
            current["skill_id"] = skill_id
            meta = skill_lookup(skill_id)
            if meta is None:
                _diag(lineno, "unknown_skill", f"Unknown skill '{skill_id}'")
            current["_meta"] = meta
            continue
        if upper.startswith("WITH"):
            match = re.fullmatch(r"WITH\s+(\S+)\s*=\s*(.+)", line, re.IGNORECASE)
            if not match:
                _diag(lineno, "invalid_with", "WITH must be: WITH param = value")
                continue
            param, token = match.group(1), match.group(2).strip()
            if not PARAM_NAME.match(param):
                _diag(lineno, "invalid_param", f"Parameter name '{param}' is invalid")
                continue
            if param in SERVER_RUN_FIELDS:
                _diag(lineno, "forbidden_param", f"Parameter '{param}' is server-owned and cannot be set by a recipe")
                continue
            meta = current.get("_meta")
            declared_params = {p.name: p for p in getattr(meta, "params", []) or []} if meta is not None else {}
            value = _literal(token, lineno, diagnostics)
            if isinstance(value, dict) and "$ref" in value:
                var = value["$ref"]
                if var not in declared and var not in produced:
                    _diag(lineno, "undeclared_variable", f"Variable ${var} is not declared (INPUT/OUTPUT) or produced by an earlier step")
                elif var in declared and var not in produced and var not in inputs:
                    _diag(lineno, "forward_reference", f"Variable ${var} is an output that no earlier step has produced yet")
                elif meta is not None and param in declared_params:
                    expected = declared_params[param].type
                    source_type = declared.get(var) or produced.get(var) or ""
                    if source_type and TYPE_TO_PARAM_TYPE.get(str(source_type), str(source_type)) != expected and expected != "string":
                        _diag(lineno, "incompatible_type", f"Parameter '{param}' expects {expected} but ${var} provides {source_type}")
            elif meta is not None and param in declared_params and value is not None:
                expected = declared_params[param].type
                if not _type_matches(expected, value):
                    _diag(lineno, "incompatible_type", f"Parameter '{param}' expects {expected}, got {type(value).__name__}")
            current["params"][param] = value
            continue
        if upper.startswith("INTO"):
            match = re.fullmatch(r"INTO\s+\$(\w+)\s*", line, re.IGNORECASE)
            if not match:
                _diag(lineno, "invalid_into", "INTO must be: INTO $NAME")
                continue
            var = match.group(1).upper()
            if not VAR_NAME.match(var):
                _diag(lineno, "invalid_variable", f"Variable name '{var}' must be UPPER_SNAKE")
                continue
            if var in produced:
                _diag(lineno, "duplicate_variable", f"Variable ${var} is already produced by an earlier step")
                continue
            current["into"] = var
            produced[var] = current.get("skill_id") or ""
            continue
        _diag(lineno, "unexpected_line", f"Unexpected line in STEP: '{line}'")
    _finish_step()

    if name is None:
        diagnostics.append({"line": 1, "code": "missing_recipe", "message": "Recipe must start with RECIPE \"title\""})
    if version is None:
        diagnostics.append({"line": 1, "code": "missing_version", "message": "Recipe must declare VERSION"})
    if not steps:
        diagnostics.append({"line": len(lines) or 1, "code": "no_steps", "message": "Recipe declares no STEP blocks"})
    for var in outputs:
        if var not in produced:
            diagnostics.append({"line": len(lines) or 1, "code": "unproduced_output", "message": f"OUTPUT ${var} is never produced by any step"})

    ok = not diagnostics
    compiled_steps = [{"type": s["type"], "skill_id": s["skill_id"], "params": s["params"], "into": s.get("_into")} for s in steps]
    return {
        "ok": ok,
        "name": name or "",
        "version": version or "",
        "version_hash": recipe_version_hash(recipe_text),
        "inputs": inputs,
        "outputs": outputs,
        "steps": compiled_steps,
        "diagnostics": diagnostics,
    }


STARTER_RECIPE = '''RECIPE "Preview incoming document"
VERSION 1
INPUT $FILE AS inbox.item
OUTPUT $PREVIEW AS inbox.preview

STEP "Validate the original"
  USE inbox_validate
  WITH item = $FILE
  INTO $VALIDATED

STEP "Generate a local preview"
  USE inbox_preview
  WITH item = $VALIDATED
  INTO $PREVIEW
'''
