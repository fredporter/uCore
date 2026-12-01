"""spool_compact — merge duplicate Spool archives and report tangled references.

Groups archives by component identity and payload essence, moves duplicates into a
receipted archive, keeps ``$UDOS_HOME/spool/index.json`` so a superseded archive name
resolves to its canonical one, and reports archives whose recorded backup path no
longer exists. ``apply: false`` reports only.
"""
from __future__ import annotations

from app.skills.base import BaseSkill, SkillMeta, SkillParam


class SpoolCompact(BaseSkill):
    meta = SkillMeta(
        id="spool_compact",
        name="Spool Compact",
        description="Merge duplicate Spool archives, index them and report dangling references",
        category="recovery",
        timeout=300,
        params=[
            SkillParam(name="apply", type="boolean", required=False, default=True, description="Move duplicates aside with a receipt"),
            SkillParam(name="detangle", type="boolean", required=False, default=True, description="Report unresolved references"),
        ],
    )

    async def run(self, **kwargs) -> dict:
        from app.services import spool_compact

        apply = bool(kwargs.get("apply", True))
        result: dict = {"success": True, "apply": apply}
        try:
            result["compact"] = (
                spool_compact.apply(reason="scheduled spool compact")
                if apply
                else spool_compact.plan()
            )
        except Exception as exc:  # one failing step must not hide the other
            result["compact"] = {"error": str(exc)}
        if bool(kwargs.get("detangle", True)):
            try:
                result["detangle"] = spool_compact.detangle()
            except Exception as exc:
                result["detangle"] = {"error": str(exc)}
        return result
