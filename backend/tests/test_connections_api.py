from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from aiohttp import web

from app.api import connections_api as api
from app.services.connections.store import CollectionStore


def request(method="GET", body=None, headers=None, connection=None):
    async def read():
        return body or {}

    return SimpleNamespace(
        method=method,
        headers=headers or {},
        json=read,
        body_exists=body is not None,
        query={},
        match_info={"connection": connection, "action": "sync"},
    )


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(api.platform, "system", lambda: "Darwin")
    result = CollectionStore(tmp_path / "connections.sqlite3")
    monkeypatch.setattr(api, "CollectionStore", lambda: result)
    monkeypatch.setattr(
        api, "get_full_identity", lambda: {"authenticated": True, "active_profile_id": "alice"}
    )
    monkeypatch.setattr(api.SyncEngine, "refresh_tasks", lambda *a: None)
    monkeypatch.setattr(api.SyncEngine, "refresh_notes", lambda *a: None)
    return result


@pytest.mark.asyncio
async def test_api_cannot_select_another_profile(store):
    other = store.configure("bob", "apple", {"collections": {}})
    store.save("bob", "contacts", {"title": "Private"})
    response = await api.state(request(headers={"X-Udos-Profile": "bob"}))
    assert json.loads(response.text)["connections"] == []
    with pytest.raises(web.HTTPNotFound):
        await api.action(request("POST", {}, connection=other["id"]))
    assert json.loads((await api.records(request())).text)["records"] == []


@pytest.mark.asyncio
async def test_origin_and_auth_are_checked(store, monkeypatch):
    with pytest.raises(web.HTTPForbidden):
        await api.configure(request("POST", {}, headers={"Origin": "https://untrusted.example"}))
    monkeypatch.setattr(api, "get_full_identity", lambda: {"authenticated": False})
    with pytest.raises(web.HTTPUnauthorized):
        await api.state(request())


@pytest.mark.asyncio
async def test_creation_starts_disabled_without_native_access(store):
    response = await api.configure(
        request(
            "POST", {"provider": "apple", "config": {"collections": {"contacts": {"lists": []}}}}
        )
    )
    result = json.loads(response.text)
    assert result["config"]["enabled"] is False
    assert await api.SyncEngine(store).sync("alice", result["id"]) == {"state": "disabled"}


@pytest.mark.asyncio
async def test_setup_draft_resume_and_finish_are_profile_owned(store, tmp_path, monkeypatch):
    import app.services.identity as identity
    from app.identity.story_store import IdentityStoryStore

    monkeypatch.setenv("UDOS_IDENTITY_DATA_FILE", str(tmp_path / "stories.json"))
    updates = []
    monkeypatch.setattr(
        identity, "update_profile", lambda owner, **data: updates.append((owner, data))
    )
    body = {
        "display_name": "Alice",
        "step": 3,
        "answers": {
            "city": "Perth",
            "host_timezone": "Australia/Perth",
            "theme_mode": "light",
            "font_size": "18",
        },
    }
    await api.setup(request("POST", body))
    draft = store.setup("alice")
    stories = IdentityStoryStore(profile_id="alice")
    assert stories.get_story(draft["story_id"])["responses"]["font_size"] == "18"
    assert stories.get_variables() == {}
    assert updates == []
    assert IdentityStoryStore(profile_id="bob").get_story(draft["story_id"]) is None
    await api.setup(request("POST", {**body, "completed": True, "step": 6}))
    assert updates == [("alice", {"name": "Alice"})]
    assert stories.get_variables()["timezone_source"] == "host"
    assert "theme_mode" not in stories.get_variables()
    assert store.setup("alice")["completed"] is True
    from app.services import settings_manager

    saved_settings = []
    class Settings:
        def update_scope(self, scope, values, **kwargs):
            saved_settings.append((scope, values, kwargs))

    monkeypatch.setattr(settings_manager, "get_settings_manager", Settings)
    await api.setup(request("POST", {
        "save_profile": True,
        "display_name": "New username",
        "answers": {"email": "alice@example.invalid"},
    }))
    saved = store.setup("alice")
    assert (saved["completed"], saved["step"], saved["story_id"]) == (True, 6, draft["story_id"])
    assert stories.get_story(draft["story_id"])["responses"]["city"] == "Perth"
    assert updates[-1] == ("alice", {"name": "New username"})
    assert saved_settings == [("user", {"email": "alice@example.invalid", "displayName": "New username"}, {"profile_id": "alice"})]
    assert stories.get_variables()["display_name"] == "New username"
    assert stories.get_variables()["email"] == "alice@example.invalid"
    response = await api.setup(request("POST", {"save_profile": True, "display_name": "  "}))
    assert json.loads(response.text)["display_name"] == "user-alice"
    assert stories.get_variables()["email"] == "alice@example.invalid"



