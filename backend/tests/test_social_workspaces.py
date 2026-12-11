from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web

from app.api import wrangler_api as api

ACCOUNT = "a" * 32


def request(app, body=None, *, name="studio", action="", origin="http://localhost:8484"):
    async def read():
        return body or {}

    return SimpleNamespace(
        app=app,
        host="localhost:8484",
        remote="127.0.0.1",
        headers={"Origin": origin},
        content_type="application/json",
        json=read,
        match_info={"name": name, "action": action},
    )


@pytest.fixture
def workspace_app(tmp_path, monkeypatch):
    monkeypatch.setattr(api.settings, "udos_home", tmp_path)
    monkeypatch.setattr(api.settings, "shared_vault_root", tmp_path / "Shared")
    monkeypatch.setattr(api.settings, "vault_root", tmp_path / "Vault")
    secrets = {}
    monkeypatch.setattr(api, "get_store", lambda: SimpleNamespace(
        get=lambda name, **_: secrets.get(name),
        set=lambda name, value, **_: secrets.update({name: value}),
        delete=lambda name, **_: secrets.pop(name, None) is not None,
        save=lambda: None,
    ))

    async def invoke(name, command, profile=""):
        if command[0] == "workspace:init":
            directory = api._root() / name
            directory.mkdir(parents=True)
            (directory / "wrangler.jsonc").write_text(json.dumps({
                "name": f"usocialfeed-{name}", "account_id": command[-1],
            }))
        return f"https://usocialfeed-{name}.example.workers.dev\n"

    runner = AsyncMock(side_effect=invoke)
    monkeypatch.setattr(api, "_run", runner)
    app = web.Application()
    api.register_social_workspace_routes(app)
    return app, runner


@pytest.mark.asyncio
async def test_setup_deploy_and_manage_one_workspace(workspace_app):
    app, runner = workspace_app
    for name in ("studio", "agency"):
        created = await api.create_workspace(request(app, {"name": name, "account_id": ACCOUNT}))
        assert created.status == 201
    with pytest.raises(web.HTTPConflict):
        await api.create_workspace(request(app, {"name": "studio", "account_id": ACCOUNT}))

    await api.manage_workspace(request(app, {"url": "", "profile": "studio-login"}, action="settings"))
    with pytest.raises(web.HTTPBadRequest):
        await api.manage_workspace(request(app, action="push-secrets"))
    await api.manage_workspace(request(app, {"key": "f" * 64}, action="save-key"))
    with pytest.raises(web.HTTPConflict):
        await api.manage_workspace(request(app, {"key": "e" * 64}, action="save-key"))

    await api.manage_workspace(request(app, action="deploy"))
    runner.assert_awaited_with("studio", ("deploy",), "studio-login")
    await api.manage_workspace(request(app, action="push-secrets"))
    runner.assert_awaited_with("studio", ("secrets:push",), "studio-login")

    result = await api.list_workspaces(request(app))
    agency, studio = json.loads(result.text)["workspaces"]
    assert agency["name"] == "agency" and not agency["has_key"]
    assert studio["url"] == "https://usocialfeed-studio.example.workers.dev"
    assert studio["has_key"] and "key" not in studio


@pytest.mark.asyncio
async def test_workspace_feed_is_markdown_and_json_feed_compatible(workspace_app):
    app, _ = workspace_app
    await api.create_workspace(request(app, {"name": "studio", "account_id": ACCOUNT}))
    vault = api.settings.shared_vault_root / "studio-social"
    await api.manage_workspace(request(
        app,
        {"vault": str(vault)},
        action="vault-settings",
    ))
    await api.manage_workspace(request(
        app,
        {
            "feed": {
                "title": "Studio updates",
                "description": "New work and performances.",
                "language": "en",
                "tags": ["studio"],
                "cta": {"label": "Visit studio", "url": "https://example.com/studio"},
            },
        },
        action="feed-settings",
    ))
    await api.manage_workspace(request(
        app,
        {
            "title": "Opening night",
            "meta_description": "Book for opening night.",
            "body": "The doors open at seven.",
            "tags": ["theatre", "opening-night"],
            "cta_label": "Book",
            "cta_url": "https://example.com/book",
            "status": "ready",
            "media": ["library/hero.jpg"],
        },
        action="feed-item",
    ))

    report = json.loads((await api.workspace_feed(request(app))).text)
    item = report["items"][0]
    assert item["title"] == "Opening night"
    assert item["meta_description"] == "Book for opening night."
    assert item["tags"] == ["theatre", "opening-night"]
    assert item["cta"] == {"label": "Book", "url": "https://example.com/book"}
    assert item["media"] == ["library/hero.jpg"]
    assert (vault / item["path"]).is_file()
    generated = json.loads((vault / "index" / "feed.json").read_text())
    assert generated["version"] == "https://jsonfeed.org/version/1.1"
    assert generated["items"][0]["_usocial"]["cta"]["label"] == "Book"


