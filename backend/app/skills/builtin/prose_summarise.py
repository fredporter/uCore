"""prose_summarise — summarise a document on-device, without a copy leaving the machine.

The second half of the writing pair: ``prose_edit`` changes prose, this one condenses it
for a Feeds entry, a Binder index or a handover note. Same gateway, same rule — it returns
text and writes nothing.

    params: path, style (concise|detailed|bullet_points), max_length
"""
from __future__ import annotations

from pathlib import Path

from app.skills.base import BaseSkill, SkillMeta, SkillParam


class ProseSummarise(BaseSkill):
    meta = SkillMeta(
        id="prose_summarise",
        name="Prose Summarise",
        description="Summarise a document with on-device Apple Intelligence and return the text",
        category="writing",
        timeout=120,
        params=[
            SkillParam(name="path", type="string", required=True, description="Document to summarise"),
            SkillParam(name="style", type="string", required=False, default="concise",
                       description="concise | detailed | bullet_points"),
            SkillParam(name="max_length", type="integer", required=False, default=500,
                       description="Target length in characters"),
        ],
    )

    async def run(self, **kwargs) -> dict:
        from app.services import writing_assist

        source = Path(str(kwargs.get("path") or "")).expanduser()
        if not source.is_file():
            return {"success": False, "error": f"no such document: {source}"}

        text = source.read_text(encoding="utf-8", errors="replace")
        status = await writing_assist.available()
        if not status["available"]:
            return {
                "success": False,
                "error": "on-device writing backend is not answering",
                "detail": status.get("detail", ""),
            }

        try:
            result = await writing_assist.assist(
                text,
                mode="summarise",
                style=str(kwargs.get("style") or "concise"),
            )
        except (writing_assist.WritingUnavailable, ValueError) as error:
            return {"success": False, "error": str(error)}

        return {
            "success": True,
            "source": str(source),
            "summary": result["text"],
            "backend": result["backend"],
            "input_chars": result["input_chars"],
            "truncated": result["truncated"],
        }
