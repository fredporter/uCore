"""Produce a reviewable summary of a supplied excerpt with local Ollama."""

from __future__ import annotations

import httpx

from app.core.execution_context import ExecutionContextError
from app.services import assistant_profile, local_assistant
from app.skills.base import BaseSkill, SkillMeta, SkillParam


class SummariseExcerpt(BaseSkill):
    uses_execution_context = True
    meta = SkillMeta(
        id="summarise_excerpt",
        name="Summarise Excerpt",
        description="Draft a local summary for review from explicitly supplied text",
        category="general",
        timeout=60,
        params=[SkillParam(name="excerpt", required=True)],
    )

    async def run(self, *, context=None, excerpt=None, **kwargs) -> dict:
        if not isinstance(excerpt, str) or not excerpt.strip() or len(excerpt) > 8000:
            return {"success": False, "error": "Supply an excerpt of 1 to 8,000 characters."}
        metadata = context.metadata if context else {}
        owner = metadata.get("profile")
        if not owner or metadata.get("role") not in assistant_profile.MODEL_ROLES:
            return {"success": False, "error": "Local model access requires an eligible profile."}
        try:
            context.validate_provider("ollama")
            context.validate_network(local_assistant.local_url())
            model = assistant_profile.preferences(owner)["model"]
            if not model:
                return {"success": False, "error": "Select an installed Ollama model in OK Assistant."}
            result = await local_assistant.summarise_excerpt(excerpt, model)
        except (ExecutionContextError, ValueError) as exc:
            return {"success": False, "error": str(exc)}
        except httpx.HTTPError:
            return {"success": False, "error": "The local Ollama model request failed."}
        return {"success": True, "status": "review_pending", "provider": "ollama", **result}
