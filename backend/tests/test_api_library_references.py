"""Read-only reference routes: rebuild, search and resolve through the catalogue."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from app.api import library
from app.core.settings import settings
from app.flow import binder_engine
from app.services import intake_service
from app.services.vault_history import VaultHistoryStore

pytestmark = pytest.mark.asyncio


@pytest.fixture
def env(tmp_path, monkeypatch):
    vault = tmp_path / "Vault"
    public = tmp_path / "Public"
    home = tmp_path / "udos"
    for folder in (vault, public, home):
        folder.mkdir(parents=True)
    history = VaultHistoryStore(
        root=vault / "Memory" / "Archive" / "History",
        staging_root=home / "staging",
        index_path=home / "history.sqlite3",
        min_saving_bytes=32,
    )
    monkeypatch.setattr(binder_engine, "VAULT_ROOT", vault)
    monkeypatch.setattr(binder_engine, "BINDERS_ROOT", vault / "Binders")
    monkeypatch.setattr(binder_engine, "HISTORY_STORE_FACTORY", lambda: history)
    monkeypatch.setattr(binder_engine, "PUBLIC_ROOT", public)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(intake_service, "VAULT_ROOT", vault)
    monkeypatch.setattr(intake_service, "ORIGINALS_ROOT", vault / "Originals")
    monkeypatch.setattr(intake_service, "DOCUMENTS_ROOT", vault / "Documents")
    monkeypatch.setattr(settings, "udos_home", home)
    monkeypatch.setattr(settings, "vault_root", vault)
    monkeypatch.setattr(settings, "public_vault_root", public)
    return {"vault": vault, "public": public, "home": home, "history": history}


def _app() -> web.Application:
    app = web.Application()
    library.register_library_routes(app)
    return app


async def _call(method: str, path: str, query: str = "") -> tuple[int, dict]:
    app = _app()
    request = make_mocked_request(method, path + query, app=app)
    route = await app.router.resolve(request)
    response = await route.handler(request)
    return response.status, json.loads(response.body)


def _seed(env) -> dict:
    binder_engine.create_binder(
        binder_id="baby-shark",
        title="Baby Shark",
        outcome="Reproduce the archived campaign counts",
    )
    bdir = env["vault"] / "baby-shark"
    meta = intake_service.intake_binder_source(
        binder_dir=bdir,
        file_name="tickets.csv",
        content_bytes=b"ticket,spend\nT-1,1200\n",
        doc_id="src_tickets",
    )
    binder_engine.attach_source_to_binder(
        binder_id="baby-shark",
        doc_id=meta["doc_id"],
        file_name=meta["file_name"],
        source_sha256=meta["source_sha256"],
        markdown_path=meta["markdown_path"],
        original_path=meta["original_path"],
    )
    bdata = binder_engine.get_binder("baby-shark")
    binder_engine.update_draft(
        "baby-shark", "# Baby Shark\n\nTickets: 1\n", bdata["draft_sha256"]
    )
    binder_engine.accept_edition("baby-shark")
    return binder_engine.publish_edition("baby-shark")


async def test_rebuild_then_search_and_resolve(env):
    receipt = _seed(env)

    status, built = await _call("POST", "/api/library/references/rebuild")
    assert status == 200
    assert built["entries"] > 0
    assert built["kinds"]["publication"] == 1

    status, found = await _call("GET", "/api/library/references/search", "?q=baby+shark")
    assert status == 200
    assert found["count"] == len(found["results"])
    assert found["count"] > 0
    assert found["filters"]["limit"] == 50

    status, resolved = await _call(
        "GET", "/api/library/references/resolve", f"?id={found['results'][0]['reference_id']}"
    )
    assert status == 200
    assert resolved["state"] == "pinned"
    assert resolved["verified"] is True
    assert "preview" not in resolved

    status, opened = await _call(
        "GET", "/api/library/references/resolve",
        "?id=binder_source:baby-shark:src_tickets&preview=1",
    )
    assert status == 200
    assert opened["verified"] is True
    assert opened["preview"] == "ticket,spend\nT-1,1200\n"
    assert opened["preview_truncated"] is False

    status, published = await _call(
        "GET",
        "/api/library/references/resolve",
        f"?id=publication:baby-shark:1:{receipt['receipt_id']}",
    )
    assert status == 200
    assert published["output_sha256"] == receipt["output_sha256"]


async def test_search_filters_by_kind_and_binder(env):
    _seed(env)
    await _call("POST", "/api/library/references/rebuild")

    status, by_kind = await _call(
        "GET", "/api/library/references/search", "?q=tickets&kind=binder_source"
    )
    assert status == 200
    assert by_kind["results"]
    assert {row["kind"] for row in by_kind["results"]} == {"binder_source"}

    status, by_binder = await _call(
        "GET", "/api/library/references/search", "?q=edition&binder=baby-shark"
    )
    assert status == 200
    assert by_binder["results"]
    assert {row["binder_id"] for row in by_binder["results"]} == {"baby-shark"}


async def test_resolve_reports_a_missing_reference(env):
    await _call("POST", "/api/library/references/rebuild")

    status, resolved = await _call(
        "GET", "/api/library/references/resolve", "?id=edition:baby-shark:99"
    )
    assert status == 404
    assert resolved["state"] == "missing"


async def test_resolve_requires_an_id(env):
    status, payload = await _call("GET", "/api/library/references/resolve")
    assert status == 400
    assert "id" in payload["error"]


async def test_rebuild_is_repeatable_for_a_live_surface(env):
    _seed(env)
    status, first = await _call("POST", "/api/library/references/rebuild")
    status_again, second = await _call("POST", "/api/library/references/rebuild")

    assert status == status_again == 200
    assert first["entries"] == second["entries"]
    assert first["kinds"] == second["kinds"]
    assert second["db_path"] == first["db_path"]


async def test_search_without_a_query_lists_references(env):
    _seed(env)
    await _call("POST", "/api/library/references/rebuild")

    status, listing = await _call("GET", "/api/library/references/search")
    assert status == 200
    assert listing["query"] == ""
    assert listing["count"] == len(listing["results"]) > 0
    assert all(row["reference_id"] for row in listing["results"])


async def test_search_limit_is_clamped(env):
    _seed(env)
    await _call("POST", "/api/library/references/rebuild")

    status, oversized = await _call(
        "GET", "/api/library/references/search", "?q=&limit=9999"
    )
    assert status == 200
    assert oversized["filters"]["limit"] == 500

    status, undersized = await _call(
        "GET", "/api/library/references/search", "?q=&limit=0"
    )
    assert status == 200
    assert undersized["filters"]["limit"] == 1
    assert undersized["count"] <= 1


async def test_resolve_reports_unavailable_rather_than_missing(env):
    _seed(env)
    await _call("POST", "/api/library/references/rebuild")
    _, listing = await _call("GET", "/api/library/references/search", "?q=baby")
    target = next(
        row for row in listing["results"] if row["reference_id"].startswith("edition:")
    )
    commit = env["history"].root / "commits" / f"{target['revision']}.json"
    commit.unlink()

    status, resolved = await _call(
        "GET", "/api/library/references/resolve", f"?id={target['reference_id']}"
    )
    assert status == 200
    assert resolved["state"] == "unavailable"
    assert resolved["verified"] is False
