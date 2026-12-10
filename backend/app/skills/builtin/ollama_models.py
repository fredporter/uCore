"""ollama_models — curate the local model library: keep, expire, download, rank.

A local model library is a cache with taste. Left alone it fills the disk with models
nobody has run since they were pulled; curated by hand it never holds the model a job
needs. This wraps ``scripts/ollama_models.py``, which plans from policy and from our own
usage evidence, ranks models by running the same task through each, and deletes with a
receipt.

Destructive actions need ``apply``: the default is a dry run, because a pruned model costs
a download to get back and an unpruned one costs nothing but disk.

    params: action (inventory|plan|roundtable|pick|prune|pull), models, task, model, apply
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from app.skills.base import BaseSkill, SkillMeta, SkillParam

MANAGER = Path(__file__).resolve().parents[3] / "scripts" / "ollama_models.py"


def _manager():
    spec = importlib.util.spec_from_file_location("ollama_models", MANAGER)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class OllamaModels(BaseSkill):
    meta = SkillMeta(
        id="ollama_models",
        name="Ollama Model Library",
        description="Inventory, rank, prune and pull local models within a disk budget",
        category="maintenance",
        timeout=600,
        params=[
            SkillParam(name="action", type="string", required=False, default="plan",
                       description="inventory, plan, roundtable, pick, prune, pull or remove"),
            SkillParam(name="models", type="string", required=False, default="",
                       description="Comma-separated models for a roundtable"),
            SkillParam(name="task", type="string", required=False, default="writing",
                       description="Task to rank models for (writing, summarise, code)"),
            SkillParam(name="model", type="string", required=False, default="",
                       description="Model to pull"),
            SkillParam(name="apply", type="boolean", required=False, default=False,
                       description="Perform prune/pull for real; default is a dry run"),
            SkillParam(name="confirm", type="string", required=False, default="",
                       description="Model name confirming an unevaluated prune expiry"),
        ],
    )

    async def run(self, **kwargs) -> dict:
        module = _manager()
        action = str(kwargs.get("action") or "plan").strip().lower()
        apply = bool(kwargs.get("apply", False))

        if action == "inventory":
            return {"action": action, **module.inventory()}
        if action == "plan":
            return {"action": action, **module.plan()}
        if action == "roundtable":
            names = [n.strip() for n in str(kwargs.get("models") or "").split(",") if n.strip()]
            if not names:
                names = [str(n) for n in (module.ollama_policy().get("keep") or [])]
            if not names:
                raise ValueError("a roundtable needs at least one model")
            return {"action": action, **await module.roundtable(names,
                                                                str(kwargs.get("task") or "writing"))}
        if action == "pick":
            return {"action": action, **module.pick(str(kwargs.get("task") or "writing"))}
        if action == "prune":
            confirm = str(kwargs.get("confirm") or "").strip() or None
            return {"action": action, **module.prune(apply=apply, confirm=confirm)}
        if action == "pull":
            target = str(kwargs.get("model") or "").strip()
            if not target:
                raise ValueError("pull needs a model")
            return {"action": action, **module.pull(target, apply=apply)}
        if action == "remove":
            target = str(kwargs.get("model") or "").strip()
            if not target:
                raise ValueError("remove needs a model")
            return {"action": action, **module.remove(target, apply=apply)}
        raise ValueError(
            f"unknown action {action!r}; expected inventory, plan, roundtable, pick, prune, "
            "pull or remove"
        )
