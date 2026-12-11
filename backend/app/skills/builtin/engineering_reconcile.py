"""Invoke uEngineering's guarded round reconciliation from daily maintenance."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys

from app.core.settings import settings
from app.skills.base import BaseSkill, SkillMeta

log = logging.getLogger("ucore.skills.engineering_reconcile")


class EngineeringReconcile(BaseSkill):
    meta = SkillMeta(
        id="engineering_reconcile",
        name="Engineering round recovery",
        description="Requeue verified abandoned managed Engineering rounds",
        category="maintenance",
        timeout=180,
        requires_confirmation=True,
    )

    async def run(self, **kwargs) -> dict:
        script = settings.udos_root / "uEngineering" / "engineering.py"
        if not script.is_file():
            # Hosts without uEngineering must not go red daily, but the report
            # keeps the validated shape consumers expect: never a bare string
            # where a list belongs, and the absence is explicit and countable.
            return {
                "success": True,
                "installed": False,
                "recovered": [],
                "skipped": [{"reason": "uEngineering is not installed", "script": str(script)}],
                "recovered_count": 0,
                "skipped_count": 1,
            }
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable, str(script), "reconcile",
                cwd=str(script.parent),
                env={**os.environ, "UDOS_HOME": str(settings.udos_home)},
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            return {"success": False, "error": f"Could not start Engineering recovery: {exc}"}
        try:
            stdout, stderr = await process.communicate()
        except asyncio.CancelledError:
            if process.returncode is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                await process.wait()
            raise
        if process.returncode:
            return {"success": False, "error": stderr.decode(errors="replace").strip()
                    or f"Engineering recovery exited {process.returncode}"}
        try:
            report = json.loads(stdout)
        except (UnicodeDecodeError, ValueError) as exc:
            return {"success": False, "error": f"Invalid Engineering recovery report: {exc}"}
        if not isinstance(report, dict) or not isinstance(report.get("recovered"), list) \
                or not isinstance(report.get("skipped"), list):
            return {"success": False, "error": "Invalid Engineering recovery report shape"}
        # uEngineering reports recovered/skipped items as objects ({board, card,
        # reason}); a bare scalar would break every downstream consumer, so it
        # is a shape failure, not content to be passed through.
        if not all(isinstance(item, dict) for item in report["recovered"]) \
                or not all(isinstance(item, dict) for item in report["skipped"]):
            return {"success": False, "error": "Invalid Engineering recovery report shape"}
        for item in report["skipped"]:
            log.warning("Engineering recovery skipped: %s", item)
        return {
            "success": True,
            **report,
            "installed": True,
            "recovered_count": len(report["recovered"]),
            "skipped_count": len(report["skipped"]),
        }
