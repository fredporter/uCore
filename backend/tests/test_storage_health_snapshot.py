"""Shared storage snapshot appears in full health and its own route."""
from __future__ import annotations

import pytest

from app.core.settings import settings


@pytest.fixture
def disposable(tmp_path, monkeypatch):
    home = tmp_path / "udos"
    vault = tmp_path / "Vault"
    home.mkdir()
    vault.mkdir()
    monkeypatch.setattr(settings, "udos_home", home)
    monkeypatch.setattr(settings, "vault_root", vault)
    monkeypatch.setattr(settings, "data_dir", home / "data")
    monkeypatch.setattr(settings, "storage_reserve_bytes", 1 * 1024 * 1024)
    monkeypatch.setattr(settings, "storage_max_staging_bytes", 10 * 1024 * 1024)
    monkeypatch.setattr(settings, "storage_max_concurrent_writes", 2)
    monkeypatch.setattr(settings, "vault_quota_bytes", 0)
    return home, vault


@pytest.mark.asyncio
async def test_snapshot_contract_is_ready_and_scoped(disposable):
    from app.services.system_health import get_storage_snapshot

    payload = await get_storage_snapshot()
    assert payload["schema"] == "ucore.health.snapshot/1"
    assert payload["status"] in {"ready", "constrained", "blocked"}
    storage = payload["storage"]
    assert set(storage["volumes"]) == {"target", "staging"}
    assert storage["reserve_bytes"] == 1 * 1024 * 1024
    assert "fallback" in storage
    assert "fixity_status" in payload["preservation"]


@pytest.mark.asyncio
async def test_full_health_carries_storage_and_preservation(disposable):
    from app.services.system_health import get_full_health

    report = await get_full_health()
    names = {component["name"] for component in report["components"]}
    assert "storage" in names
    assert report["storage"]["schema"] == "ucore.storage.snapshot/1"
    assert "fixity_status" in report["preservation"]
    assert report["total_checks"] == len(report["components"])


@pytest.mark.asyncio
async def test_low_space_blocks_and_explains_the_hold(disposable, monkeypatch):
    from app.services.system_health import get_storage_snapshot

    monkeypatch.setattr(settings, "storage_reserve_bytes", 1 << 62)
    payload = await get_storage_snapshot(projected_peak_bytes=1 * 1024 * 1024)
    assert payload["status"] == "blocked"
    assert payload["binding_constraint"].startswith("free_space:")
    assert any(
        item["action"] == "block_destructive"
        for item in payload["storage"]["fallback"]
    )
    assert payload["storage"]["volumes"]["target"]["state"] == "ok"


@pytest.mark.asyncio
async def test_missing_vault_is_reported_as_unmounted(disposable, monkeypatch, tmp_path):
    from app.services.system_health import get_storage_snapshot

    missing = tmp_path / "unmounted-vault"
    monkeypatch.setattr(settings, "vault_root", missing)
    payload = await get_storage_snapshot()
    assert payload["status"] == "blocked"
    assert payload["binding_constraint"] == "unmounted:target"


def test_snapshot_route_is_registered(disposable):
    from app.core.snackbar import create_app

    app = create_app()
    paths = {route.resource.canonical for route in app.router.routes()}
    assert "/api/system/health/snapshot" in paths
    assert "/api/health/full" in paths
