from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import logging
import sys
from pathlib import Path
from time import monotonic
from typing import Any

from app.core.settings import settings
from app.skills.base import DEFAULT_UNINSTALL_EFFECTS, BaseSkill

log = logging.getLogger("ucore.skills.registry")
_registry: dict[str, BaseSkill] = {}
_loaded = False
BUILTIN_SKILL_PATH = Path(__file__).parent / "builtin"
CATALOGUE_PATH = Path(__file__).parent / "catalogue.json"
SERVER_RUN_FIELDS = frozenset({"execution_authorized", "context"})


def _catalogue_modules() -> list[dict]:
    data = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))
    modules = data.get("modules")
    if data.get("version") != 2 or not isinstance(modules, list):
        raise RuntimeError("Invalid internal capability catalogue")
    # v2 (A06): every module carries the reviewed-manifest roll-up.
    required = {
        "module", "owner", "lifecycle", "risk", "lane", "allowed_roots",
        "version", "provenance", "licence", "review_status", "reviewed_at",
        "optional", "requires",
    }
    for item in modules:
        if not isinstance(item, dict) or required - set(item):
            raise RuntimeError("Incomplete internal capability catalogue entry")
        if item.get("review_status") != "reviewed" or not item.get("reviewed_at"):
            raise RuntimeError("Internal capability catalogue entry is not reviewed")
        if not isinstance(item.get("optional"), bool):
            raise RuntimeError("Internal capability catalogue entry must declare optional")
        requires = item.get("requires")
        if not isinstance(requires, dict) or not {
            "extensions", "apps", "capabilities", "host_tools"
        } <= set(requires):
            raise RuntimeError("Internal capability catalogue entry has incomplete requires")
    names = [item["module"] for item in modules]
    if len(names) != len(set(names)):
        raise RuntimeError("Duplicate internal capability catalogue module")
    discovered = sorted(
        path.name
        for path in BUILTIN_SKILL_PATH.glob("*.py")
        if not path.name.startswith("_")
    )
    if sorted(names) != discovered:
        raise RuntimeError("Internal capability catalogue does not match builtin modules")
    return modules


def _discover():
    skills = {}
    sd = BUILTIN_SKILL_PATH
    if not sd.exists():
        return skills
    sys.path.insert(0, str(sd.parent))
    for entry in _catalogue_modules():
        f = sd / entry["module"]
        try:
            spec = importlib.util.spec_from_file_location(f"skills_{f.stem}", f)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = mod
                spec.loader.exec_module(mod)
                for _, obj in inspect.getmembers(mod):
                    if (
                        inspect.isclass(obj)
                        and issubclass(obj, BaseSkill)
                        and obj is not BaseSkill
                    ):
                        inst = obj()
                        inst._catalogue_entry = entry
                        skills[inst.meta.id] = inst
        except Exception as e:
            log.warning("Skill load fail %s: %s", f.name, e)
    sys.path.pop(0)
    return skills


def _ensure():
    global _registry, _loaded
    if not _loaded:
        _registry = _discover()
        _loaded = True


def _manifest_fields(skill: BaseSkill, catalogue: dict) -> dict:
    """Reviewed-manifest projection for one skill (A06 subtask 1).

    Catalogue values win where declared; meta values are the fallback so a
    test-only skill without a catalogue entry still projects. ``enabled`` is
    read lazily so test doubles and fresh state reads never go stale.
    """
    meta = skill.meta
    requires = catalogue.get("requires")
    if not isinstance(requires, dict):
        meta_requires = getattr(meta, "requires", None)
        requires = (
            meta_requires.model_dump()
            if hasattr(meta_requires, "model_dump")
            else {"extensions": [], "apps": [], "capabilities": []}
        )
    from app.skills.state import skill_enabled_map

    return {
        "version": catalogue.get("version") or getattr(meta, "version", "1.0.0"),
        "provenance": catalogue.get("provenance")
        or getattr(meta, "provenance_source", "builtin"),
        "licence": catalogue.get("licence") or "Apache-2.0",
        "review_status": catalogue.get("review_status") or "reviewed",
        "reviewed_at": catalogue.get("reviewed_at"),
        "requires": {
            "extensions": list(requires.get("extensions") or []),
            "apps": list(requires.get("apps") or []),
            "capabilities": list(requires.get("capabilities") or []),
            # Catalogue-only key: host programs (D6). Meta has no such field.
            "host_tools": list(requires.get("host_tools") or []),
        },
        "optional": bool(catalogue.get("optional", getattr(meta, "optional", True))),
        "enabled": skill_enabled_map().get(meta.id, True),
        "uninstall_effects": catalogue.get("uninstall_effects")
        or getattr(meta, "uninstall_effects", DEFAULT_UNINSTALL_EFFECTS),
        "output_kind": catalogue.get("output_kind")
        or getattr(meta, "output_kind", "result"),
        "params": [
            {
                "name": param.name,
                "type": param.type,
                "description": param.description,
                "required": param.required,
                "default": param.default,
            }
            for param in getattr(meta, "params", []) or []
        ],
    }


