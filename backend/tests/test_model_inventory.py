"""Model inventory: change tracking, outage safety and queries."""
from __future__ import annotations

import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

from app.services import model_inventory as inv


def listing(*models):
    return lambda: [{"provider": "openrouter", "name": m[0], "free": m[1], "id": m[0],
                     "prompt_per_million": m[2], "completion_per_million": m[2],
                     "context": 1000, "tools": True} for m in models]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(inv, "inventory_path", lambda: tmp_path / "inventory.json")


def changes():
    return [(c["model"], c["change"]) for c in inv.load()["changes"]]


def test_first_listing_is_baseline_then_changes_are_recorded():
    inv.refresh({"openrouter": listing(("a", True, 0.0), ("b", False, 1.0))}, now=1)
    assert changes() == []
    inv.refresh({"openrouter": listing(("a", False, 2.0), ("c", False, 1.0))}, now=2)
    seen = changes()
    assert ("openrouter:a", "free changed") in seen
    assert ("openrouter:c", "added") in seen
    assert ("openrouter:b", "unavailable") in seen
    assert inv.query(inv.load(), provider="openrouter", free=True) == []
    assert [m["id"] for m in inv.query(inv.load(), provider="openrouter")] == ["a", "c"]


def test_failed_source_keeps_models_and_reports_error():
    inv.refresh({"openrouter": listing(("a", True, 0.0))}, now=1)

    def down():
        raise RuntimeError("offline")

    data = inv.refresh({"openrouter": down}, now=2)
    assert data["sources"]["openrouter"]["ok"] is False
    assert data["models"]["openrouter:a"]["available"] is True
    assert changes() == []


def test_staleness_and_declared_entries():
    assert inv.is_stale()
    now = time.time()
    data = inv.refresh({}, now=now)
    assert not inv.is_stale(data, now=now + 60)
    assert inv.is_stale(data, now=now + inv.REFRESH_SECONDS + 1)
    assert {m["provider"] for m in inv.query(data, available=None)} >= {"cline-pass", "copilot"}


class InventoryApiTests(AioHTTPTestCase):
    async def get_application(self):
        from app.api import model_inventory_api as api

        app = web.Application()
        app.router.add_get("/inv", api.handle_inventory)
        app.router.add_get("/chg", api.handle_inventory_changes)
        app.router.add_post("/refresh", api.handle_inventory_refresh)
        return app

    async def test_api_lists_filters_and_refreshes(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(inv, "inventory_path", lambda: Path(temp) / "inventory.json"), \
                patch.object(inv, "SOURCES", {"openrouter": listing(("a:free", True, 0.0), ("b", False, 1.0))}):
            self.assertEqual((await self.client.post("/refresh")).status, 200)
            body = await (await self.client.get("/inv?provider=openrouter&free=1&tools=1")).json()
            self.assertEqual([m["id"] for m in body["models"]], ["a:free"])
            self.assertFalse(body["stale"])
            self.assertEqual((await (await self.client.get("/chg")).json())["changes"], [])


def test_variable_router_prices_are_unknown_not_negative():
    assert inv._per_million("-1") is None
    assert inv._per_million("0.000002") == 2.0


def test_cline_refresh_keeps_catalog_on_empty_response(monkeypatch):
    model = "deepseek/deepseek-v4.1-flash-1017"
    monkeypatch.setattr(inv, "_fetch_json", lambda url: {"data": [{"id": model}]})
    data = inv.refresh({"cline": inv.fetch_cline})
    assert data["sources"]["cline"]["count"] == 1
    assert [row["id"] for row in inv.query(data, provider="cline")] == [model]
    assert inv.query(data, provider="cline", free=False) == []

    monkeypatch.setattr(inv, "_fetch_json", lambda url: {"data": []})
    data = inv.refresh({"cline": inv.fetch_cline})
    assert data["sources"]["cline"]["ok"] is False
    assert [row["id"] for row in inv.query(data, provider="cline")] == [model]
