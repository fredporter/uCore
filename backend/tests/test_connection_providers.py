from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import pytest

from app.services.connections.apple import AppleAdapter
from app.services.connections.google_auth import _PENDING, finish, start
from app.services.connections.providers import GoogleAdapter


def test_apple_uses_declared_calendar_dictionary_and_bounded_runner():
    scripts = []

    def runner(script):
        scripts.append(script)
        return []

    adapter = AppleAdapter(runner)
    adapter.discover({"config": {"collections": {"calendar": {}}}})
    adapter.pull({}, "calendar", {"lists": ["cal-1"]})
    assert "calendarIdentifier()" in scripts[0]
    assert "stampDate()" in scripts[1]
    assert "1000" in scripts[1]


def test_apple_rejects_lossy_multi_colour_mail_write():
    adapter = AppleAdapter(lambda _: pytest.fail("No native execution expected"))
    with pytest.raises(ValueError, match="one colour"):
        adapter.push(
            {},
            "mail",
            {"target": "inbox"},
            {"id": "a" * 32, "data": {"flags": ["red", "blue"]}},
            {"remote": "mail:1", "version": ""},
        )


def test_apple_read_strips_own_sync_marker_without_exposing_it_as_content():
    adapter = AppleAdapter(
        lambda _: [
            {
                "id": "1",
                "data": {"title": "Note", "body": "Note\nBody\n\nuCore record: " + "a" * 32},
            }
        ]
    )
    assert adapter.pull({}, "notes", {"lists": ["folder"]})[0]["data"]["body"] == "Body"


def test_google_mail_maps_colour_labels_without_removing_other_labels(monkeypatch):
    adapter = GoogleAdapter()
    requests = []

    def api(connection, url, **kwargs):
        requests.append((url, kwargs))
        return {"id": "message", "historyId": "new"}

    monkeypatch.setattr(adapter, "api", api)
    adapter.push(
        {},
        "mail",
        {"target": "INBOX", "flag_labels": {"red": "Label_1", "blue": "Label_2", "grey": ""}},
        {
            "id": "a" * 32,
            "data": {"title": "Message", "flags": ["blue"], "starred": True, "read": False},
        },
        {"remote": "mail:message", "version": "old"},
    )
    payload = requests[0][1]["data"]
    assert set(payload["addLabelIds"]) == {"Label_2", "STARRED", "UNREAD"}
    assert payload["removeLabelIds"] == ["Label_1"]
    assert "INBOX" not in payload["removeLabelIds"]


def test_google_task_reuses_marked_creation_after_lost_ack(monkeypatch):
    adapter = GoogleAdapter()
    monkeypatch.setattr(
        adapter,
        "pages",
        lambda *a: [{"id": "existing", "etag": "e", "notes": "uCore record: " + "a" * 32}],
    )
    requests = []

    def api(connection, url, **kw):
        requests.append((url, kw))
        return {"id": "existing", "etag": "new"}

    monkeypatch.setattr(adapter, "api", api)
    result = adapter.push(
        {},
        "tasks",
        {"target": "list"},
        {"id": "a" * 32, "data": {"title": "Task", "body": "Note", "status": "completed"}},
        None,
    )
    assert requests[0][1]["method"] == "PATCH"
    assert requests[0][1]["version"] == "e"
    assert result["id"] == "list/existing"


def test_google_sign_in_state_pkce_and_scope_choice(monkeypatch):
    import app.services.connections.google_auth as auth

    monkeypatch.setattr(auth, "require_direct_google", lambda profile: None)
    monkeypatch.setattr(auth, "AESGCM", object())
    monkeypatch.setattr(auth, "client", lambda: {"client_id": "configured", "client_secret": ""})
    connection = {"id": "c", "profile": "alice", "config": {"collections": {"tasks": {}}}}
    url = start(connection, "http://127.0.0.1:8484/api/connections/google/callback")
    query = parse_qs(urlparse(url).query)
    assert query["code_challenge_method"] == ["S256"]
    assert "tasks" in query["scope"][0]
    assert "contacts" not in query["scope"][0]
    state = query["state"][0]
    assert _PENDING[state]["connection"]["profile"] == "alice"
    with pytest.raises(ValueError):
        finish("unknown", "code")
    _PENDING[state]["expires"] = 0
    with pytest.raises(ValueError, match="expired"):
        finish(state, "code")
    assert state not in _PENDING


def test_native_workflow_status_remains_local_detail():
    adapter = GoogleAdapter()
    assert adapter.representation(
        "tasks", {"title": "Task", "status": "blocked", "flags": ["blue"]}
    ) == {"title": "Task", "status": "todo"}
    assert json.loads(json.dumps({"flags": ["blue"]}))["flags"] == ["blue"]


