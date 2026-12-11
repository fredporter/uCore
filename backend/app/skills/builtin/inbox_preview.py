"""inbox_preview - idempotent bounded local preview of a validated original."""
from __future__ import annotations

from pathlib import Path

from app.services.markdown_import_pipeline import convert_content_to_markdown
from app.skills.base import BaseSkill, SkillMeta, SkillParam
from app.skills.builtin.inbox_common import resolve_owner, store


def _frontmatter(record: dict) -> str:
    return (
        "---\n"
        f"item_id: \"{record['item_id']}\"\n"
        f"source_file: \"{record['file_name']}\"\n"
        f"source_sha256: \"{record['sha256']}\"\n"
        "privacy: \"private\"\n"
        "---\n\n"
    )


class InboxPreview(BaseSkill):
    uses_execution_context = True
    meta = SkillMeta(
        id="inbox_preview",
        name="Preview Inbox Item",
        description="Generate the bounded local Markdown preview of a validated Inbox item",
        category="general",
        timeout=60,
        params=[SkillParam(name="item", description="Validated ref from inbox_validate")],
    )

    async def run(self, *, context=None, item=None, **kwargs) -> dict:
        owner, _role, error = resolve_owner(context)
        if error:
            return {"success": False, "error": error, "reason": "no_eligible_profile"}
        inbox = store()
        item_id, item_sha = _parse_ref(str(item or ""))
        record = inbox.get_item(owner, item_id) if item_id else None
        if record is None:
            return {"success": False, "error": "Inbox item not found for this profile", "reason": "item_not_found"}
        expected = record.get("validated_ref")
        if not expected or expected != str(item).strip():
            return {"success": False, "error": "Preview requires the validated ref minted by inbox_validate", "reason": "not_validated"}
        if item_sha and item_sha != record["sha256"][:12]:
            return {"success": False, "error": "Validated ref does not match the staged original", "reason": "checksum_mismatch"}
        try:
            raw = inbox.read_original(record).decode("utf-8")
        except (OSError, UnicodeDecodeError):
            inbox.update_item(owner, item_id, status="needs_attention", error="Original could not be read as text")
            return {"success": False, "error": "Original could not be read as text; original preserved", "reason": "unreadable"}
        suffix = Path(record["file_name"]).suffix.lstrip(".").lower()
        conversion = convert_content_to_markdown(raw, source_format=suffix or "auto")
        updated = inbox.write_preview(owner, item_id, _frontmatter(record) + conversion.markdown)
        if updated is None:
            return {"success": False, "error": "Inbox item disappeared during preview", "reason": "item_not_found"}
        return {
            "success": True,
            "item_id": item_id,
            "preview_ref": updated["preview_ref"],
            "preview_writes": updated["preview_writes"],
            "converter_plugin_id": conversion.plugin_id,
        }


def _parse_ref(ref: str) -> tuple[str, str]:
    parts = ref.split(":")
    if len(parts) == 3 and parts[0] == "validated":
        return parts[1], parts[2]
    return ref, ""
