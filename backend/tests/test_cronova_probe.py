"""Cronova probe and registration contract: loopback-only, read-only, pin-aware."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import cronova_probe as probe

BASE = "http://127.0.0.1:8090"


def fake_fetcher(*, ready=200, overview=200, version="v0.5.0", failing=0, dags=2,
                 executor="in-process", auth=False, next_schedule="in 1m",
                 latest_state="success", paused=False, tasks=None, log_text="",
                 log_ok=True, run_ok=True):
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
        if "/api/runs/" in url:
            run_id = url.rsplit("/", 1)[-1]
            rows = tasks if tasks is not None else [
                {"id": 42, "task_id": "project", "state": "failed",
                 "try_number": 3, "max_retries": 2},
            ]
            return {
                "ok": run_ok,
                "status": 200 if run_ok else 500,
                "payload": {"run": {"run_id": run_id}, "tasks": rows},
            }
        if url.endswith("/log"):
            return {"ok": log_ok, "status": 200 if log_ok else 404, "text": log_text}
        activity = [{"dag_id": "ucore_maintenance_shadow", "state": "success",
                     "run_id": "run-newest", "finished": "2026-12-01T02:00:00Z"}]
        activity += [{"dag_id": "ucore_maintenance_shadow", "state": "failed",
                      "run_id": f"run-failed-{index}",
                      "finished": "2026-12-01T02:01:00Z"} for index in range(failing)]
        return {
            "ok": overview == 200,
            "status": overview,
            "payload": {
                "dags": [{"dag_id": "ucore_maintenance_shadow", "paused": paused,
                          "next_schedule": next_schedule, "latest_state": latest_state}] * dags,
                "activity": activity,
            },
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


def test_non_loopback_is_refused_under_the_loopback_transport():
    with pytest.raises(probe.ProbeError):
        probe.validate_base_url("http://192.168.1.20:8090")

    with pytest.raises(probe.ProbeError):
        probe.validate_base_url("http://100.64.1.9:8090", transport="loopback")


@pytest.mark.parametrize("transport", ["tailnet", "wireguard", "cronova-auth"])
def test_a_private_overlay_address_is_accepted_under_a_named_transport(transport):
    assert (
        probe.validate_base_url("http://100.64.1.9:8090", transport=transport)
        == "http://100.64.1.9:8090"
    )


def test_a_public_address_is_refused_whatever_the_transport():
    """The transport confines the console; a public hostname is not confined."""
    for transport in ("tailnet", "wireguard", "cronova-auth"):
        with pytest.raises(probe.ProbeError):
            probe.validate_base_url("http://cronova.example.com:8090", transport=transport)
        with pytest.raises(probe.ProbeError):
            probe.validate_base_url("http://8.8.8.8:8090", transport=transport)


@pytest.mark.asyncio
async def test_an_unauthenticated_remote_console_is_degraded_not_up():
    """Off loopback "auth is off" becomes a reason, not a note."""
    result = await probe.probe(
        "http://100.64.1.9:8090",
        expected_version="0.5.0",
        fetcher=fake_fetcher(auth=False),
        transport="cronova-auth",
    )

    assert result["status"] == "degraded"
    assert result["transport"] == "cronova-auth"
    assert any("no authentication" in reason for reason in result["reasons"])
    assert not any("loopback" in note for note in result["notes"])


@pytest.mark.asyncio
async def test_an_authenticated_remote_console_can_be_up():
    result = await probe.probe(
        "http://100.64.1.9:8090",
        expected_version="0.5.0",
        fetcher=fake_fetcher(auth=True),
        transport="tailnet",
    )

    assert result["status"] == "up"
    assert result["transport"] == "tailnet"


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


def test_registration_contract_records_the_transport_choice(monkeypatch):
    """The doctrine inverts off loopback, so which transport was chosen is evidence."""
    monkeypatch.delenv("UCORE_FEDERATION_TRANSPORT", raising=False)

    default = probe.registration_contract()
    assert default["transport"] == "loopback"
    assert default["transport_requires_auth"] is False

    monkeypatch.setenv("UCORE_FEDERATION_TRANSPORT", "tailnet")
    chosen = probe.registration_contract()
    assert chosen["transport"] == "tailnet"
    assert chosen["transport_requires_auth"] is True
    assert "authentication" in chosen["transport_doctrine"]
    assert "overlay" in chosen["off_loopback"]


def test_host_service_entry_matches_the_registry_schema():
    entry = probe.host_service_entry({"host": "cmmint-drone", "base_url": "http://100.64.1.9:8484"})

    assert entry["id"] == "ucore-cmmint-drone"
    assert entry["name"] == "uCore · cmmint-drone"
    assert entry["category"] == "system"
    assert entry["host"] == "cmmint-drone"
    assert entry["port"] == 8484
    assert entry["health"]["path"] == "/api/health"
    assert entry["probe"]["timeout_seconds"] == 2
    assert "restart" not in json.dumps(entry).casefold()


def test_host_service_entry_needs_a_host_and_defaults_the_port():
    with pytest.raises(probe.ProbeError):
        probe.host_service_entry({})

    assert probe.host_service_entry({"host": "cmmint-drone"})["port"] == probe.UCORE_PORT


def test_pinned_version_reads_an_id_keyed_manifest(tmp_path: Path):
    (tmp_path / "depot_manifest.json").write_text(json.dumps({
        probe.PIN_ARTIFACT_ID: {"version": "0.5.0"}
    }), encoding="utf-8")

    assert probe.pinned_version(tmp_path) == "0.5.0"


def test_pinned_version_is_empty_when_unregistered(tmp_path: Path):
    assert probe.pinned_version(tmp_path) == ""
    assert probe.pinned_version(tmp_path / "absent") == ""


@pytest.mark.asyncio
async def test_next_wakeup_uses_the_consoles_own_vocabulary():
    result = await probe.probe(BASE, expected_version="0.5.0",
                               fetcher=fake_fetcher(next_schedule="in 1m"))

    assert result["next_wakeup"] == "in 1m"
    assert result["last_state"] == "success"
    assert result["status"] == "up"


@pytest.mark.asyncio
async def test_paused_schedule_is_reported_verbatim():
    result = await probe.probe(BASE, expected_version="0.5.0",
                               fetcher=fake_fetcher(next_schedule="paused", paused=True))

    assert result["next_wakeup"] == "paused"


@pytest.mark.asyncio
async def test_failed_run_carries_the_attempt_and_its_tail():
    tail = "".join(f"line {index}\n" for index in range(40))
    result = await probe.probe(
        BASE, expected_version="0.5.0",
        fetcher=fake_fetcher(failing=1, log_text=tail),
    )

    attempt = result["attempt"]
    assert attempt["task_id"] == "project"
    assert attempt["try_number"] == 3
    assert attempt["max_retries"] == 2
    assert attempt["run_id"] == "run-failed-0"
    assert "line 39" in attempt["tail"]
    assert "line 0\n" not in attempt["tail"]
    assert len(attempt["tail"].splitlines()) <= probe.TAIL_LINES


@pytest.mark.asyncio
async def test_unreadable_log_leaves_the_status_alone_and_adds_no_reason():
    healthy = await probe.probe(BASE, expected_version="0.5.0", fetcher=fake_fetcher())
    broken = await probe.probe(
        BASE, expected_version="0.5.0",
        fetcher=fake_fetcher(failing=1, log_ok=False),
    )

    assert broken["status"] == healthy["status"]
    assert broken["attempt"].get("tail", "") == ""
    assert broken["reasons"] == healthy["reasons"] + ["1 failing run(s)"]
    assert not any("log" in reason for reason in broken["reasons"])


@pytest.mark.asyncio
async def test_healthy_probe_spends_no_extra_requests():
    seen: list[str] = []

    async def _fetch(url, timeout):
        seen.append(url)
        return await fake_fetcher()(url, timeout)

    async def _text(url, timeout):
        seen.append(url)
        return {"ok": True, "status": 200, "text": "unexpected"}

    result = await probe.probe(BASE, expected_version="0.5.0",
                               fetcher=_fetch, text_fetcher=_text)

    assert result["attempt"] == {}
    assert seen == [
        f"{BASE}{probe.READY_PATH}",
        f"{BASE}{probe.OVERVIEW_PATH}",
        f"{BASE}{probe.INFO_PATH}",
    ]
