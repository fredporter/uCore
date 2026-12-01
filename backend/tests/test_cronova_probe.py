"""Cronova probe and registration contract: loopback-only, read-only, pin-aware."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import cronova_probe as probe

BASE = "http://127.0.0.1:8090"


def fake_fetcher(*, ready=200, overview=200, version="v0.5.0", failing=0, dags=2,
                 executor="in-process", auth=False):
    async def _fetch(url, timeout):
        if url.endswith(probe.READY_PATH):
            return {"ok": ready == 200, "status": ready, "payload": {"status": "ok"}}
        if url.endswith(probe.INFO_PATH):
            return {
                "ok": True,
                "status": 200,
                "payload": {
                    "executor": executor,
                    "version": version,
                    "auth_enabled": auth,
                    "tick": "2s",
                },
            }
        activity = [{"state": "success", "finished": "2026-12-01T02:00:00Z"}]
        activity += [{"state": "failed", "finished": "2026-12-01T02:01:00Z"} for _ in range(failing)]
        return {
            "ok": overview == 200,
            "status": overview,
            "payload": {"dags": [{}] * dags, "activity": activity},
        }

    return _fetch


@pytest.mark.asyncio
async def test_pinned_instance_is_up():
    result = await probe.probe(BASE, expected_version="0.5.0", fetcher=fake_fetcher())

    assert result["status"] == "up"
    assert result["dags"] == 2
    assert result["pin_ok"] is True
    assert result["version"] == "0.5.0"
    assert result["reasons"] == []
    assert any("executor" in note for note in result["notes"])


def test_version_prefix_is_normalised():
    assert probe.normalise_version("v0.5.0") == probe.normalise_version("0.5.0") == "0.5.0"


@pytest.mark.asyncio
async def test_disabled_console_auth_is_noted_not_fatal():
    result = await probe.probe(BASE, expected_version="0.5.0", fetcher=fake_fetcher(auth=False))

    assert result["status"] == "up"
    assert result["auth_enabled"] is False
    assert any("loopback" in note for note in result["notes"])


def test_non_loopback_is_refused():
    with pytest.raises(probe.ProbeError):
        probe.validate_base_url("http://192.168.1.20:8090")


def test_https_is_refused():
    with pytest.raises(probe.ProbeError):
        probe.validate_base_url("https://127.0.0.1:8090")


def test_missing_port_is_refused():
    with pytest.raises(probe.ProbeError):
        probe.validate_base_url("http://127.0.0.1")


@pytest.mark.asyncio
async def test_non_loopback_probe_reports_down_without_calling_anything():
    called = []

    async def _fetch(url, timeout):
        called.append(url)
        return {"ok": True, "status": 200, "payload": {}}

    result = await probe.probe("http://10.0.0.5:8090", fetcher=_fetch)

    assert result["status"] == "down"
    assert called == []
    assert "loopback" in result["reasons"][0]


@pytest.mark.asyncio
async def test_unreachable_service_is_down():
    async def _fetch(url, timeout):
        return None

    result = await probe.probe(BASE, expected_version="0.5.0", fetcher=_fetch)

    assert result["status"] == "down"
    assert result["reasons"] == ["no answer from /readyz"]


@pytest.mark.asyncio
async def test_version_drift_is_degraded_not_up():
    result = await probe.probe(BASE, expected_version="0.5.0", fetcher=fake_fetcher(version="0.4.9"))

    assert result["status"] == "degraded"
    assert result["pin_ok"] is False
    assert any("drifted" in reason for reason in result["reasons"])


@pytest.mark.asyncio
async def test_overview_failure_degrades_even_when_readyz_is_fine():
    result = await probe.probe(BASE, expected_version="0.5.0", fetcher=fake_fetcher(overview=500))

    assert result["status"] == "degraded"
    assert "/api/overview unavailable" in result["reasons"]


@pytest.mark.asyncio
async def test_failing_runs_are_reported_but_not_fatal():
    result = await probe.probe(BASE, expected_version="0.5.0", fetcher=fake_fetcher(failing=2))

    assert result["status"] == "up"
    assert result["failing"] == 2
    assert "2 failing run(s)" in result["reasons"]


@pytest.mark.asyncio
async def test_unknown_version_leaves_the_pin_unverified():
    result = await probe.probe(BASE, expected_version="0.5.0", fetcher=fake_fetcher(version=""))

    assert result["pin_ok"] is False
    assert result["status"] == "degraded"
    assert any("pin unverified" in reason for reason in result["reasons"])


def test_service_entry_matches_the_registry_schema():
    entry = probe.service_entry("http://127.0.0.1:8090")

    assert entry["id"] == "cronova"
    assert entry["host"] == "127.0.0.1"
    assert entry["port"] == 8090
    assert entry["health"]["path"] == "/readyz"
    assert "restart" not in json.dumps(entry).casefold()


def test_service_entry_refuses_a_public_host():
    with pytest.raises(probe.ProbeError):
        probe.service_entry("http://cronova.example.com:8090")


def test_registration_contract_records_the_boundaries():
    contract = probe.registration_contract()

    assert contract["entry_id"] == "cronova"
    assert contract["health_path"] == "/readyz"
    assert any("popcorn" in item for item in contract["forbidden"])
    assert any("restart" in item for item in contract["forbidden"])


def test_pinned_version_reads_an_id_keyed_manifest(tmp_path: Path):
    (tmp_path / "depot_manifest.json").write_text(json.dumps({
        probe.PIN_ARTIFACT_ID: {"version": "0.5.0"}
    }), encoding="utf-8")

    assert probe.pinned_version(tmp_path) == "0.5.0"


def test_pinned_version_is_empty_when_unregistered(tmp_path: Path):
    assert probe.pinned_version(tmp_path) == ""
    assert probe.pinned_version(tmp_path / "absent") == ""
