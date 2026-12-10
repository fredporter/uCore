"""K04 fixture proof of selected-scope Apple sync (subtasks 1).

Drives the real ``AppleAdapter`` against an in-memory fake of the JXA scripts it emits,
through the real ``SyncEngine`` and a tmp ``CollectionStore``. This is the fixture-level
evidence for the disposable-Mac pilot scope (one Reminders list ``both``, one Contacts
group pull-only); it does not claim live qualification — ``qualified`` stays ``False``
everywhere until the operator-assisted live round trip is recorded in
``docs/handovers/K04_SNACKBAR_SYNC_QUALIFICATION_2026-12-10.md``.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid

import pytest

from app.services.connections.apple import AppleAdapter
from app.services.connections.engine import SyncEngine, cancel_key
from app.services.connections.store import CollectionStore

PILOT_LIST = "pilot-list-1"
OTHER_LIST = "family-list-9"
PILOT_GROUP = "pilot-group-1"
OTHER_GROUP = "vip-group-9"
PILOT_FOLDER = "pilot-folder-1"
OTHER_FOLDER = "other-folder-9"


def _payload(script: str) -> dict:
    match = re.search(r"const c=(\{.*?\});const d=", script)
    assert match, script[:200]
    return json.loads(match.group(1))


def _config(script: str) -> dict:
    match = re.search(r"const c=(\{.*?\});", script)
    assert match, script[:200]
    return json.loads(match.group(1))


def _strip_marker(body: str) -> str:
    return re.sub(r"\n*uCore record: [a-f0-9]+\s*$", "", body or "").strip()


def _reminder(rid, name, body, completed=False, due="", modified="2026-12-10T08:00:00Z"):
    return {
        "id": rid, "name": name, "body": body, "completed": completed,
        "due": due, "modified": modified,
    }


def _note(nid, name, body, modified="2026-12-10T08:00:00Z"):
    return {"id": nid, "name": name, "body": body, "modified": modified}


def _person(pid, name, first, last, note, emails, phones, modified="2026-12-10T08:00:00Z"):
    return {
        "id": pid, "name": name, "firstName": first, "lastName": last,
        "organization": "", "jobTitle": "", "note": note,
        "emails": list(emails), "phones": list(phones), "modified": modified,
    }


class FakeNativeApps:
    """In-memory Reminders/Contacts faithful to the JXA the adapter emits.

    Parses the adapter's own config/payload JSON the way the real ``osascript``
    side receives it, and applies the same guards the native scripts carry
    (missing remote, version checks, append-only addresses).
    """

    def __init__(self):
        self.lists = {
            PILOT_LIST: {
                "name": "uCore pilot",
                "reminders": [
                    _reminder("rem-1", "Pilot reminder", "Disposable fixture body",
                              due="2026-12-20T09:00:00.000Z")
                ],
            },
            OTHER_LIST: {
                "name": "Family",
                "reminders": [
                    _reminder("rem-x", "Unselected reminder", "Must never enter the store")
                ],
            },
        }
        self.groups = {
            PILOT_GROUP: {
                "name": "uCore pilot contacts",
                "people": [
                    _person("person-1", "Pilot Person", "Pilot", "Person",
                            "Disposable contact", ["pilot@example.invalid"], ["+1 555 0100"])
                ],
            },
            OTHER_GROUP: {
                "name": "Other contacts",
                "people": [
                    _person("person-x", "Unselected Person", "Unselected", "Person",
                            "Must never enter the store", ["other@example.invalid"], [])
                ],
            },
        }
        self.people = {}
        for group in self.groups.values():
            for person in group["people"]:
                self.people[person["id"]] = person
        self.folders = {
            PILOT_FOLDER: {
                "name": "pilot notes",
                "notes": [_note("note-1", "Pilot note", "Pilot note\nDisposable note body")],
            },
            OTHER_FOLDER: {
                "name": "other notes",
                "notes": [_note("note-x", "Unselected note", "Unselected note\nMust never enter the store")],
            },
        }
        self.scripts: list[str] = []

    def runner(self, script: str):
        self.scripts.append(script)
        if 'Application("Contacts")' in script and "rows.push" in script:
            return self._pull_contacts(script)
        if 'Application("Reminders")' in script and "rows.push" in script:
            return self._pull_tasks(script)
        if 'Application("Notes")' in script and "rows.push" in script:
            return self._pull_notes(script)
        if "Reminder changed remotely" in script:
            return self._push_task(script)
        if "Contact changed remotely" in script:
            return self._push_contact(script)
        if "Note changed remotely" in script:
            return self._push_note(script)
        raise AssertionError(f"Unexpected JXA script: {script[:160]}")

    def _pull_tasks(self, script):
        config = _config(script)
        rows = []
        for list_id in config["lists"]:
            entry = self.lists[list_id]
            for r in entry["reminders"]:
                rows.append({
                    "id": r["id"], "version": r["modified"],
                    "data": {
                        "title": r["name"] or "Reminder", "body": _strip_marker(r["body"]),
                        "status": "completed" if r["completed"] else "todo",
                        "due": r["due"], "source_list_id": list_id, "list": entry["name"],
                    },
                })
        return rows

    def _pull_contacts(self, script):
        config = _config(script)
        vip_ids = set()
        if config.get("vip_group"):
            vip_ids = {p["id"] for p in self.groups.get(config["vip_group"], {}).get("people", [])}
        membership = {}
        for group in self.groups.values():
            for person in group["people"]:
                membership.setdefault(person["id"], []).append(group["name"])
        if "all" in config["lists"]:
            people = list(self.people.values())
        else:
            people = []
            for gid in config["lists"]:
                people.extend(self.groups[gid]["people"])
        rows, seen, index = [], set(), 0
        for person in people:
            if person["id"] in seen:
                continue
            seen.add(person["id"])
            if config.get("start") and index < config["start"]:
                index += 1
                continue
            rows.append({
                "id": person["id"], "version": person["modified"],
                "data": {
                    "title": person["name"] or "Contact", "firstname": person["firstName"],
                    "lastname": person["lastName"], "company": person["organization"],
                    "jobtitle": person["jobTitle"], "body": person["note"],
                    "emails": list(person["emails"]), "phones": list(person["phones"]),
                    "vip": person["id"] in vip_ids,
                    "groups": membership.get(person["id"], []),
                },
            })
            index += 1
            if config.get("page") and len(rows) >= config["page"]:
                break
        return rows

    def _pull_notes(self, script):
        config = _config(script)
        rows = []
        for folder_id in config["lists"]:
            entry = self.folders[folder_id]
            for n in entry["notes"]:
                rows.append({
                    "id": n["id"], "version": n["modified"],
                    "data": {"title": n["name"] or "Note",
                             "body": _strip_marker(n["body"])},
                })
        return rows

    def _push_note(self, script):
        payload = _payload(script)
        data, remote = payload["data"], payload["remote"]
        marker = "uCore record: " + payload["record"]
        item, folder = None, None
        for entry in self.folders.values():
            for n in entry["notes"]:
                if (remote and n["id"] == remote) or (not remote and marker in n["body"]):
                    item, folder = n, entry
        if remote and not item:
            raise RuntimeError("Note missing")
        if item and payload["version"] and item["modified"] != payload["version"]:
            raise RuntimeError("Note changed remotely")
        if not item:
            entry = self.folders.get(payload["target"])
            assert entry, "Folder unavailable"
            item = _note("note-new-" + uuid.uuid4().hex[:8], data["title"],
                         data["title"] + "\n\n" + (data.get("body") or "") + "\n\n" + marker)
            entry["notes"].append(item)
        item["name"] = data["title"]
        item["body"] = (data["title"] + "\n\n" + (data.get("body") or "").strip()
                        + "\n\n" + marker)
        item["modified"] = "2026-12-10T09:00:00Z"
        return {"id": item["id"], "version": item["modified"]}

    def _push_task(self, script):
        payload = _payload(script)
        data, remote = payload["data"], payload["remote"]
        marker = "uCore record: " + payload["record"]
        item = None
        for entry in self.lists.values():
            for r in entry["reminders"]:
                if (remote and r["id"] == remote) or (not remote and marker in r["body"]):
                    item = r
        if remote and not item:
            raise RuntimeError("Remote reminder missing")
        if item and payload["version"] and item["modified"] != payload["version"]:
            raise RuntimeError("Reminder changed remotely")
        if not item:
            entry = self.lists.get(payload["target"])
            assert entry, "List unavailable"
            item = _reminder("rem-new-" + uuid.uuid4().hex[:8], data["title"],
                             (data.get("body") or "") + "\n\n" + marker,
                             due=data.get("due") or "")
            entry["reminders"].append(item)
        item["name"] = data["title"]
        item["body"] = (
            re.sub(r"\n\nuCore record: [a-f0-9]+$", "", data.get("body", ""))
            + "\n\n" + marker
        )
        item["completed"] = data.get("status") == "completed"
        item["due"] = data.get("due") or ""
        item["modified"] = "2026-12-10T09:00:00Z"
        return {"id": item["id"], "version": item["modified"]}

    def _push_contact(self, script):
        payload = _payload(script)
        data, remote = payload["data"], payload["remote"]
        item = self.people.get(remote) if remote else None
        if remote and not item:
            raise RuntimeError("Contact missing")
        if item and payload["version"] and item["modified"] != payload["version"]:
            raise RuntimeError("Contact changed remotely")
        if not item:
            item = _person("person-new-" + uuid.uuid4().hex[:8], data["title"],
                           data["title"], "", data.get("body") or "", [], [])
            self.people[item["id"]] = item
            group = self.groups.get(payload["target"])
            if group:
                group["people"].append(item)
        item["name"] = data["title"]
        item["firstName"] = data["title"]
        item["lastName"] = ""
        item["note"] = data.get("body") or ""
        for value in data.get("emails") or []:
            if value not in item["emails"]:
                item["emails"].append(value)
        for value in data.get("phones") or []:
            if value not in item["phones"]:
                item["phones"].append(value)
        item["modified"] = "2026-12-10T09:00:00Z"
        return {"id": item["id"], "version": item["modified"]}


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    """Apple connection: one Reminders list (both) + one Contacts group (pull-only)."""
    monkeypatch.setattr(
        "app.services.connections.engine.platform.system", lambda: "Darwin"
    )
    native = FakeNativeApps()
    store = CollectionStore(tmp_path / "k04.sqlite3")
    adapter = AppleAdapter(native.runner)
    connection = store.configure(
        "default", "apple",
        {
            "enabled": True,
            "interval": 300,
            "collections": {
                "tasks": {
                    "lists": [PILOT_LIST], "direction": "both", "target": PILOT_LIST,
                },
                "contacts": {"lists": [PILOT_GROUP], "direction": "pull"},
            },
        },
    )
    engine = SyncEngine(store, {"apple": adapter})
    monkeypatch.setattr(engine, "project_feed", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_tasks", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_notes", lambda *a: None)
    return store, native, adapter, connection, engine


def sync(pilot, **kwargs):
    _, _, _, connection, engine = pilot
    return asyncio.run(engine.sync("default", connection["id"], **kwargs))


def test_selected_scope_isolation_and_idempotent_pull(pilot):
    store, native, _, connection, _ = pilot
    result = sync(pilot)
    assert result["state"] == "connected" and result["pulled"] == 2
    titles = {r["data"]["title"] for r in store.records("default")}
    assert titles == {"Pilot reminder", "Pilot Person"}
    remotes = {row["remote"] for row in store.replicas(connection["id"])}
    assert remotes == {"tasks:rem-1", "contacts:person-1"}
    assert not any("Contact changed remotely" in s for s in native.scripts)
    again = sync(pilot)
    assert again["pulled"] == 0 and again["updated"] == 0 and again["pushed"] == 0
    assert len(store.records("default")) == 2
    assert len(native.lists[PILOT_LIST]["reminders"]) == 1
    assert len(native.lists[OTHER_LIST]["reminders"]) == 1


def test_both_round_trip_on_disposable_record_without_duplicate_on_third_sync(pilot):
    store, native, _, _, _ = pilot
    assert sync(pilot)["pulled"] == 2
    task = next(r for r in store.records("default", "tasks"))
    store.save(
        "default", "tasks",
        {**task["data"], "title": "Pilot reminder edited", "status": "completed"},
        task["id"],
    )
    result = sync(pilot)
    assert result["pushed"] == 1 and result["state"] == "connected"
    remote = native.lists[PILOT_LIST]["reminders"][0]
    assert remote["name"] == "Pilot reminder edited" and remote["completed"] is True
    assert f"uCore record: {task['id']}" in remote["body"]
    remote["name"] = "Pilot reminder native edit"
    remote["modified"] = "2026-12-10T10:00:00Z"
    result = sync(pilot)
    assert result["updated"] == 1 and result["pushed"] == 0
    record = store.record("default", task["id"])
    assert record["data"]["title"] == "Pilot reminder native edit"
    result = sync(pilot)
    assert result["pulled"] == 0 and result["pushed"] == 0
    assert len(native.lists[PILOT_LIST]["reminders"]) == 1
    assert len(store.records("default", "tasks")) == 1


def test_competing_edit_produces_reviewable_conflict(pilot):
    store, native, _, connection, engine = pilot
    sync(pilot)
    task = next(r for r in store.records("default", "tasks"))
    store.save(
        "default", "tasks", {**task["data"], "title": "Local competing title"}, task["id"]
    )
    remote = native.lists[PILOT_LIST]["reminders"][0]
    remote["name"] = "Remote competing title"
    remote["modified"] = "2026-12-10T10:00:00Z"
    result = sync(pilot)
    assert result["state"] == "conflict" and result["conflicts"] == 1
    conflicts = store.conflicts("default")
    assert len(conflicts) == 1 and conflicts[0]["remote"] == "tasks:rem-1"
    assert json.loads(conflicts[0]["incoming"])["title"] == "Remote competing title"
    assert store.record("default", task["id"])["data"]["title"] == "Local competing title"
    assert remote["name"] == "Remote competing title"
    resolved = engine.resolve("default", connection["id"], "tasks:rem-1", "remote")
    assert resolved["data"]["title"] == "Remote competing title"
    assert not store.conflicts("default")


def test_missing_mapped_remote_is_an_error_not_a_recreate(pilot):
    store, native, _, connection, _ = pilot
    sync(pilot)
    task = next(r for r in store.records("default", "tasks"))
    store.save(
        "default", "tasks", {**task["data"], "body": "Local edit after native delete"},
        task["id"],
    )
    native.lists[PILOT_LIST]["reminders"] = []
    result = sync(pilot)
    assert result["state"] == "error" and "missing" in result["error"]
    assert native.lists[PILOT_LIST]["reminders"] == []
    replica = store.replica(connection["id"], "tasks:rem-1")
    assert replica is not None and replica["record"] == task["id"]
    kept = store.record("default", task["id"])
    assert kept["data"]["body"] == "Local edit after native delete"
    health = store.connection("default", connection["id"])["health"]
    assert health["state"] == "error" and health["failures"] == 1


def test_cancel_keeps_imported_records_and_disconnect_retains_local_state(pilot, monkeypatch):
    store, _, adapter, connection, _ = pilot
    cid = connection["id"]
    sync(pilot)
    imported = {r["id"] for r in store.records("default")}
    original_pull = adapter.pull

    def cancel_during_pull(_connection, _kind, _scope):
        from app.services import run_control

        run_control.request_cancel(cancel_key(cid))
        return original_pull(_connection, _kind, _scope)

    monkeypatch.setattr(adapter, "pull", cancel_during_pull)
    assert sync(pilot, manual=True) == {"state": "cancelled"}
    assert {r["id"] for r in store.records("default")} == imported
    assert store.replica(cid, "tasks:rem-1") is not None
    monkeypatch.setattr(adapter, "pull", original_pull)

    store.configure("default", "apple", {**connection["config"], "enabled": False}, cid)
    store.health(cid, state="disconnected", error="")
    assert sync(pilot, manual=True) == {"state": "disconnected"}
    assert {r["id"] for r in store.records("default")} == imported
    assert store.replica(cid, "tasks:rem-1")["record"] in imported
    assert store.replica(cid, "contacts:person-1")["record"] in imported
    assert store.pending_exports("default") == []


def test_pull_only_contacts_never_pushes_local_edits(pilot):
    store, native, _, _, _ = pilot
    sync(pilot)
    contact = next(r for r in store.records("default", "contacts"))
    store.save(
        "default", "contacts",
        {**contact["data"], "body": "Local-only edit", "emails": ["new@example.invalid"]},
        contact["id"],
    )
    result = sync(pilot)
    assert result["pushed"] == 0
    remote = native.people["person-1"]
    assert remote["note"] == "Disposable contact"
    assert remote["emails"] == ["pilot@example.invalid"]
    assert not any("Contact changed remotely" in s for s in native.scripts)
    assert store.record("default", contact["id"])["data"]["body"] == "Local-only edit"


def test_tasks_projection_uses_existing_uflow_markdown(tmp_path, monkeypatch):
    monkeypatch.setenv("UFLOW_TASKS_DIR", str(tmp_path / "flow"))
    monkeypatch.setattr(
        "app.services.connections.engine.platform.system", lambda: "Darwin"
    )
    native = FakeNativeApps()
    store = CollectionStore(tmp_path / "k04.sqlite3")
    connection = store.configure(
        "default", "apple",
        {
            "enabled": True,
            "collections": {
                "tasks": {
                    "lists": [PILOT_LIST], "direction": "both", "target": PILOT_LIST,
                }
            },
        },
    )
    engine = SyncEngine(store, {"apple": AppleAdapter(native.runner)})
    monkeypatch.setattr(engine, "project_feed", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_tasks", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_notes", lambda *a: None)
    result = asyncio.run(engine.sync("default", connection["id"]))
    assert result["pulled"] == 1
    files = list((tmp_path / "flow").glob("*/*.md"))
    assert len(files) == 1
    assert "Pilot reminder" in files[0].read_text(encoding="utf-8")
    assert asyncio.run(engine.sync("default", connection["id"]))["pulled"] == 0
    assert len(list((tmp_path / "flow").glob("*/*.md"))) == 1


def test_vanished_unedited_remote_stays_quiet(pilot):
    """An unedited record whose remote vanished is not an error and not recreated."""
    store, native, _, connection, _ = pilot
    sync(pilot)
    native.lists[PILOT_LIST]["reminders"] = []
    result = sync(pilot)
    assert result["state"] == "connected" and result["pushed"] == 0
    assert native.lists[PILOT_LIST]["reminders"] == []
    task = next(r for r in store.records("default", "tasks"))
    assert task["data"]["title"] == "Pilot reminder"
    assert store.replica(connection["id"], "tasks:rem-1") is not None


@pytest.fixture
def notes_pilot(tmp_path, monkeypatch):
    """Apple connection scoped to one Notes folder (both) + the pilot Contacts group."""
    monkeypatch.setenv("UFLOW_TASKS_DIR", str(tmp_path / "flow"))
    monkeypatch.setattr(
        "app.services.connections.engine.platform.system", lambda: "Darwin"
    )
    native = FakeNativeApps()
    store = CollectionStore(tmp_path / "k05-notes.sqlite3")
    adapter = AppleAdapter(native.runner)
    connection = store.configure(
        "default", "apple",
        {
            "enabled": True,
            "interval": 300,
            "collections": {
                "notes": {
                    "lists": [PILOT_FOLDER], "direction": "both", "target": PILOT_FOLDER,
                },
                "contacts": {"lists": [PILOT_GROUP], "direction": "pull"},
            },
        },
    )
    engine = SyncEngine(store, {"apple": adapter})
    monkeypatch.setattr(engine, "project_feed", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_tasks", lambda *a: None)
    monkeypatch.setattr(engine, "refresh_notes", lambda *a: None)
    return store, native, adapter, connection, engine


def sync_notes(notes_pilot, **kwargs):
    _, _, _, connection, engine = notes_pilot
    return asyncio.run(engine.sync("default", connection["id"], **kwargs))


def test_vanished_unedited_contact_stays_quiet_and_is_retained(pilot):
    """K05 subtask 2: a pull-only contact whose remote vanished is retained, never recreated."""
    store, native, _, connection, _ = pilot
    assert sync(pilot)["state"] == "connected"
    contact = next(r for r in store.records("default", "contacts"))
    assert store.replica(connection["id"], "contacts:person-1") is not None
    native.people.pop("person-1")
    native.groups[PILOT_GROUP]["people"] = []
    result = sync(pilot)
    assert result["state"] == "connected" and result["pushed"] == 0
    assert "person-1" not in native.people
    kept = store.record("default", contact["id"])
    assert kept is not None and kept["data"]["title"] == "Pilot Person"
    assert store.replica(connection["id"], "contacts:person-1")["record"] == contact["id"]


def test_vanished_note_retained_quiet_unedited_and_fails_closed_when_edited(notes_pilot):
    """K05 subtask 2: notes follow the same rule — quiet when unedited, fail-closed when edited."""
    store, native, _, connection, _ = notes_pilot
    assert sync_notes(notes_pilot)["state"] == "connected"
    note = next(r for r in store.records("default", "notes"))
    assert note["data"]["body"] == "Disposable note body"
    assert store.replica(connection["id"], "notes:note-1")["record"] == note["id"]
    # Unedited vanished remote: quiet, record + replica retained, nothing recreated.
    native.folders[PILOT_FOLDER]["notes"] = []
    result = sync_notes(notes_pilot)
    assert result["state"] == "connected" and result["pushed"] == 0
    assert native.folders[PILOT_FOLDER]["notes"] == []
    assert store.record("default", note["id"])["data"]["title"] == "Pilot note"
    assert store.replica(connection["id"], "notes:note-1") is not None
    # Edited `both` record with the remote gone: fail closed, edit kept for review.
    store.save("default", "notes",
               {**note["data"], "body": "Local edit after native delete"}, note["id"])
    result = sync_notes(notes_pilot)
    assert result["state"] == "error" and "missing" in result["error"]
    assert native.folders[PILOT_FOLDER]["notes"] == []
    assert store.record("default", note["id"])["data"]["body"] == "Local edit after native delete"
    assert store.replica(connection["id"], "notes:note-1")["record"] == note["id"]