def list_skills() -> list[dict]:
    _ensure()
    skill_list: list[dict] = []
    runtime = settings.runtime_context()
    for s in _registry.values():
        # Some test‑only skills may not have a catalogue entry; fall back to defaults.
        catalogue = getattr(s, "_catalogue_entry", {}) or {}
        skill_info = {
            "id": s.meta.id,
            "name": s.meta.name,
            "description": s.meta.description,
            "category": s.meta.category,
            "timeout": s.meta.timeout,
            "requires_confirmation": getattr(s.meta, "requires_confirmation", False),
            "category_priority": _get_category_priority(s.meta.category),
            "owner": catalogue.get("owner", "unknown"),
            "lane": catalogue.get("lane", "unknown"),
            "risk": catalogue.get("risk", "unknown"),
            "lifecycle": catalogue.get("lifecycle", "unknown"),
            "runtime": runtime,
            **_manifest_fields(s, catalogue),
        }
        skill_list.append(skill_info)
    return skill_list


def _get_category_priority(category: str) -> int:
    """Return priority for sorting categories in UI."""
    priorities = {
        "system": 1,
        "mutating": 2,
        "destructive": 3,
        "maintenance": 4,
        "surfaces": 5,
        "containers": 6,
        "general": 7,
    }
    return priorities.get(category, 7)


def get_skill(skill_id: str) -> BaseSkill | None:
    _ensure()
    return _registry.get(skill_id)


async def run_skill_by_id(
    skill_id: str,
    *,
    execution_authorized: bool = False,
    context: Any | None = None,
    **kwargs,
) -> dict:
    skill = get_skill(skill_id)
    if not skill:
        return {"success": False, "error": f"Skill '{skill_id}' not found"}

    catalogue_entry = getattr(skill, "_catalogue_entry", {}) or {}
    lane = catalogue_entry.get("lane")

    # A disabled optional skill is refused before confirmation (A06 D3/D7):
    # listing still shows it with ``enabled: false``, but no run path runs it.
    from app.skills.state import is_skill_enabled

    if not is_skill_enabled(skill_id):
        return {
            "success": False,
            "error": f"Skill '{skill_id}' is disabled",
            "skill_id": skill_id,
            "enabled": False,
        }

    if context is not None:
        if getattr(context, "scope", "") == "user" and lane == "developer":
            return {
                "success": False,
                "error": f"Skill '{skill_id}' belongs to developer lane and is denied in user scope",
            }

    requires_confirmation = getattr(
        skill.meta, "requires_confirmation", False
    ) or skill.meta.category in ("mutating", "destructive", "write")
    if requires_confirmation and not execution_authorized:
        return {
            "success": False,
            "error": "Skill requires explicit execution authorization",
            "skill_id": skill_id,
            "requires_confirmation": True,
        }

    for key in ("path", "target", "target_dir", "root_dir"):
        val = kwargs.get(key)
        if val and isinstance(val, (str, Path)):
            p = str(val)
            if ".." in p:
                return {
                    "success": False,
                    "error": f"Path traversal in '{p}' is denied",
                }

    # Declared defaults are applied here, the one run path: ``validate()`` is
    # side-effect free, and callers that pass ``None`` for an unset optional
    # keep their explicit value rather than silently gaining the default (D5).
    for param in getattr(skill.meta, "params", []) or []:
        if param.name not in kwargs and param.default is not None:
            kwargs[param.name] = param.default

    errors = skill.validate(**kwargs)
    if errors:
        return {"success": False, "errors": errors}

    timeout = getattr(skill.meta, "timeout", 60) or 60
    if skill.uses_execution_context:
        kwargs["context"] = context
    from app.skills import usage

    started = monotonic()
    failed = True
    try:
        result = await asyncio.wait_for(skill.run(**kwargs), timeout=timeout)
        failed = isinstance(result, dict) and (result.get("success") is False or result.get("ok") is False)
        return result
    except asyncio.TimeoutError:
        return {
            "success": False,
            "error": f"Skill '{skill_id}' execution timed out after {timeout}s",
            "timeout": timeout,
        }
    finally:
        try:
            usage.record(skill_id, str(lane or "general"), failed=failed,
                         duration_ms=round((monotonic() - started) * 1000))
        except Exception:
            logging.getLogger(__name__).debug("Skill usage could not be recorded", exc_info=True)
