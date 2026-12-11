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


# --- Subtask 4: duplicate suggestions for tasks/notes + explicit merge follow-through ---

from app.services.connections.engine import SyncEngine
from app.services.connections.reconcile import duplicate_candidates
from app.services.connections.store import CollectionStore


def _record(store, kind, data):
    return store.save("default", kind, data)


def test_duplicate_suggestions_never_cross_kinds(tmp_path):
    store = CollectionStore(tmp_path / "k05.sqlite3")
    task_a = _record(store, "tasks", {"title": "Follow up", "body": "a", "status": "todo",
                                      "emails": ["shared@example.invalid"]})
    task_b = _record(store, "tasks", {"title": "Follow up copy", "body": "b", "status": "todo",
                                      "emails": ["shared@example.invalid"]})
    contact = _record(store, "contacts", {"title": "Follow up", "body": "",
                                          "emails": ["shared@example.invalid"],
                                          "phones": ["+1 555 0100"]})
    note_a = _record(store, "notes", {"title": "Release notes", "body": "v1"})
    note_b = _record(store, "notes", {"title": "Release notes", "body": "v2"})
    candidates = duplicate_candidates(store.records("default"))
    pairs = {(c["left"], c["right"]) for c in candidates}
    # Same-kind strong evidence (tasks sharing an email) is suggested...
    assert (task_a["id"], task_b["id"]) in pairs or (task_b["id"], task_a["id"]) in pairs
    assert any(
        c["reason"] == "email" and {c["left"], c["right"]} == {task_a["id"], task_b["id"]}
        for c in candidates
    )
    # ...the same-kind title-only pair (notes) stays a weak suggestion...
    assert any(
        c["reason"] == "similar title — review content"
        and {c["left"], c["right"]} == {note_a["id"], note_b["id"]}
        for c in candidates
    )
    # ...and no candidate ever pairs records of different kinds.
    by_id = {r["id"]: r["kind"] for r in store.records("default")}
    assert all(by_id[c["left"]] == by_id[c["right"]] for c in candidates)
    assert {contact["id"]} <= set(by_id)  # contact exists; it simply pairs with nothing


def test_title_only_tasks_stay_suggestion_only_without_merge(tmp_path):
    store = CollectionStore(tmp_path / "k05.sqlite3")
    first = _record(store, "tasks", {"title": "Water plants", "body": "one", "status": "todo"})
    second = _record(store, "tasks", {"title": "Water plants", "body": "two", "status": "todo"})
    candidates = duplicate_candidates(store.records("default"))
    assert [c["reason"] for c in candidates] == ["similar title — review content"]
    assert {candidates[0]["left"], candidates[0]["right"]} == {first["id"], second["id"]}
    # Suggestion only: both records remain live and unmerged.
    assert store.record("default", first["id"])["data"].get("merged_into") is None
    assert store.record("default", second["id"])["data"].get("merged_into") is None


def test_merge_task_redirects_replicas_and_hides_loser(tmp_path, monkeypatch):
    monkeypatch.setenv("UFLOW_TASKS_DIR", str(tmp_path / "flow"))
    store = CollectionStore(tmp_path / "k05.sqlite3")
    engine = SyncEngine(store, {})
    monkeypatch.setattr(engine, "project_feed", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_tasks", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_notes", lambda *a: None)
    keep = _record(store, "tasks", {"title": "Water plants", "body": "left", "status": "todo"})
    lose = _record(store, "tasks", {"title": "Water plants copy", "body": "right", "status": "todo"})
    store.acknowledge("conn-1", "tasks:list/write-1", lose["id"], lose["data"], "v1")
    store.conflict("conn-1", "tasks:list/write-1", lose["id"], {"title": "Incoming"}, "v2")
    merged = engine.merge("default", keep["id"], lose["id"])
    assert merged["id"] == keep["id"]
    loser = store.record("default", lose["id"])
    assert loser["data"]["merged_into"] == keep["id"]
    # Replicas and conflicts were redirected onto the survivor.
    replica = store.replica("conn-1", "tasks:list/write-1")
    assert replica["record"] == keep["id"]
    # The loser hides from user-facing projections (the API filters merged_into);
    # its row stays for audit, so `records()` still returns it flagged.
    visible = [r for r in store.records("default", "tasks")
               if not r["data"].get("merged_into")]
    assert [r["id"] for r in visible] == [keep["id"]]
    assert not any(c["record"] == lose["id"] for c in store.conflicts("default"))


def test_merge_note_hides_loser_without_deleting_its_vault_file(tmp_path, monkeypatch):
    import hashlib

    from app.core.settings import settings

    monkeypatch.setattr(settings, "vault_root", tmp_path / "Vault")
    store = CollectionStore(tmp_path / "k05.sqlite3")
    engine = SyncEngine(store, {})
    monkeypatch.setattr(engine, "project_feed", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_tasks", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_notes", lambda *a: None)
    keep = _record(store, "notes", {"title": "Shopping list", "body": "milk"})
    lose = _record(store, "notes", {"title": "Shopping list copy", "body": "eggs"})
    engine.project("default", keep)
    engine.project("default", lose)
    folder = (
        tmp_path / "Vault" / "Connections"
        / hashlib.sha256(b"default").hexdigest()[:10]
    )
    loser_path = folder / (lose["id"] + ".md")
    assert loser_path.is_file()
    merged = engine.merge("default", keep["id"], lose["id"])
    assert merged["id"] == keep["id"]
    assert store.record("default", lose["id"])["data"]["merged_into"] == keep["id"]
    # The loser disappears from user-facing projections but its file is not deleted.
    visible = [r for r in store.records("default", "notes")
               if not r["data"].get("merged_into")]
    assert [r["id"] for r in visible] == [keep["id"]]