def test_capabilities_do_not_claim_readiness_or_mail_creation():
    from app.services.connections.providers import provider_capabilities
    google = provider_capabilities("google", host_platform="Linux")
    assert google["adapter_available"] is True
    assert google["qualified"] is False
    assert google["readiness"] == "requires_connection_and_permissions"
    assert google["collections"]["mail"]["create"] is False
    assert google["collections"]["mail"]["update"] is True
    assert all(not item["delete"] for item in google["collections"].values())
    apple = provider_capabilities("apple", host_platform="Linux")
    assert not apple["adapter_available"]
    assert all(not item["read"] and not item["update"] for item in apple["collections"].values())
    assert provider_capabilities("linux", host_platform="Linux")["collections"] == {}


def test_capability_matrix_matches_adapter_declarations():
    """The record must not drift from the write maps the adapters actually export."""
    from app.services.connections.apple import AppleAdapter
    from app.services.connections.capabilities import COLLECTIONS, WRITABLE
    from app.services.connections.providers import GoogleAdapter

    for provider, adapter in (("google", GoogleAdapter), ("apple", AppleAdapter)):
        assert adapter.writable == WRITABLE[provider]
        supported = {
            kind for kind, entry in COLLECTIONS[provider].items() if entry["supported"]
        }
        assert set(adapter.writable) == supported
        for kind, entry in COLLECTIONS[provider].items():
            if entry["supported"]:
                assert WRITABLE[provider][kind] == frozenset(entry["writable_fields"])
                assert entry["writable_fields"]
            else:
                assert kind not in WRITABLE[provider]


def test_every_collection_records_identity_operations_and_a_limitation():
    from app.services.connections.capabilities import COLLECTIONS, OPERATIONS, PROVIDERS

    assert set(COLLECTIONS) == set(PROVIDERS)
    for provider, collections in COLLECTIONS.items():
        assert collections
        for kind, entry in collections.items():
            assert entry["native_identity"], (provider, kind)
            assert set(entry["operations"]) == set(OPERATIONS), (provider, kind)
            assert entry["limitations"], (provider, kind)
            for name in ("create", "update", "delete"):
                if entry["operations"][name]:
                    assert entry["writable_fields"], (provider, kind, name)


def test_google_notes_is_recorded_as_unsupported_rather_than_hidden():
    from app.services.connections.capabilities import provider_capabilities

    notes = provider_capabilities("google", host_platform="Darwin")["collections"]["notes"]
    assert notes["supported"] is False
    assert notes["available"] is False
    assert notes["state"] == "unsupported"
    assert notes["read_only"] is False
    assert notes["writable_fields"] == []
    assert not any(notes[name] for name in ("discover", "read", "create", "update", "delete"))
    assert "Snackbar file handoff" in notes["limitations"]


def test_recorded_preconditions_match_the_adapter_push_guards():
    """Every refusal an adapter makes before a write is recorded, not discovered later."""
    from app.services.connections.capabilities import COLLECTIONS

    apple, google = COLLECTIONS["apple"], COLLECTIONS["google"]
    assert "explicit Contacts group" in " ".join(apple["contacts"]["preconditions"])
    assert "plain notes" in " ".join(apple["notes"]["preconditions"])
    apple_mail = " ".join(apple["mail"]["preconditions"])
    assert "one colour flag" in apple_mail
    assert "new message is never created" in apple_mail
    assert "not mailbox-unique" in apple["mail"]["native_identity"]
    assert "Start and end are required" in " ".join(apple["calendar"]["preconditions"])
    assert "Start and end are required" in " ".join(google["calendar"]["preconditions"])
    assert "new message is never created" in " ".join(google["mail"]["preconditions"])
    assert "200 messages" in google["mail"]["limitations"]
    assert "Inbox only" in apple["mail"]["limitations"]


def test_platform_availability_is_recorded_per_collection():
    from app.services.connections.capabilities import provider_capabilities

    linux = provider_capabilities("apple", host_platform="Linux")
    assert linux["adapter_available"] is False
    assert linux["readiness"] == "unsupported_platform"
    assert linux["requires"] == "macos_automation_permission"
    for item in linux["collections"].values():
        assert item["available"] is False
        assert item["state"] == "unavailable"
        assert item["writable_fields"] == []
        assert not any(
            item[name] for name in ("discover", "read", "create", "update", "delete")
        )

    darwin = provider_capabilities("apple", host_platform="Darwin")
    assert darwin["readiness"] == "requires_connection_and_permissions"
    assert darwin["collections"]["mail"]["create"] is False
    assert darwin["collections"]["mail"]["update"] is True
    assert darwin["account_identity"] == "host_local_account_not_recorded"
    assert provider_capabilities("google", host_platform="Windows")["adapter_available"] is True
    unknown = provider_capabilities("linux", host_platform="Linux")
    assert unknown["readiness"] == "unsupported_provider"
    assert unknown["account_identity"] == ""


