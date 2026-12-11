"""Produce a reviewable excerpt summary with a selected local provider."""

from __future__ import annotations

import asyncio

import httpx

from app.core.execution_context import ExecutionContextError
from app.services import (
    apple_summary,
    assistant_profile,
    identity,
    local_assistant,
    reference_catalogue,
)
from app.services.human_roles import canonical_role, has_capability, normalize_raw_role
from app.services.vault_history import VaultHistoryError
from app.services.workflow_manager import WorkflowManager
from app.skills.base import BaseSkill, SkillMeta, SkillParam


class SummariseExcerpt(BaseSkill):
    uses_execution_context = True
    meta = SkillMeta(
        id="summarise_excerpt",
        name="Summarise Excerpt",
        description="Draft a local summary for review from text or a Binder source",
        category="general",
        timeout=60,
        params=[
            SkillParam(name="excerpt", description="Text for the manual capture pilot"),
            SkillParam(name="binder_id", description="Personal Binder containing the pinned source"),
            SkillParam(name="reference_id", description="Edition-specific Markdown source ID"),
            SkillParam(name="source_id", description="Stable source ID to find in the latest edition"),
            SkillParam(name="provider", description="ollama or apple_on_device", default="ollama"),
        ],
    )

    async def run(
        self, *, context=None, excerpt=None, binder_id=None, reference_id=None,
        source_id=None, provider="ollama", **kwargs
    ) -> dict:
        pinned = any(value is not None for value in (binder_id, reference_id, source_id))
        discovering = pinned and reference_id is None
        if pinned:
            identifiers = [binder_id]
            identifiers.extend(value for value in (reference_id, source_id) if value is not None)
            if excerpt is not None or len(identifiers) > 2 or not all(
                isinstance(value, str) and value.strip() and len(value) <= 512 for value in identifiers
            ):
                return {
                    "success": False,
                    "error": "Supply a Binder ID with at most one reference ID or stable source ID.",
                }
        elif not isinstance(excerpt, str) or not excerpt.strip() or len(excerpt) > 8000:
            return {"success": False, "error": "Supply an excerpt of 1 to 8,000 characters."}
        metadata = context.metadata if context else {}
        owner = metadata.get("profile")
        raw_role = metadata.get("role")
        # K09: eligibility goes through the matrix, so legacy strings
        # canonicalise identically everywhere (user→knight, owner→wizard).
        # ``guest``/unknown keep their raw needs-attention residue and stay
        # ineligible — a canonical-knight fallback alone would grant them.
        authenticated = metadata.get("authenticated", True)
        if (
            not owner
            or not has_capability(raw_role, "local_ollama", authenticated=authenticated)
            or (
                normalize_raw_role(raw_role) == "guest"
                or canonical_role(raw_role)[1]
            )
        ):
            return {"success": False, "error": "Local model access requires an eligible profile."}
        if provider not in ("ollama", "apple_on_device"):
            return {"success": False, "error": "Select a supported local summary provider."}
        # The personal Vault catalogue is currently host-scoped, not profile-scoped.
        # K09: "active host owner" is the canonical Wizard (owner is its
        # bootstrap alias) — raw strings are never compared directly.
        if pinned or provider == "apple_on_device":
            active = identity.get_full_identity()
            active_role = (active.get("active_profile") or {}).get("role")
            if (
                canonical_role(raw_role)[0] != "wizard"
                or active.get("active_profile_id") != owner
                or canonical_role(active_role)[0] != "wizard"
            ):
                return {
                    "success": False,
                    "error": "Pinned personal Vault sources and Apple summaries require the active host owner.",
                }
        citation = None
        try:
            context.validate_provider(provider)
            if provider == "ollama":
                context.validate_network(local_assistant.local_url())
            if pinned:
                if reference_id is None:
                    reference_id = await asyncio.to_thread(
                        reference_catalogue.latest_binder_source_reference, binder_id, source_id
                    )
                excerpt, citation = await asyncio.to_thread(
                    reference_catalogue.read_binder_source_excerpt, binder_id, reference_id
                )
                if discovering and metadata.get("workflow_id") and WorkflowManager().has_binder_summary(
                    owner, metadata["workflow_id"], metadata["step_index"], citation, provider
                ):
                    return {"success": True, "status": "unchanged", "sources": [citation]}
            if provider == "apple_on_device":
                result = await apple_summary.summarise_excerpt(excerpt)
            else:
                model = assistant_profile.preferences(owner)["model"]
                if not model:
                    return {"success": False, "error": "Select an installed Ollama model in OK Assistant."}
                result = await local_assistant.summarise_excerpt(excerpt, model)
        except (ExecutionContextError, ValueError) as exc:
            return {"success": False, "error": str(exc)}
        except httpx.HTTPError:
            return {"success": False, "error": "The local Ollama model request failed."}
        except (OSError, VaultHistoryError):
            return {"success": False, "error": "The local summary input or helper could not be read."}
        if citation:
            result = {**result, "sources": [citation]}
        return {"success": True, "status": "review_pending", "provider": provider, **result}
