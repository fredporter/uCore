
from app.skills.base import BaseSkill, SkillMeta, SkillParam, SkillRequires


def test_skillmeta_has_requires_confirmation_default_false():
    meta = SkillMeta(id="x", name="x")
    assert hasattr(meta, "requires_confirmation")
    assert meta.requires_confirmation is False


def test_skillmeta_manifest_defaults_are_safe():
    meta = SkillMeta(id="x", name="x")

    assert meta.version == "1.0.0"
    assert meta.provenance_source == "builtin"
    assert meta.requires == SkillRequires()
    assert meta.optional is True
    assert "A03/C06" in meta.uninstall_effects
    assert meta.output_kind == "result"


class _TypedSkill(BaseSkill):
    meta = SkillMeta(
        id="typed",
        name="Typed",
        params=[
            SkillParam(name="title", type="string", required=True),
            SkillParam(name="count", type="integer", default=1),
            SkillParam(name="ratio", type="number"),
            SkillParam(name="flag", type="boolean"),
            SkillParam(name="payload", type="object"),
            SkillParam(name="items", type="array"),
        ],
    )

    async def run(self, **kwargs) -> dict:
        return {"success": True, "kwargs": kwargs}


def test_validate_keeps_missing_format_and_allows_unknown_params():
    skill = _TypedSkill()

    assert skill.validate() == ["Missing: title"]
    assert skill.validate(title="t", unknown_extra=1) == []


def test_validate_type_checks_declared_params():
    skill = _TypedSkill()

    assert skill.validate(title=1) == [
        "Invalid type for 'title': expected string, got int"
    ]
    assert skill.validate(title="t", count=2.5) == [
        "Invalid type for 'count': expected integer, got float"
    ]
    assert skill.validate(title="t", payload=[]) == [
        "Invalid type for 'payload': expected object, got list"
    ]


def test_validate_bool_is_never_int_or_number():
    skill = _TypedSkill()

    assert skill.validate(title="t", count=True) == [
        "Invalid type for 'count': expected integer, got bool"
    ]
    assert skill.validate(title="t", ratio=True) == [
        "Invalid type for 'ratio': expected number, got bool"
    ]
    assert skill.validate(title="t", flag=1) == [
        "Invalid type for 'flag': expected boolean, got int"
    ]


def test_validate_accepts_number_and_integer_for_number_and_none_for_optional():
    skill = _TypedSkill()

    assert skill.validate(title="t", ratio=2) == []
    assert skill.validate(title="t", ratio=2.5, items=None) == []
    assert skill.validate(title=None) == ["Missing: title"]