@pytest.mark.asyncio
async def test_setup_rejects_invalid_draft_without_writes(store):
    for body in [
        {"step": "bad"},
        {"answers": {"host_timezone": "not/a-zone"}},
        {"answers": {"font_size": "90"}},
        {"self_contact": "someone-else"},
    ]:
        with pytest.raises(web.HTTPBadRequest):
            await api.setup(request("POST", body))
    assert store.setup("alice") == {"completed": False, "display_name": ""}


@pytest.mark.asyncio
async def test_oauth_settings_never_returns_credentials(store, monkeypatch):
    from app.services.connections import google_auth as auth
    monkeypatch.setattr(api, "require_direct_google", lambda profile, **kwargs: None)

    secrets = {}
    vault = SimpleNamespace(
        get=lambda key: secrets.get(key),
        set=lambda key, value: secrets.update({key: value}),
        save=lambda: None,
    )
    monkeypatch.setattr(auth, "get_store", lambda: vault)
    monkeypatch.setattr(auth, "AESGCM", object())
    for key in [
        "GOOGLE_CLIENT_ID",
        "GOOGLE_OAUTH_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "GOOGLE_OAUTH_CLIENT_SECRET",
    ]:
        monkeypatch.delenv(key, raising=False)
    body = {"client_id": "example.apps.googleusercontent.com", "client_secret": "private-value"}
    response = await api.oauth_settings(request("POST", body))
    gmail_body = {"client_id": "gmail.apps.googleusercontent.com", "client_secret": "gmail-private"}
    gmail_request = request("POST", gmail_body)
    gmail_request.query["purpose"] = "gmail"
    gmail_response = await api.oauth_settings(gmail_request)
    assert json.loads(gmail_response.text)["configured"]
    assert gmail_body["client_secret"] not in gmail_response.text
    assert auth.client("gmail") == gmail_body
    assert auth.client() == body
    result = json.loads(response.text)
    assert result["configured"] and result["client_secret_present"]
    assert body["client_id"] not in response.text
    assert body["client_secret"] not in response.text
    await api.oauth_settings(request("POST", {**body, "client_secret": ""}))
    assert secrets["GOOGLE_OAUTH_CLIENT_SECRET"] == "private-value"
    with pytest.raises(web.HTTPBadRequest):
        await api.oauth_settings(
            request("POST", {**body, "client_id": "different.apps.googleusercontent.com"})
        )
    monkeypatch.setattr(auth, "AESGCM", None)
    with pytest.raises(web.HTTPBadRequest):
        await api.oauth_settings(request("POST", body))
    with pytest.raises(web.HTTPForbidden):
        await api.oauth_settings(
            request("POST", body, headers={"Origin": "https://elsewhere.example"})
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["discover", "preview", "sync", "link"])
async def test_unavailable_host_rejects_effects_before_adapter_dispatch(store, monkeypatch, command):
    connection = store.configure("alice", "apple", {"collections": {}})
    monkeypatch.setattr(api.platform, "system", lambda: "Linux")
    def forbidden(*args, **kwargs):
        raise AssertionError("Unavailable adapter was instantiated")
    monkeypatch.setattr(api, "SyncEngine", forbidden)
    req = request("POST", {}, connection=connection["id"])
    req.match_info["action"] = command
    with pytest.raises(web.HTTPBadRequest) as rejected:
        await api.action(req)
    assert "unavailable" in rejected.value.text


@pytest.mark.asyncio
async def test_google_notes_scope_is_rejected_instead_of_stored(store):
    with pytest.raises(web.HTTPBadRequest) as rejected:
        await api.configure(
            request("POST", {"provider": "google", "config": {"collections": {"notes": {}}}})
        )
    assert "handoff" in rejected.value.text
    assert store.connections("alice") == []
    accepted = await api.configure(
        request("POST", {"provider": "apple", "config": {"collections": {"notes": {}}}})
    )
    assert "notes" in json.loads(accepted.text)["config"]["collections"]


