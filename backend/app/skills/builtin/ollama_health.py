"""ollama_health — report whether the local models are up and able to answer.

Local models go quiet rather than fail: the service answers, the weights are listed, and a
generation request comes back empty because the model was loading. This skill runs the same
probe the monitor uses and says what it found, including which models vanished since the
last check.

    params: deep (also prove a model generates), persist (update the state file)
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from app.skills.base import BaseSkill, SkillMeta, SkillParam

MONITOR = Path(__file__).resolve().parents[3] / "scripts" / "ollama_health.py"


def _monitor():
    spec = importlib.util.spec_from_file_location("ollama_health", MONITOR)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class OllamaHealth(BaseSkill):
    meta = SkillMeta(
        id="ollama_health",
        name="Ollama Health",
        description="Check the local models are present and can still generate",
        category="maintenance",
        timeout=240,
        params=[
            SkillParam(name="deep", type="boolean", required=False, default=True,
                       description="Also prove a model generates a canary summary"),
            SkillParam(name="persist", type="boolean", required=False, default=False,
                       description="Update the recorded health state"),
        ],
    )

    async def run(self, **kwargs) -> dict:
        module = _monitor()
        report = await module.probe(deep=bool(kwargs.get("deep", True)))
        if kwargs.get("persist"):
            module.STATE.parent.mkdir(parents=True, exist_ok=True)
            module.STATE.write_text(
                __import__("json").dumps(report, indent=2) + "\n", encoding="utf-8"
            )
        return {
            "success": report["ok"],
            "service_up": report["service"]["up"],
            "models_present": len(report["models"]["present"]),
            "models_missing": report["models"]["missing"],
            "canary": report["canary"],
            "problems": report["problems"],
        }
