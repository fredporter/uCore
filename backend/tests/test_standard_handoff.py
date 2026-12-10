"""K04 subtask 5: Linux standards (.vcf/.ics) file handoff import."""

from __future__ import annotations

import pytest

from app.services.connections.store import CollectionStore
from app.services.standard_handoff import (
    MAX_BYTES,
    import_standard,
    parse_components,
)

VCARD = b"""BEGIN:VCARD
VERSION:3.0
FN:Ada Fixture
N:Fixture;Ada;;;
EMAIL;TYPE=WORK:ada@example.invalid
TEL;TYPE=CELL:+1 555 0101
NOTE:First contact\\nSecond line
ORG:Example Org
TITLE:Engineer
UID:uid-ada-1
END:VCARD
BEGIN:VCARD
VERSION:3.0
FN:Bob Fixture
EMAIL:bob@example.invalid
UID:uid-bob-1
END:VCARD
"""

ICAL = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Fixture//EN
BEGIN:VEVENT
UID:event-1
SUMMARY:Planning meeting
DESCRIPTION:Discuss the handoff
DTSTART:20261215T140000Z
DTEND:20261215T150000Z
END:VEVENT
BEGIN:VTODO
UID:todo-1
SUMMARY:File the report
DESCRIPTION:Quarterly summary
DUE:20261220T090000Z
STATUS:NEEDS-ACTION
END:VTODO
BEGIN:VTODO
UID:todo-2
SUMMARY:Done item
STATUS:COMPLETED
END:VTODO
END:VCALENDAR
"""

RECURRING = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:event-r
SUMMARY:Weekly standup
DTSTART:20261215T140000Z
DTEND:20261215T150000Z
RRULE:FREQ=WEEKLY
END:VEVENT
END:VCALENDAR
"""


@pytest.fixture
def store(tmp_path):
    return CollectionStore(tmp_path / "handoff.sqlite3")


def test_vcf_imports_contacts_with_stable_identity(store):
    result = import_standard(store, "default", VCARD)
    assert result["imported"] == 2 and result["mode"] == "standard-file-handoff"
    assert result["kinds"] == {"contacts": 2}
    ada = next(r for r in store.records("default", "contacts") if r["data"]["title"] == "Ada Fixture")
    assert ada["data"]["emails"] == ["ada@example.invalid"]
    assert ada["data"]["phones"] == ["+1 555 0101"]
    assert ada["data"]["company"] == "Example Org"
    assert ada["data"]["jobtitle"] == "Engineer"
    assert ada["data"]["body"] == "First contact\nSecond line"
    assert ada["data"]["source_uid"] == "uid-ada-1"
    # Re-import is idempotent: 0 new, 0 changed.
    again = import_standard(store, "default", VCARD)
    assert again["imported"] == 0 and again["updated"] == 0
    assert len(store.records("default", "contacts")) == 2


def test_ics_imports_events_and_tasks(store):
    result = import_standard(store, "default", ICAL)
    assert result["imported"] == 3 and result["kinds"] == {"calendar": 1, "tasks": 2}
    event = store.records("default", "calendar")[0]
    assert event["data"]["title"] == "Planning meeting"
    assert event["data"]["start"] == {"dateTime": "2026-12-15T14:00:00Z"}
    assert event["data"]["end"] == {"dateTime": "2026-12-15T15:00:00Z"}
    tasks = {r["data"]["title"]: r["data"] for r in store.records("default", "tasks")}
    assert tasks["File the report"]["status"] == "todo"
    assert tasks["File the report"]["due"] == "2026-12-20T09:00:00Z"
    assert tasks["Done item"]["status"] == "completed"
    again = import_standard(store, "default", ICAL)
    assert again["imported"] == 0 and again["updated"] == 0


def test_changed_export_updates_in_place(store):
    import_standard(store, "default", VCARD)
    changed = VCARD.replace(b"ada@example.invalid", b"ada.new@example.invalid")
    result = import_standard(store, "default", changed)
    assert result["imported"] == 0 and result["updated"] == 1
    ada = next(r for r in store.records("default", "contacts") if r["data"]["source_uid"] == "uid-ada-1")
    assert ada["data"]["emails"] == ["ada.new@example.invalid"]
    assert len(store.records("default", "contacts")) == 2


def test_no_uid_dedupes_by_content_hash(store):
    content = b"BEGIN:VCARD\nVERSION:3.0\nFN:No UID Person\nEMAIL:nouid@example.invalid\nEND:VCARD\n"
    assert import_standard(store, "default", content)["imported"] == 1
    assert import_standard(store, "default", content)["imported"] == 0
    assert len(store.records("default", "contacts")) == 1


def test_recurrence_and_attachments_are_rejected(store):
    with pytest.raises(ValueError, match="RRULE"):
        import_standard(store, "default", RECURRING)
    with pytest.raises(ValueError, match="ATTACH"):
        import_standard(store, "default", ICAL.replace(b"SUMMARY:Planning meeting", b"SUMMARY:Planning meeting\nATTACH:https://example.invalid/f.pdf"))
    assert store.records("default") == []


def test_oversize_and_malformed_are_rejected(store):
    with pytest.raises(ValueError, match="under 2 MB"):
        parse_components(b"x" * (MAX_BYTES + 1))
    with pytest.raises(ValueError, match="empty"):
        parse_components(b"   \n")
    with pytest.raises(ValueError, match="Malformed"):
        parse_components(b"BEGIN:VCARD\nNOT_A_PROP\nEND:VCARD\n")
    with pytest.raises(ValueError, match="Unsupported component"):
        parse_components(b"BEGIN:VJOURNAL\nUID:x\nSUMMARY:Nope\nEND:VJOURNAL\n")


def test_event_without_start_is_rejected(store):
    content = b"BEGIN:VEVENT\nUID:e1\nSUMMARY:No start\nEND:VEVENT\n"
    with pytest.raises(ValueError, match="DTSTART"):
        parse_components(content)


def test_other_profile_isolation(store):
    import_standard(store, "alice", VCARD)
    assert len(store.records("alice")) == 2
    assert store.records("bob") == []
    # Same UID in another profile is a separate record with a different id.
    import_standard(store, "bob", VCARD)
    alice_ids = {r["id"] for r in store.records("alice")}
    bob_ids = {r["id"] for r in store.records("bob")}
    assert alice_ids.isdisjoint(bob_ids)


def test_source_hint_mismatch_is_rejected(store):
    with pytest.raises(ValueError, match="calendar export"):
        import_standard(store, "default", ICAL, source="vcf")
    with pytest.raises(ValueError, match="contacts file"):
        import_standard(store, "default", VCARD, source="ics")