@pytest.mark.asyncio
async def test_state_records_account_identity_and_native_identity(store):
    data = json.loads((await api.state(request())).text)
    google = data["providers"]["google"]["capabilities"]
    apple = data["providers"]["apple"]["capabilities"]
    assert google["account_identity"] == "oauth_profile_email_and_subject"
    assert apple["account_identity"] == "host_local_account_not_recorded"
    assert data["providers"]["apple"]["available"] is True  # store fixture pins Darwin
    assert data["providers"]["google"]["available"] is True
    assert google["collections"]["notes"]["state"] == "unsupported"
    assert google["collections"]["mail"]["create"] is False
    assert apple["collections"]["mail"]["native_identity"].endswith("(not mailbox-unique)")
    assert apple["collections"]["contacts"]["preconditions"]


@pytest.mark.asyncio
async def test_state_reports_apple_unavailable_off_macos(store, monkeypatch):
    monkeypatch.setattr(api.platform, "system", lambda: "Linux")
    data = json.loads((await api.state(request())).text)
    assert data["providers"]["apple"]["available"] is False
    assert data["providers"]["google"]["available"] is True
    states = {
        item["state"] for item in data["providers"]["apple"]["capabilities"]["collections"].values()
    }
    assert states == {"unavailable"}


@pytest.mark.asyncio
async def test_account_snapshots_isolate_overlapping_ids_and_combined_record_fields(store):
    a = store.configure("alice", "google", {"collections": {}})
    b = store.configure("alice", "google", {"collections": {}})
    other = store.configure("bob", "google", {"collections": {}})
    shared = store.save("alice", "contacts", {"title": "Combined name", "body": "Local-only detail"})
    separate = store.save("alice", "contacts", {"title": "Other local record"})
    store.acknowledge(a["id"], "contacts:shared-native-id", shared["id"], {"title": "Account A"})
    store.acknowledge(b["id"], "contacts:shared-native-id", separate["id"], {"title": "Account B"})
    store.acknowledge(b["id"], "contacts:second-id", shared["id"], {"title": "Account B linked copy"})
    req = request()
    req.query["account"] = a["id"]
    records = json.loads((await api.records(req)).text)["records"]
    assert [(row["id"], row["data"]) for row in records] == [
        ("contacts:shared-native-id", {"title": "Account A"})
    ]
    req.query["account"] = b["id"]
    records = json.loads((await api.records(req)).text)["records"]
    assert {row["data"]["title"] for row in records} == {"Account B", "Account B linked copy"}
    req.query["account"] = other["id"]
    with pytest.raises(web.HTTPNotFound):
        await api.records(req)


@pytest.mark.asyncio
async def test_records_reject_an_account_from_another_provider(store):
    google = store.configure("alice", "google", {"collections": {}})
    apple = store.configure("alice", "apple", {"collections": {}})
    req = request()
    req.query["account"] = google["id"]
    req.query["provider"] = "google"
    assert json.loads((await api.records(req)).text)["records"] == []
    req.query["account"] = apple["id"]
    with pytest.raises(web.HTTPNotFound):
        await api.records(req)
    # The provider guard is additive: omitting it keeps the existing account behaviour.
    del req.query["provider"]
    assert json.loads((await api.records(req)).text)["records"] == []


@pytest.mark.asyncio
async def test_knight_cannot_dispatch_google_actions(store, monkeypatch):
    from app.services import identity
    monkeypatch.setattr(identity, "load_identity", lambda: SimpleNamespace(
        profiles=[SimpleNamespace(id="alice", role="knight")]
    ))
    connection = store.configure("alice", "google", {"collections": {}})
    for command in ("authorize", "discover", "preview", "link", "sync"):
        req = request("POST", {}, connection=connection["id"])
        req.match_info["action"] = command
        with pytest.raises(web.HTTPForbidden):
            await api.action(req)


@pytest.mark.asyncio
async def test_cancel_is_a_conflict_when_no_sync_is_running(store):
    connection = store.configure("alice", "apple", {"collections": {}})
    req = request("POST", {}, connection=connection["id"])
    req.match_info["action"] = "cancel"
    with pytest.raises(web.HTTPConflict):
        await api.action(req)
    store.health(connection["id"], state="connected")
    with pytest.raises(web.HTTPConflict):
        await api.action(req)


