"""Canonical bridge from Feed activities to markdown-backed user workflow tasks."""
from __future__ import annotations

import hashlib
import re
from typing import Any

from app.services.tasker_bridge import render_task_markdown, slugify

_SPACE = re.compile(r"\s+")


def content_key(*, source: str, profile: str, title: str, body: str) -> str:
    """Identity of a feed item's content, independent of its activity id.

    A repeated message arrives as a new activity with a new id, so matching on
    the activity id alone lets identical content become another task. This key
    collapses exactly-identical content and leaves a genuinely different message
    with the same title as its own task.
    """
    normalised = "\x1f".join(
        _SPACE.sub(" ", str(part)).strip().lower()
        for part in (source, profile, title, body)
    )
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]


def promote_activity_to_task(
    activity: dict[str, Any],
    *,
    title: str | None = None,
    board: str = "inbox",
    priority: str = "medium",
    binder: str = "",
    mission: str | None = None,
    due_date: str | None = None,
    rule_id: str | None = None,
    sync_apple_reminders: bool = False,
    archive_source_mail: bool = False,
) -> dict[str, Any]:
    from app.flow.task_store import default_tasker_dir
    activity_id = int(activity["id"])
    task_title = str(title or activity.get("title") or "Feed item").strip()
    source = str(activity.get("source") or "feed")
    from app.services.identity import get_full_identity
    profile = get_full_identity().get("active_profile_id") or "default"
    source_id = f"feed-{activity_id}" if profile == "default" else f"feed-{slugify(profile)}-{activity_id}"
    body_text = str(activity.get("content") or "")
    dedupe_key = content_key(source=source, profile=profile, title=task_title, body=body_text)
    from app.api.tasker_api import _parse_markdown_task
    base = default_tasker_dir().resolve()
    for existing in base.glob('*/*.md'):
        if not existing.resolve().is_relative_to(base):
            continue
        record = _parse_markdown_task(existing)
        if record.get('source') != f'feed:{source}' or record.get('profile', 'default') != profile:
            continue
        same_activity = str(record.get('source_id')) in {source_id, str(activity_id)}
        same_content = record.get('dedupe_key') == dedupe_key or content_key(
            source=source,
            profile=profile,
            title=str(record.get('title') or ''),
            body=str(record.get('description') or record.get('body') or ''),
        ) == dedupe_key
        if same_activity or same_content:
            return {'task_id':record['id'], 'path':str(existing), 'reminders_sync':None, 'mail_archived':None, 'existing':True, 'deduplicated': not same_activity, 'binder': record.get('binder')}
    target_dir = default_tasker_dir() / slugify(board or "inbox")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"todo-{slugify(task_title)}-{source_id}.md"
    tags = ["user", "feed", source]
    if rule_id:
        tags.append(f"rule-{slugify(rule_id)}")

    metadata: dict[str, Any] = {
        "profile": profile,
        "id": source_id,
        "priority": priority,
        "binder": binder,
        "tags": tags,
        "dedupe_key": dedupe_key,
    }
    if mission:
        metadata["mission"] = mission
    if due_date:
        metadata["due"] = due_date

    reminders_result = None
    if sync_apple_reminders:
        try:
            from app.services.apple_feed_sync import AppleFeedSync

            target_list = binder if binder and binder != "Sandbox" else "uDos"
            reminders_result = AppleFeedSync().export_reminder(
                title=task_title,
                notes=str(activity.get("content") or ""),
                list_name=target_list,
                due_date=due_date,
            )
            if reminders_result.get("ok"):
                tags.append("synced:apple-reminders")
        except Exception:
            pass

    mail_archived_result = None
    if archive_source_mail and source == "mail":
        try:
            from app.services.apple_feed_sync import AppleFeedSync

            ext_id = str(activity.get("external_id") or "")
            if ext_id:
                mail_archived_result = AppleFeedSync().archive_email(ext_id)
        except Exception:
            pass

    target.write_text(
        render_task_markdown(
            title=task_title,
            source=f"feed:{source}",
            source_id=source_id,
            status="todo",
            body=body_text,
            metadata=metadata,
        ),
        encoding="utf-8",
    )
    return {
        "task_id": source_id,
        "binder": binder,
        "path": str(target),
        "reminders_sync": reminders_result,
        "mail_archived": mail_archived_result,
    }