# --- Subtask 5: flag-routine opt-in scope ---

from types import SimpleNamespace

import pytest

from app.services.connections.engine import SyncEngine as _Engine


class _FlagAdapter:
    """Pull-only fake returning fixed rows per kind; records nothing on push."""

    def __init__(self, rows_by_kind):
        self.rows_by_kind = rows_by_kind

    def pull(self, _connection, kind, _scope):
        import copy

        return copy.deepcopy(self.rows_by_kind.get(kind, []))

    def push(self, *args):  # pragma: no cover - pull-only scopes never push
        raise AssertionError("pull-only flag scope must not push")


@pytest.fixture
def flag_world(tmp_path, monkeypatch):
    from app.services import identity

    # The Apple adapter is Darwin-only (capabilities.py); SyncEngine.sync()
    # correctly refuses it as unsupported_platform elsewhere (e.g. Linux CI)
    # before dispatch. This fixture injects a fake adapter, so present the
    # host as Darwin — same stub test_k04_snackbar_sync_proof uses.
    monkeypatch.setattr(
        "app.services.connections.engine.platform.system", lambda: "Darwin"
    )
    monkeypatch.setattr(identity, "load_identity", lambda: SimpleNamespace(
        profiles=[SimpleNamespace(id="default", role="owner")]
    ))
    monkeypatch.setenv("UFLOW_TASKS_DIR", str(tmp_path / "flow"))
    store = CollectionStore(tmp_path / "k05-flag.sqlite3")
    adapter = _FlagAdapter({
        "contacts": [
            {"id": "person-star", "version": "1",
             "data": {"title": "Star Person", "body": "", "starred": True}},
            {"id": "person-vip", "version": "1",
             "data": {"title": "Vip Person", "body": "", "vip": True}},
            {"id": "person-flag", "version": "1",
             "data": {"title": "Flag Person", "body": "", "flags": ["red"]}},
            {"id": "person-plain", "version": "1",
             "data": {"title": "Plain Person", "body": ""}},
        ],
        "notes": [
            {"id": "note-flag", "version": "1",
             "data": {"title": "Flagged note", "body": "note body", "flags": ["blue"]}},
            {"id": "note-plain", "version": "1",
             "data": {"title": "Plain note", "body": "quiet"}},
        ],
    })
    connection = store.configure(
        "default", "apple",
        {
            "enabled": True,
            "collections": {
                "contacts": {"lists": ["people/me"], "direction": "pull"},
                "notes": {"lists": ["folder-1"], "direction": "pull"},
            },
        },
    )
    engine = _Engine(store, {"apple": adapter})
    monkeypatch.setattr(engine, "project_feed", lambda *a: None)
    monkeypatch.setattr(engine, "project", lambda *a, **kw: None)
    monkeypatch.setattr(engine, "refresh_tasks", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_notes", lambda *a: None)
    return store, adapter, connection, engine


def _sync_flag(flag_world):
    import asyncio

    store, _, connection, engine = flag_world
    return asyncio.run(engine.sync("default", connection["id"]))


def test_flag_action_unset_creates_no_tasks(flag_world):
    store, _, _, _ = flag_world
    result = _sync_flag(flag_world)
    assert result["automated_tasks"] == 0
    assert store.records("default", "tasks") == []


def test_flag_routine_fires_once_per_flagged_starred_vip_source(flag_world):
    store, _, connection, _ = flag_world
    config = connection["config"]
    config["collections"]["contacts"]["flag_action"] = "create-task"
    config["collections"]["notes"]["flag_action"] = "create-task"
    store.configure("default", "apple", config, connection["id"])
    result = _sync_flag(flag_world)
    # starred + vip + flagged contacts and the flagged note: one task each.
    assert result["automated_tasks"] == 4
    tasks = store.records("default", "tasks")
    assert len(tasks) == 4
    assert {t["data"]["origin_record"] for t in tasks} <= {
        r["id"] for r in store.records("default", "contacts")
    } | {r["id"] for r in store.records("default", "notes")}
    # A second poll creates nothing: the rule replica guards each source once.
    second = _sync_flag(flag_world)
    assert second["automated_tasks"] == 0
    assert len(store.records("default", "tasks")) == 4


def test_unselected_records_never_fire_the_flag_routine(flag_world):
    store, _, connection, _ = flag_world
    config = connection["config"]
    config["collections"]["contacts"]["flag_action"] = "create-task"
    config["collections"]["contacts"]["selection"] = "records"
    config["collections"]["contacts"]["records"] = ["person-plain"]
    store.configure("default", "apple", config, connection["id"])
    result = _sync_flag(flag_world)
    # Scope selection precedes the routine: only the plain (selected) contact
    # is pulled, and unflagged sources create nothing.
    assert result["automated_tasks"] == 0
    assert store.records("default", "tasks") == []
    pulled = {r["data"]["title"] for r in store.records("default", "contacts")}
    assert pulled == {"Plain Person"}