@pytest.mark.asyncio
async def test_sync_hashes_local_media_and_keeps_receipts(workspace_app):
    app, runner = workspace_app
    await api.create_workspace(request(app, {"name": "studio", "account_id": ACCOUNT}))
    vault = api.settings.shared_vault_root / "studio-social"
    (vault / "library").mkdir(parents=True, exist_ok=True)
    (vault / "library" / "hero image.jpg").write_bytes(b"hero")
    await api.manage_workspace(request(app, {"vault": str(vault)}, action="vault-settings"))

    await api.manage_workspace(request(app, action="sync"))

    index = json.loads((vault / "index" / "media.json").read_text())
    item = index["items"][0]
    assert item["sha256"] == api.hashlib.sha256(b"hero").hexdigest()
    assert item["synced"] is True
    assert item["r2_key"].startswith("social/studio/")
    assert runner.await_args.args[0] == "studio"
    assert runner.await_args.args[1][0] == "media:put"

    runner.reset_mock()
    await api.manage_workspace(request(app, action="sync"))
    runner.assert_not_awaited()


@pytest.mark.asyncio
async def test_feed_schedule_creates_draft_and_writes_receipt(workspace_app, monkeypatch):
    app, _ = workspace_app
    await api.create_workspace(request(app, {"name": "studio", "account_id": ACCOUNT}))
    vault = api.settings.shared_vault_root / "studio-social"
    await api.manage_workspace(request(
        app,
        {
            "title": "Opening night",
            "meta_description": "Book for opening night.",
            "body": "The doors open at seven.",
            "tags": ["theatre"],
            "status": "ready",
            "media": [],
        },
        action="feed-item",
    ))
    feed_id = api._feed_items(vault)[0]["id"]
    await api.manage_workspace(request(
        app, {"api_key": "cog_test_key_1234567890"}, action="save-api-key"
    ))
    await api.manage_workspace(request(
        app, {"url": "https://usocialfeed-studio.example.workers.dev"}, action="settings"
    ))

    calls = []

    async def fake_cogsend(workspace, method, path, **kwargs):
        calls.append((method, path, kwargs.get("json_body")))
        if path == "/api/drafts":
            return {"draft": {"id": "draft-1"}}
        if path.endswith("/schedule"):
            return {"targets": [{"id": "delivery-1"}]}
        raise AssertionError(path)

    monkeypatch.setattr(api, "_cogsend_request", fake_cogsend)
    result = await api.manage_workspace(request(
        app,
        {
            "feed_id": feed_id,
            "run_at": "2026-12-12T09:00:00Z",
            "connection_ids": ["conn-1"],
            "task_id": "task-1",
            "cronova_run": "cron-9",
        },
        action="feed-schedule",
    ))
    record = json.loads(result.text)
    assert record["draft_id"] == "draft-1"
    assert record["delivery_ids"] == ["delivery-1"]
    assert record["manifest"].startswith("manifests/")
    assert (vault / record["manifest"]).is_file()
    assert calls[0][1] == "/api/drafts"
    assert calls[1][1].endswith("/schedule")
    assert calls[1][2]["runAt"] == "2026-12-12T09:00:00+00:00"


@pytest.mark.asyncio
async def test_cogsend_actions_require_saved_key(workspace_app):
    app, _ = workspace_app
    await api.create_workspace(request(app, {"name": "studio", "account_id": ACCOUNT}))
    with pytest.raises(web.HTTPBadRequest):
        await api.manage_workspace(request(
            app,
            {"title": "Hi", "body": "Hello", "connection_ids": ["c1"]},
            action="draft-create",
        ))