def test_read_only_is_derived_from_declared_writes():
    from app.services.connections.capabilities import (
        COLLECTIONS,
        _collection,
        provider_capabilities,
    )

    mail = provider_capabilities("google", host_platform="Darwin")["collections"]["mail"]
    assert mail["state"] == "read-write"
    assert mail["read_only"] is False

    read_only_entry = {
        **COLLECTIONS["google"]["mail"],
        "operations": {
            "discover": True,
            "read": True,
            "create": False,
            "update": False,
            "delete": False,
        },
    }
    derived = _collection(read_only_entry, available=True)
    assert derived["read_only"] is True
    assert derived["state"] == "read-only"
    assert derived["read"] is True
    assert derived["create"] is False


def test_account_selection_is_recorded_as_explicit():
    from app.services.connections.capabilities import ACCOUNT_SELECTION, render_matrix

    assert ACCOUNT_SELECTION["policy"] == "explicit"
    assert "No account is selected automatically" in ACCOUNT_SELECTION["statement"]
    assert "display label" in ACCOUNT_SELECTION["caveat"]
    assert "Account selection: `explicit`." in render_matrix()


def test_recorded_capability_document_matches_the_contract():
    import importlib.util
    from pathlib import Path

    module_path = (
        Path(__file__).resolve().parents[2] / "scripts" / "check_connection_capability_matrix.py"
    )
    spec = importlib.util.spec_from_file_location(
        "check_connection_capability_matrix", module_path
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.check() == 0


@pytest.mark.parametrize("operation", ["callback", "refresh"])
def test_disconnect_during_token_exchange_cannot_restore_credentials(monkeypatch, operation):
    from app.services.connections import google_auth as auth

    connection = {"id": "race", "profile": "alice", "config": {"collections": {"tasks": {}}}}
    key = auth.secret_key(connection)
    credentials = {key: json.dumps({"refresh_token": "old", "scope": auth.SCOPES["tasks"]})}

    class Store:
        get = credentials.get
        set = credentials.__setitem__
        def delete(self, name):
            credentials.pop(name, None)
        def save(self):
            pass

    def exchange(url, **kwargs):
        if url.endswith("/token"):
            auth.disconnect_credentials(connection)
            return {"access_token": "new", "refresh_token": "new", "scope": auth.SCOPES["tasks"]}
        return {"email": "fixture@example.invalid"}

    monkeypatch.setattr(auth, "require_direct_google", lambda profile: None)
    monkeypatch.setattr(auth, "AESGCM", object())
    monkeypatch.setattr(auth, "get_store", Store)
    monkeypatch.setattr(auth, "client", lambda: {"client_id": "fixture"})
    monkeypatch.setattr(auth, "request_json", exchange)
    if operation == "callback":
        url = auth.start(connection, "http://127.0.0.1:8484/api/connections/google/callback")
        state = parse_qs(urlparse(url).query)["state"][0]
        with pytest.raises(ValueError, match="cancelled"):
            auth.finish(state, "fixture")
    else:
        with pytest.raises(RuntimeError, match="credentials changed"):
            auth.access_token(connection)
    assert key not in credentials


def test_revoked_role_cancels_pending_google_callback_before_exchange(monkeypatch):
    from types import SimpleNamespace

    from app.services import identity
    from app.services.connections import google_auth as auth

    profile = SimpleNamespace(id="alice", role="sorcerer")
    monkeypatch.setattr(identity, "load_identity", lambda: SimpleNamespace(profiles=[profile]))
    monkeypatch.setattr(auth, "_PENDING", {})
    monkeypatch.setattr(auth, "AESGCM", object())
    monkeypatch.setattr(auth, "client", lambda: {"client_id": "fixture"})
    connection = {"id": "c", "profile": "alice", "config": {"collections": {"tasks": {}}}}
    url = auth.start(connection, "http://127.0.0.1:8484/api/connections/google/callback")
    state = parse_qs(urlparse(url).query)["state"][0]
    profile.role = "knight"

    def forbidden(*args, **kwargs):
        raise AssertionError("Revoked role reached Google")

    monkeypatch.setattr(auth, "request_json", forbidden)
    with pytest.raises(PermissionError):
        auth.finish(state, "fixture")
    with pytest.raises(PermissionError):
        auth.access_token(connection)
