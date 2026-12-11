"""Curation stage skills -- thin adapters over the K10 pure core (S5).

Five deterministic stage skills (``curate_inventory``, ``curate_normalize``,
``curate_classify``, ``curate_reconcile``, ``curate_validate``) delegating to
``app.services.curation_pipeline``. Skills run synchronously under the
registry timeout, so batch/cancel/retry/recovery lives in the durable
``CurationQueue`` API; these adapters prove skill output == pipeline stage
output on the same explicit refs. Dry-run only: sources are never written.
"""
from __future__ import annotations

from typing import Any

from app.services import curation_pipeline as curate
from app.skills.base import BaseSkill, SkillMeta, SkillParam

_REFS_PARAM = SkillParam(
    name="refs", type="array", required=True,
    description="Explicit batch refs: [{root: user|shared, path: <relative>}]",
)


def _refs(kwargs: dict[str, Any]) -> list | None:
    refs = kwargs.get("refs")
    return refs if isinstance(refs, list) else None


class CurateInventory(BaseSkill):
    meta = SkillMeta(
        id="curate_inventory", name="Curate Inventory",
        description="Dry-run inventory of an explicit curation batch (hash, size, UID, intake digest)",
        category="knowledge", timeout=60, params=[_REFS_PARAM],
    )

    async def run(self, **kwargs) -> dict:
        refs = _refs(kwargs)
        if refs is None:
            return {"success": False, "error": "refs must be a list of {root, path} items"}
        try:
            items = curate.stage_inventory(refs)
        except curate.CurationRefused as exc:
            return {"success": False, "error": str(exc), "stage": "inventory"}
        return {"success": True, "stage": "inventory", "dry_run": True, "items": items}


class CurateNormalize(BaseSkill):
    meta = SkillMeta(
        id="curate_normalize", name="Curate Normalize",
        description="Dry-run intake normalization of an explicit curation batch (unified diff per item)",
        category="knowledge", timeout=60, params=[_REFS_PARAM],
    )

    async def run(self, **kwargs) -> dict:
        refs = _refs(kwargs)
        if refs is None:
            return {"success": False, "error": "refs must be a list of {root, path} items"}
        try:
            items = curate.stage_normalize(refs)
        except curate.CurationRefused as exc:
            return {"success": False, "error": str(exc), "stage": "normalize"}
        return {"success": True, "stage": "normalize", "dry_run": True, "items": items}


class CurateClassify(BaseSkill):
    meta = SkillMeta(
        id="curate_classify", name="Curate Classify",
        description="Deterministic licence/layer classification of an explicit curation batch",
        category="knowledge", timeout=60, params=[_REFS_PARAM],
    )

    async def run(self, **kwargs) -> dict:
        refs = _refs(kwargs)
        if refs is None:
            return {"success": False, "error": "refs must be a list of {root, path} items"}
        try:
            items = curate.stage_classify(refs)
        except curate.CurationRefused as exc:
            return {"success": False, "error": str(exc), "stage": "classify"}
        return {"success": True, "stage": "classify", "dry_run": True, "items": items}


class CurateReconcile(BaseSkill):
    meta = SkillMeta(
        id="curate_reconcile", name="Curate Reconcile",
        description="Dry-run dedupe/reconciliation of an explicit curation batch by hash and UID",
        category="knowledge", timeout=60, params=[_REFS_PARAM],
    )

    async def run(self, **kwargs) -> dict:
        refs = _refs(kwargs)
        if refs is None:
            return {"success": False, "error": "refs must be a list of {root, path} items"}
        try:
            items = curate.stage_reconcile(refs)
        except curate.CurationRefused as exc:
            return {"success": False, "error": str(exc), "stage": "reconcile"}
        return {"success": True, "stage": "reconcile", "dry_run": True, "items": items}


class CurateValidate(BaseSkill):
    meta = SkillMeta(
        id="curate_validate", name="Curate Validate",
        description="Dry-run intake/preflight validation of an explicit curation batch",
        category="knowledge", timeout=60, params=[_REFS_PARAM],
    )

    async def run(self, **kwargs) -> dict:
        refs = _refs(kwargs)
        if refs is None:
            return {"success": False, "error": "refs must be a list of {root, path} items"}
        try:
            items = curate.stage_validate(refs)
        except curate.CurationRefused as exc:
            return {"success": False, "error": str(exc), "stage": "validate"}
        return {"success": True, "stage": "validate", "dry_run": True, "items": items}
