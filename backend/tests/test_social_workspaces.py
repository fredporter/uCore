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
    secrets = {}
    monkeypatch.setattr(api, "get_store", lambda: SimpleNamespace(
        get=secrets.get,
        set=lambda name, value, **_: secrets.update({name: value}),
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
async def test_workspace_actions_reject_foreign_origins_and_invalid_names(workspace_app):
    app, runner = workspace_app
    with pytest.raises(web.HTTPForbidden):
        await api.create_workspace(request(app, origin="https://other.example"))
    with pytest.raises(web.HTTPBadRequest):
        await api.create_workspace(request(app, {"name": "../studio", "account_id": ACCOUNT}))
    with pytest.raises(web.HTTPNotFound):
        await api.manage_workspace(request(app, name="../studio", action="deploy"))
    runner.assert_not_awaited()
