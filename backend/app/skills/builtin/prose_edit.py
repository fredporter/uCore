"""prose_edit — improve a document with Apple's on-device intelligence, as a proposal.

Writes nothing in place. It reads a document, asks the local Apple Intelligence gateway to
rewrite / summarise / reformat it, and writes the result beside the original as
``<name>.proposed.md`` — because an on-device model is a good editor and a poor authority
on someone else's writing.

    params: path (document), mode (rewrite|summarise|format), tone, style, format_type,
            instruction, apply (replace the original, keeping a .orig copy)
"""
from __future__ import annotations

from pathlib import Path

from app.skills.base import BaseSkill, SkillMeta, SkillParam

#: Where a proposal may be written. Canon is read-only, so proposals land next to the
#: original in the user's own lanes.
ALLOWED_ROOTS = ("Vault", "Shared", "Public")


class ProseEdit(BaseSkill):
    meta = SkillMeta(
        id="prose_edit",
        name="Prose Edit",
        description="Rewrite, summarise or reformat a document with on-device Apple Intelligence, as a proposal",
        category="writing",
        timeout=180,
        params=[
            SkillParam(name="path", type="string", required=True, description="Document to work on"),
            SkillParam(
                name="mode", type="string", required=False, default="rewrite",
                description="rewrite | summarise | format",
            ),
            SkillParam(name="tone", type="string", required=False, default="professional",
                       description="professional | casual | technical | creative"),
            SkillParam(name="style", type="string", required=False, default="concise",
                       description="summarise style: concise | detailed | bullet_points"),
            SkillParam(name="format_type", type="string", required=False, default="markdown",
                       description="format target: markdown | html | latex | text"),
            SkillParam(name="instruction", type="string", required=False, default="",
                       description="Extra instruction for the rewrite"),
            SkillParam(name="apply", type="boolean", required=False, default=False,
                       description="Replace the original, keeping a .orig copy"),
            SkillParam(name="dry_run", type="boolean", required=False, default=False,
                       description="Report what would happen without writing"),
            SkillParam(name="agent", type="string", required=False, default="",
                       description="Agent name from config/agents.json; resolves to a backend order"),
        ],
    )

    async def run(self, **kwargs) -> dict:
        from app.core import canon_guard
        from app.services import writing_assist

        source = Path(str(kwargs.get("path") or "")).expanduser()
        if not source.is_file():
            return {"success": False, "error": f"no such document: {source}"}
        if not any(part in ALLOWED_ROOTS for part in source.parts):
            return {
                "success": False,
                "error": (
                    "prose_edit only writes proposals inside "
                    f"{', '.join(ALLOWED_ROOTS)}"
                ),
            }
        # ``Public`` contains Layer 0 canon, so a root check alone is not enough: the
        # published tree is read-only by design and the proposal must land beside
        # writable content or not at all.
        if canon_guard.is_canon_path(source):
            return {
                "success": False,
                "error": (
                    f"{source} is published canon (read-only): copy it into a writable "
                    "lane first, or edit the repository and publish"
                ),
            }

        text = source.read_text(encoding="utf-8", errors="replace")
        status = await writing_assist.available()
        if not status["available"]:
            return {
                "success": False,
                "error": "on-device writing backend is not answering",
                "detail": status.get("detail", ""),
                "hint": "start it with: launchctl kickstart -k gui/$(id -u)/com.udos.apple-intelligence",
            }

        try:
            # An agent names a capability, so this skill never has to know or care which
            # model is current: the policy picks the provider and the ranking picks the
            # local model.
            agent = str(kwargs.get("agent") or "").strip()
            backend = ""
            if agent:
                resolved = writing_assist.agent_order(agent)
                probe = await writing_assist.backends()   # probed once, not per candidate
                backend = next(
                    (name for name in resolved["order"]
                     if probe["backends"].get(name, {}).get("generating")),
                    "",
                )
            result = await writing_assist.assist(
                text,
                mode=str(kwargs.get("mode") or "rewrite"),
                tone=str(kwargs.get("tone") or "professional"),
                style=str(kwargs.get("style") or "concise"),
                format_type=str(kwargs.get("format_type") or "markdown"),
                instruction=str(kwargs.get("instruction") or ""),
                backend=backend,
            )
        except (writing_assist.WritingUnavailable, ValueError) as error:
            return {"success": False, "error": str(error)}

        proposal = source.with_suffix(".proposed.md")
        payload = {
            "success": True,
            "source": str(source),
            "proposal": str(proposal),
            "mode": result["mode"],
            "backend": result["backend"],
            "input_chars": result["input_chars"],
            "output_chars": result["output_chars"],
            "truncated": result["truncated"],
            "preview": result["text"][:400],
        }

        if kwargs.get("dry_run"):
            payload["applied"] = False
            return payload

        proposal.write_text(result["text"], encoding="utf-8")
        if kwargs.get("apply"):
            backup = source.with_suffix(".orig.md")
            if not backup.exists():
                backup.write_text(text, encoding="utf-8")
            source.write_text(result["text"], encoding="utf-8")
            payload["applied"] = True
            payload["backup"] = str(backup)
        else:
            payload["applied"] = False
        return payload
