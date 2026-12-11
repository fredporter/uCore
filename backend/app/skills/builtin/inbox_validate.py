"""inbox_validate - re-check a staged original and mint an opaque validated ref."""
from __future__ import annotations

from app.skills.base import BaseSkill, SkillMeta, SkillParam
from app.skills.builtin.inbox_common import resolve_owner, store


class InboxValidate(BaseSkill):
    uses_execution_context = True
    meta = SkillMeta(
        id="inbox_validate",
        name="Validate Inbox Item",
        description="Re-check bounds and SHA-256 of a staged Inbox original",
        category="general",
        timeout=60,
        params=[SkillParam(name="item", description="Opaque Inbox item id (inb-...)")],
    )

    async def run(self, *, context=None, item=None, **kwargs) -> dict:
        owner, _role, error = resolve_owner(context)
        if error:
            return {"success": False, "error": error, "reason": "no_eligible_profile"}
        item_id = str(item or "").strip()
        inbox = store()
        record = inbox.get_item(owner, item_id)
        if record is None:
            return {"success": False, "error": "Inbox item not found for this profile", "reason": "item_not_found"}
        if record.get("status") == "failed":
            return {"success": False, "error": record.get("error") or "Item previously failed", "reason": "item_failed"}
        if not inbox.verify_checksum(record):
            inbox.update_item(owner, item_id, status="failed", error="Checksum mismatch on validate")
            return {"success": False, "error": "Inbox original failed checksum verification", "reason": "checksum_mismatch"}
        validated_ref = f"validated:{item_id}:{record['sha256'][:12]}"
        inbox.update_item(owner, item_id, status="validated", validated_ref=validated_ref, error=None)
        return {
            "success": True,
            "item_id": item_id,
            "validated_ref": validated_ref,
            "sha256": record["sha256"],
            "file_name": record["file_name"],
        }