@pytest.mark.asyncio
async def test_cancel_reaches_a_running_connection_before_the_adapter_gate(store, monkeypatch):
    from app.services import run_control
    from app.services.connections.engine import cancel_key

    connection = store.configure("alice", "apple", {"collections": {}})
    store.health(connection["id"], state="running")
    monkeypatch.setattr(api.platform, "system", lambda: "Linux")

    def forbidden(*args, **kwargs):
        raise AssertionError("A stop must not construct an adapter or an engine")

    monkeypatch.setattr(api, "SyncEngine", forbidden)
    req = request("POST", {}, connection=connection["id"])
    req.match_info["action"] = "cancel"
    try:
        response = await api.action(req)
        assert response.status == 202
        assert json.loads(response.text) == {"state": "cancelling"}
        assert run_control.is_cancelled(cancel_key(connection["id"]))
    finally:
        run_control.clear(cancel_key(connection["id"]))


@pytest.mark.asyncio
async def test_knight_cannot_cancel_a_google_sync(store, monkeypatch):
    from app.services import identity
    from app.services.connections.engine import cancel_key

    monkeypatch.setattr(identity, "load_identity", lambda: SimpleNamespace(
        profiles=[SimpleNamespace(id="alice", role="knight")]
    ))
    connection = store.configure("alice", "google", {"collections": {}})
    store.health(connection["id"], state="running")
    req = request("POST", {}, connection=connection["id"])
    req.match_info["action"] = "cancel"
    from app.services import run_control

    try:
        with pytest.raises(web.HTTPForbidden):
            await api.action(req)
        assert not run_control.is_cancelled(cancel_key(connection["id"]))
    finally:
        run_control.clear(cancel_key(connection["id"]))


@pytest.mark.asyncio
async def test_cancel_cannot_reach_another_profiles_connection(store):
    other = store.configure("bob", "apple", {"collections": {}})
    store.health(other["id"], state="running")
    req = request("POST", {}, connection=other["id"])
    req.match_info["action"] = "cancel"
    with pytest.raises(web.HTTPNotFound):
        await api.action(req)


@pytest.mark.asyncio
async def test_state_reports_local_plans_without_building_an_engine(store, monkeypatch):
    connection = store.configure("alice", "google", {
        "collections": {"contacts": {"lists": ["people/me"], "direction": "both", "target": "people/me"}},
    })
    record = store.save("alice", "contacts", {"title": "Shared", "destinations": [connection["id"]]})

    def forbidden(*args, **kwargs):
        raise AssertionError("Reporting a plan must not construct an adapter")

    monkeypatch.setattr(api, "SyncEngine", forbidden)
    data = json.loads((await api.state(request())).text)
    assert data["plans"][connection["id"]] == {
        "contacts": {
            "direction": "both",
            "lists": ["people/me"],
            "selection": "all",
            "records_selected": 0,
            "linked": 0,
            "outbound": 1,
        }
    }
    assert data["connections"][0]["id"] == connection["id"]
    assert store.record("alice", record["id"])["data"]["title"] == "Shared"


@pytest.mark.asyncio
async def test_disconnect_drops_access_and_keeps_records_links_and_exports(store, monkeypatch):
    connection = store.configure("alice", "google", {
        "enabled": True,
        "collections": {"contacts": {"lists": ["people/me"], "direction": "both", "target": "people/me"}},
    })
    cid = connection["id"]
    kept = store.save("alice", "contacts", {"title": "Kept", "body": "Local only"})
    store.acknowledge(cid, "contacts:remote-1", kept["id"], {"title": "Kept"})
    pending = store.save("alice", "contacts", {"title": "Pending", "destinations": [cid]})
    store.begin_export(cid, pending["id"], "contacts")
    revoked, dropped = [], []
    monkeypatch.setattr(api.drone, "revoke_connection", lambda *_a: revoked.append(cid))
    monkeypatch.setattr(
        api, "disconnect_credentials", lambda connection: dropped.append(connection["id"])
    )
    req = request("POST", {}, connection=cid)
    req.match_info["action"] = "disconnect"
    assert json.loads((await api.action(req)).text) == {"state": "disconnected"}
    assert revoked == [cid] and dropped == [cid]
    saved = store.connection("alice", cid)
    assert saved["config"]["enabled"] is False
    assert saved["health"]["state"] == "disconnected"
    # Disconnect removes access and credentials, never the local collection.
    assert store.record("alice", kept["id"])["data"]["title"] == "Kept"
    assert store.replica(cid, "contacts:remote-1")["record"] == kept["id"]
    assert [row["record"] for row in store.pending_exports("alice")] == [pending["id"]]