@pytest.mark.asyncio
async def test_workspace_capabilities_and_legacy_secret_migration(workspace_app):
    app, _ = workspace_app
    await api.create_workspace(request(app, {"name": "studio", "account_id": ACCOUNT}))
    await api.manage_workspace(request(
        app, {"url": "https://usocialfeed-studio.example.workers.dev"}, action="settings"
    ))
    # Simulate a pre-hardening lowercase key: reads must migrate it forward.
    store = api.get_store()
    store.set("USOCIAL_studio_COGSEND_API_KEY", "cog_legacy_key_1234567890")

    result = await api.list_workspaces(request(app))
    workspace = json.loads(result.text)["workspaces"][0]
    assert workspace["has_api_key"] is True
    assert store.get("USOCIAL_STUDIO_COGSEND_API_KEY") == "cog_legacy_key_1234567890"
    caps = workspace["capabilities"]
    assert caps["cogsend"]["rest"] is True
    assert caps["cogsend"]["mcp"] is True
    assert caps["cogsend"]["endpoint"].endswith("/api/mcp")
    assert caps["media_library"]["remote"] is True
    assert caps["media_library"]["local_sync"] is False
    assert caps["feed"]["indexed"] is True
    assert caps["scheduling"]["ready"] is True


@pytest.mark.asyncio
async def test_remove_workspace_requires_confirmation_and_clears_secrets(workspace_app):
    app, _ = workspace_app
    await api.create_workspace(request(app, {"name": "studio", "account_id": ACCOUNT}))
    await api.manage_workspace(request(app, {"key": "f" * 64}, action="save-key"))
    await api.manage_workspace(request(
        app, {"api_key": "cog_test_key_1234567890"}, action="save-api-key"
    ))
    vault = api.settings.shared_vault_root / "studio-social"
    assert vault.is_dir()

    with pytest.raises(web.HTTPBadRequest):
        await api.manage_workspace(request(app, {"confirm": "wrong"}, action="remove"))

    result = await api.manage_workspace(request(app, {"confirm": "studio"}, action="remove"))
    payload = json.loads(result.text)
    assert payload["removed"] == "studio"
    assert payload["vault_kept"] == str(vault)
    assert vault.is_dir()  # vault content is never deleted with the record
    assert not (api._root() / "studio").exists()
    store = api.get_store()
    assert store.get("USOCIAL_STUDIO_APP_ENCRYPTION_KEY") is None
    assert store.get("USOCIAL_STUDIO_COGSEND_API_KEY") is None
    assert json.loads((await api.list_workspaces(request(app))).text)["workspaces"] == []


@pytest.mark.asyncio
async def test_feed_indexes_media_with_tags(workspace_app):
    app, _ = workspace_app
    await api.create_workspace(request(app, {"name": "studio", "account_id": ACCOUNT}))
    vault = api.settings.shared_vault_root / "studio-social"
    (vault / "library" / "posters").mkdir(parents=True, exist_ok=True)
    (vault / "library" / "posters" / "opening-night.jpg").write_bytes(b"poster")
    await api.manage_workspace(request(
        app,
        {"feed": {"title": "Studio", "description": "Updates.", "tags": ["studio"]}},
        action="feed-settings",
    ))

    report = json.loads((await api.workspace_feed(request(app))).text)
    assert report["index"]["media"] == 1
    assert report["index"]["tags"]["posters"] == 1
    assert report["index"]["tags"]["image"] == 1
    media = report["media"][0]
    assert media["_usocial"]["kind"] == "media"
    assert "library" in media["tags"]

    generated = json.loads((vault / "index" / "feed.json").read_text())
    kinds = [entry["_usocial"]["kind"] for entry in generated["items"]]
    assert kinds == ["media"]


@pytest.mark.asyncio
async def test_workspace_actions_reject_foreign_origins_and_invalid_names(workspace_app):
    app, runner = workspace_app
    with pytest.raises(web.HTTPForbidden):
        await api.create_workspace(request(app, origin="https://other.example"))
    with pytest.raises(web.HTTPBadRequest):
        await api.create_workspace(request(app, {"name": "../studio", "account_id": ACCOUNT}))
    with pytest.raises(web.HTTPNotFound):
        await api.manage_workspace(request(app, name="../studio", action="deploy"))
    runner.assert_not_awaited()
