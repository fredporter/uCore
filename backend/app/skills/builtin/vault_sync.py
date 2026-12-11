"""vault_sync — Rebuild the unified vault library index.

Scans the configured vault roots (``settings.vault_paths()``: personal
``~/Documents/Vault`` by default, shared ``~/Documents/Shared``, public
``~/Public``) into the FTS5 index at ``$UDOS_HOME/indices/library.db``,
then reports per-source file counts.

Usage:
  POST /api/skills/vault_sync/run
  Body: { "dry_run": false, "summary_only": true }
"""

from __future__ import annotations

import asyncio

from app.services import library_index
from app.skills.base import BaseSkill, SkillMeta, SkillParam

_index_work: asyncio.Task | None = None


class VaultSync(BaseSkill):
    meta = SkillMeta(
        id="vault_sync",
        name="Vault Sync",
        description="Rebuild the vault library index from the configured vault roots (~/Documents/Vault, ~/Documents/Shared, ~/Public by default)",
        category="maintenance",
        timeout=300,
        params=[
            SkillParam(
                name="dry_run",
                type="boolean",
                required=False,
                default=False,
                description="Only report the vault roots without rebuilding",
            ),
            SkillParam(
                name="summary_only",
                type="boolean",
                required=False,
                default=True,
                description="Return condensed per-source counts",
            ),
        ],
        requires_confirmation=True,
    )

    async def run(self, **kwargs) -> dict:
        dry_run = bool(kwargs.get("dry_run", False))
        summary_only = bool(kwargs.get("summary_only", True))

        if dry_run:
            return {
                "success": True,
                "status": "dry-run",
                "dry_run": True,
                "sources": [
                    {"source": key, "path": str(path)}
                    for key, path in library_index.VAULT_PATHS.items()
                ],
            }

        global _index_work
        if _index_work is None or _index_work.done():
            _index_work = asyncio.create_task(asyncio.to_thread(library_index.build_index))
        result = await asyncio.shield(_index_work)
        if summary_only:
            sources = result.get("sources", [])
            return {
                "success": True,
                "status": "ok",
                "total_indexed": result.get("total_indexed", 0),
                "sources": [
                    {
                        "source": s.get("source"),
                        "files": s.get("files", 0),
                        "status": s.get("status"),
                    }
                    for s in sources
                ],
            }
        return {"success": True, "status": "ok", **result}
