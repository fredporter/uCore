"""flow_dedupe — collapse duplicate uFlow tasks and Feed activities.

Runs the two governed prune services and reports what each did:

* ``flow_prune`` merges identical task records, archives the files it consumes
  under ``$UDOS_HOME/flow/archive/<run>/`` and writes ``ucore.flow.prune/1``.
* ``activity_prune`` collapses identical Feed activities inside a time window,
  repoints ``task_activity_links`` and writes ``ucore.activity.prune/1``.

Both are reversible from their archives. ``dry_run`` reports without writing.
"""
from __future__ import annotations

from app.skills.base import BaseSkill, SkillMeta, SkillParam


class FlowDedupe(BaseSkill):
    meta = SkillMeta(
        id="flow_dedupe",
        name="uFlow Dedupe",
        description="Spot and collapse duplicate uFlow tasks and Feed activities, with archived receipts",
        category="workflow",
        timeout=300,
        params=[
            SkillParam(name="tasks", type="boolean", required=False, default=True, description="Merge duplicate task records"),
            SkillParam(name="activities", type="boolean", required=False, default=True, description="Collapse duplicate Feed activities"),
            SkillParam(name="window_hours", type="integer", required=False, default=24, description="Activity dedupe window in hours"),
            SkillParam(name="all_time", type="boolean", required=False, default=False, description="Ignore the window and collapse across all history"),
            SkillParam(name="dry_run", type="boolean", required=False, default=False, description="Report duplicates without changing anything"),
        ],
    )

    async def run(self, **kwargs) -> dict:
        from app.services import activity_prune, flow_prune

        window_hours = int(kwargs.get("window_hours") or activity_prune.DEFAULT_WINDOW_HOURS)
        all_time = bool(kwargs.get("all_time", False))
        dry_run = bool(kwargs.get("dry_run", False))
        result: dict = {"success": True, "dry_run": dry_run}

        if bool(kwargs.get("tasks", True)):
            try:
                result["tasks"] = (
                    flow_prune.plan()
                    if dry_run
                    else flow_prune.apply(reason="scheduled flow dedupe")
                )
            except Exception as exc:  # one failing store must not stop the other
                result["tasks"] = {"error": str(exc)}

        if bool(kwargs.get("activities", True)):
            try:
                if dry_run:
                    result["activities"] = activity_prune.plan(
                        window_hours=window_hours, all_time=all_time
                    )
                else:
                    result["activities"] = activity_prune.apply(
                        window_hours=window_hours,
                        all_time=all_time,
                        reason="scheduled flow dedupe",
                    )
            except Exception as exc:
                result["activities"] = {"error": str(exc)}

        return result
