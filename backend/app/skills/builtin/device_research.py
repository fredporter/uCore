"""device_research — see where device knowledge is thin and what to research next.

Read-only. Reports the corpus (rungs, coverage, gap counts) or one record's checklist,
plus bindings that no longer resolve to a catalogue artifact. Nothing is written: the
skill names the next action and leaves the judgement to the Wizard.

    params: record (focus one id), limit (how many next actions), registry (path).
"""
from __future__ import annotations

from app.skills.base import BaseSkill, SkillMeta, SkillParam


class DeviceResearch(BaseSkill):
    meta = SkillMeta(
        id="device_research",
        name="Device Research",
        description="Report device capability coverage, per-record research gaps and dangling bindings",
        category="knowledge",
        timeout=60,
        params=[
            SkillParam(
                name="record",
                type="string",
                required=False,
                description="Focus one record id instead of the whole corpus",
            ),
            SkillParam(
                name="limit",
                type="integer",
                required=False,
                default=10,
                description="How many next actions to rank",
            ),
        ],
    )

    async def run(self, **kwargs) -> dict:
        from app.services import device_research

        return device_research.report(
            record=kwargs.get("record") or None,
            limit=int(kwargs.get("limit") or 10),
        )
