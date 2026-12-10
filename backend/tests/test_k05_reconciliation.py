"""K05 / C09 fixture proof of contact/task/note reconciliation semantics.

Subtask 3 (unsupported-field retention) lives here; subtasks 4–6 extend the same
file. Everything drives the real adapters' ``representation()`` maps and the real
``merge_fields`` reconciler — no live provider is contacted and ``qualified``
stays ``False`` (see ``docs/handovers/K05_RECONCILIATION_2026-12-10.md``).
"""

from __future__ import annotations

import json
import re

import pytest

from app.services.connections.apple import AppleAdapter
from app.services.connections.providers import GoogleAdapter
from app.services.connections.reconcile import merge_fields


def test_apple_contact_representation_drops_local_only_fields():
    adapter = AppleAdapter(lambda _: None)
    data = {
        "title": "Alice", "body": "Note", "emails": ["a@example.invalid"],
        "phones": ["+1 555 0100"], "firstname": "Alice", "lastname": "Example",
        "company": "Acme", "jobtitle": "Engineer", "vip": True,
        "groups": ["pilot"], "flags": ["red"],
    }
    rep = adapter.representation("contacts", data, {})
    assert set(rep) == {"title", "body", "emails", "phones"}
    assert "company" not in rep and "firstname" not in rep and "lastname" not in rep
    assert "vip" not in rep  # VIP is group membership, exported only via vip_group scope
    # The local record keeps every field; only the exported payload is filtered.
    assert data["company"] == "Acme" and data["firstname"] == "Alice"


def test_google_contact_representation_uses_its_writable_set():
    adapter = GoogleAdapter()
    data = {
        "title": "Alice", "body": "Note", "emails": ["a@example.invalid"],
        "phones": [], "starred": True, "firstname": "Alice", "lastname": "Example",
        "company": "Acme", "jobtitle": "Engineer", "groups": ["people/me"],
        "flags": ["red"],
    }
    rep = adapter.representation("contacts", data, {})
    assert set(rep) == {"title", "body", "emails", "phones", "starred"}
    assert "company" not in rep and "firstname" not in rep and "lastname" not in rep
    assert data["company"] == "Acme"


def test_unsupported_fields_survive_merge_fields_local_only():
    base = {"title": "Alice", "body": "Old", "company": "Acme"}
    local = {**base, "firstname": "Alice", "body": "Local note"}
    remote = {**base, "body": "Old"}
    merged, collisions = merge_fields(base, local, remote)
    assert not collisions
    # Local-only fields the provider never echoes are retained, not dropped,
    # and independent local edits to shared fields survive a remote echo.
    assert merged["firstname"] == "Alice"
    assert merged["company"] == "Acme"
    assert merged["body"] == "Local note"


class NotesFake:
    """In-memory Notes store applying the same rich-note rule as the JXA script.

    ``AppleAdapter.push`` ships a guard that refuses to overwrite a note with
    attachments or rich HTML (the decision lives in Notes.app). This double holds
    notes by id and applies that rule to the script's own payload, so a rich
    target is refused while a plain one is written.
    """

    RICH_TAG = re.compile(r"<(?!/?(?:div|br|h1|p)\b)[a-z][^>]*>|<(?:div|p|h1)\b[^>]*\s(?:style|class)=", re.I)

    def __init__(self):
        self.notes = {
            "note-rich": {
                "name": "Rich note",
                "html": '<div style="font-weight:bold">Bold</div>',
                "attachments": ["image.png"],
                "modified": "2026-12-10T08:00:00Z",
            },
            "note-plain": {
                "name": "Plain note",
                "html": "<div>Plain</div>",
                "attachments": [],
                "modified": "2026-12-10T08:00:00Z",
            },
        }
        self.scripts: list[str] = []

    def runner(self, script):
        self.scripts.append(script)
        match = re.search(r"const c=(\{.*?\});const d=", script)
        assert match, script[:200]
        payload = json.loads(match.group(1))
        note = self.notes[payload["remote"]]
        if note["attachments"] or self.RICH_TAG.search(note["html"]):
            raise RuntimeError(
                "Rich Apple Notes are read-only here; edit the original to "
                "preserve formatting and attachments"
            )
        note["html"] = "<h1>" + payload["data"]["title"] + "</h1><div>" + payload["data"]["body"] + "</div>"
        note["modified"] = "2026-12-10T09:00:00Z"
        return {"id": payload["remote"], "version": note["modified"]}


def test_rich_apple_note_push_is_refused_not_silently_dropped():
    adapter = AppleAdapter(NotesFake().runner)
    record = {"id": "a" * 32, "data": {"title": "Rich note", "body": "Plain edit"}}
    mapping = {"remote": "notes:note-rich", "version": "2026-12-10T08:00:00Z"}
    with pytest.raises(RuntimeError, match="Rich Apple Notes are read-only"):
        adapter.push({}, "notes", {"target": "folder-1"}, record, mapping)


def test_plain_apple_note_push_is_accepted_by_the_same_guard():
    fake = NotesFake()
    adapter = AppleAdapter(fake.runner)
    record = {"id": "b" * 32, "data": {"title": "Plain note", "body": "Edited"}}
    mapping = {"remote": "notes:note-plain", "version": "2026-12-10T08:00:00Z"}
    result = adapter.push({}, "notes", {"target": "folder-1"}, record, mapping)
    assert result["id"] == "note-plain"
    assert "Edited" in fake.notes["note-plain"]["html"]
