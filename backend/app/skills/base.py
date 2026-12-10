from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SkillParam(BaseModel):
    name: str
    type: str = "string"
    description: str = ""
    required: bool = False
    default: Any = None


class SkillRequires(BaseModel):
    """Dependencies a skill declares, in the catalogue's own vocabulary (D6).

    ``extensions`` names extension ids, ``apps`` names reviewed app-catalogue
    entry ids, and ``capabilities`` names ``capability_requirements.json``
    keys. Host programs stay in the app catalogue's ``requirements.host_tools``.
    """

    extensions: list[str] = []
    apps: list[str] = []
    capabilities: list[str] = []


#: Shown verbatim wherever a manifest states what disabling does (D7).
DEFAULT_UNINSTALL_EFFECTS = (
    "Disabling hides this builtin skill from the run paths; its source stays in "
    "the checkout and stored preferences are retained. Packaged skills are not "
    "removed here: data-preserving uninstall is A03/C06."
)


class SkillMeta(BaseModel):
    id: str
    name: str
    description: str = ""
    category: str = "general"
    params: list[SkillParam] = []
    timeout: int = 60
    requires_confirmation: bool = False
    # Reviewed-manifest fields (A06). Safe defaults keep every existing builtin
    # valid; the skills catalogue (catalogue.json v2) carries the reviewed
    # roll-up and wins where it declares a value.
    version: str = "1.0.0"
    provenance_source: str = "builtin"
    requires: SkillRequires = Field(default_factory=SkillRequires)
    optional: bool = True
    uninstall_effects: str = DEFAULT_UNINSTALL_EFFECTS
    #: ``result`` for ordinary skills. ``draft`` is reserved for AI-produced
    #: uCode, which stays draft-only (``validation: not-run``) until validated
    #: and authorised in uCode (D8); no builtin skill claims it in this pass.
    output_kind: str = "result"


def _type_matches(expected: str, value: Any) -> bool:
    """Whether ``value`` satisfies one declared param type (D5).

    ``bool`` is never an ``int``/``number`` here, even though Python subclasses
    it. An unrecognised declared type is not refused: validation must not
    invent refusals the manifest never declared.
    """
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


class BaseSkill:
    meta: SkillMeta
    uses_execution_context = False

    async def run(self, **kwargs) -> dict:
        raise NotImplementedError

    def validate(self, **kwargs) -> list[str]:
        """Check declared params: presence, then type (D5).

        The ``Missing: <name>`` format is unchanged. A declared default
        satisfies a required param. ``None`` never type-checks (callers pass
        it for unset optionals); unknown params are not rejected in this pass.
        """
        errors: list[str] = []
        for param in self.meta.params:
            if param.name not in kwargs:
                if param.required and param.default is None:
                    errors.append(f"Missing: {param.name}")
                continue
            value = kwargs[param.name]
            if value is None:
                if param.required and param.default is None:
                    errors.append(f"Missing: {param.name}")
                continue
            if not _type_matches(param.type, value):
                errors.append(
                    f"Invalid type for '{param.name}': expected {param.type}, "
                    f"got {type(value).__name__}"
                )
        return errors
