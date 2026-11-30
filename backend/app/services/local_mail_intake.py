"""Archive a local mail export and project it into the active profile's Feeds."""

import hashlib
import re
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory

from .feed_store import FeedServer, profile_feed_path
from .workspace_files import _root


def import_eml(owner: str, content: bytes):
    message = BytesParser(policy=policy.default).parsebytes(content)
    if not any(message.get(field) for field in ("Message-ID", "Subject", "From")):
        raise ValueError("The selected file does not contain an email message")
    subject = " ".join(str(message.get("Subject") or "Untitled message").split())
    sender = " ".join(str(message.get("From") or "").split())
    date = " ".join(str(message.get("Date") or "").split())
    part = message.get_body(preferencelist=("plain",))
    body = part.get_content(errors="replace") if part else ""
    text = "\n".join([subject, f"From {sender}", f"Date {date}", "", body])
    fence = "`" * max(3, max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)

    vault = _root("user")
    digest = hashlib.sha256(content).hexdigest()
    owner_key = hashlib.sha256(owner.encode()).hexdigest()[:16]
    archive = vault / "Mail Archive" / owner_key / digest
    if archive.resolve() != archive:
        raise ValueError("The mail archive cannot contain symbolic links")
    archive.parent.mkdir(parents=True, exist_ok=True)
    document = archive / "Message.md"
    if not archive.exists():
        with TemporaryDirectory(prefix=".intake-", dir=archive.parent) as staging:
            staged = Path(staging) / "message"
            original = staged / "Originals" / "Message.eml"
            original.parent.mkdir(parents=True)
            original.write_bytes(content)
            (staged / document.name).write_text(f"{fence}text\n{text}\n{fence}\n", encoding="utf-8")
            try:
                staged.rename(archive)
            except OSError:
                if not archive.is_dir():
                    raise
    original = archive / "Originals" / "Message.eml"
    if original.resolve() != original or document.resolve() != document or not document.is_file():
        raise ValueError("The mail archive is unavailable")
    with original.open("rb") as stream:
        if stream.read(len(content) + 1) != content:
            raise ValueError("The archived message differs from the local export")

    path = "/" + document.relative_to(vault).as_posix()
    feed = FeedServer(str(profile_feed_path(owner)))
    try:
        activity = feed.ingest_activity_sync(
            source="mail", type="mail", title=subject, content=text[:100_000],
            external_id="thunderbird:" + digest,
            metadata={"profile": owner, "vault_path": path, "source_app": "thunderbird"},
        )
    finally:
        feed.close()
    return {"path": path, "activity_id": activity["id"]}
