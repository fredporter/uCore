"""Focused tests for maintenance scheduler and vault sync skill."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest


@pytest.mark.asyncio
async def test_maintenance_scheduler_runs_jobs_once_in_order(
    tmp_path: Path,
    monkeypatch,
):
    import app.services.maintenance_scheduler as mod

    calls: list[str] = []

    async def fake_run_skill_by_id(skill_id: str, **kwargs):
        calls.append(skill_id)
        return {"success": True, "skill_id": skill_id, "params": kwargs}

    monkeypatch.setattr(mod, "run_skill_by_id", fake_run_skill_by_id)

    jobs = (
        mod.MaintenanceJob("backup", "03:00", {"type": "full"}),
        mod.MaintenanceJob("vault_sync", "04:00", {"summary_only": True}),
        mod.MaintenanceJob(
            "tasker_sync",
            "04:05",
            {"db": "database", "board": "inbox"},
        ),
        mod.MaintenanceJob("brain_sync", "04:15", {"hours": 24}),
        mod.MaintenanceJob(
            "clipboard_maintenance",
            "04:30",
            {"capture_current": True},
        ),
        mod.MaintenanceJob(
            "spool_prune",
            "04:35",
            {"max_age_days": 14, "archive_completed_tasks": True},
        ),
    )
    scheduler = mod.MaintenanceScheduler(
        state_path=tmp_path / "maintenance-state.json",
        jobs=jobs,
        interval_seconds=60,
    )

    first = await scheduler.run_due(now=datetime(2026, 6, 21, 4, 35))
    second = await scheduler.run_due(now=datetime(2026, 6, 21, 4, 59))

    assert [entry["skill_id"] for entry in first] == [
        "backup",
        "vault_sync",
        "tasker_sync",
        "brain_sync",
        "clipboard_maintenance",
        "spool_prune",
    ]
    assert second == []
    assert calls == [
        "backup",
        "vault_sync",
        "tasker_sync",
        "brain_sync",
        "clipboard_maintenance",
        "spool_prune",
    ]


def test_default_jobs_include_tasker_sync():
    import app.services.maintenance_scheduler as mod

    assert any(job.skill_id == "tasker_sync" for job in mod.DEFAULT_JOBS)


def test_default_jobs_include_clipboard_maintenance():
    import app.services.maintenance_scheduler as mod

    assert any(
        job.skill_id == "clipboard_maintenance" for job in mod.DEFAULT_JOBS
    )


def test_default_jobs_include_spool_prune():
    import app.services.maintenance_scheduler as mod

    assert any(
        job.skill_id == "spool_prune" for job in mod.DEFAULT_JOBS
    )


def test_every_scheduled_job_holds_a_standing_grant():
    """A job on the schedule with no grant is dead work that still looks scheduled.

    Two jobs sat like that — docs_mirror_sync and spool_prune — and the shadow window
    reported them blocked on every tick while nothing ever ran.
    """
    import app.services.maintenance_scheduler as mod

    ungranted = [job.skill_id for job in mod.DEFAULT_JOBS if not job.authorized]

    assert ungranted == []


def test_every_scheduled_job_has_a_readable_time():
    import app.services.maintenance_scheduler as mod

    for job in mod.DEFAULT_JOBS:
        hours, minutes = job.time_hhmm.split(":")
        assert 0 <= int(hours) <= 23
        assert 0 <= int(minutes) <= 59


@pytest.mark.asyncio
async def test_vault_sync_dry_run_reports_vault_roots():
    import app.skills.builtin.vault_sync as mod

    result = await mod.VaultSync().run(
        dry_run=True,
        summary_only=True,
    )

    assert result["success"] is True
    assert result["status"] == "dry-run"
    assert result["sources"]


@pytest.mark.asyncio
async def test_manual_run_uses_configured_arguments_and_records_outcome(tmp_path, monkeypatch):
    from app.services import maintenance_scheduler as mod

    calls = []
    contexts = []

    async def run(skill_id, **params):
        contexts.append(params.pop("context", None))
        calls.append((skill_id, params))
        return {"success": bool(params.get("execution_authorized")), "requires_confirmation": not params.get("execution_authorized")}

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    now = datetime.now()
    scheduler = mod.MaintenanceScheduler(
        state_path=tmp_path / "state.json",
        jobs=(mod.MaintenanceJob("backup", "00:00", {"type": "full"}),),
    )
    await scheduler.run_due(now)
    assert scheduler.status()["jobs"][0]["last_result"]["state"] == "needs_approval"
    await scheduler.run_once("backup")
    assert scheduler.status()["jobs"][0]["last_result"]["state"] == "completed"
    assert await scheduler.run_due(now) == []
    assert calls == [
        ("backup", {"type": "full", "execution_authorized": False}),
        ("backup", {"type": "full", "execution_authorized": True}),
    ]
    assert [context.lane for context in contexts] == ["maintenance", "maintenance"]


@pytest.mark.asyncio
async def test_authorized_scheduled_job_runs_without_manual_step(tmp_path, monkeypatch):
    from app.services import maintenance_scheduler as mod

    seen = []

    async def run(skill_id, **params):
        seen.append((skill_id, params.get("execution_authorized")))
        return {"success": True}

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    scheduler = mod.MaintenanceScheduler(
        state_path=tmp_path / "state.json",
        jobs=(
            mod.MaintenanceJob(
                "backup",
                "03:00",
                {"type": "full"},
                authorized=True,
            ),
        ),
    )

    await scheduler.run_due(datetime(2026, 6, 21, 4, 0))

    assert seen == [("backup", True)]
    assert scheduler.status()["jobs"][0]["last_result"]["state"] == "completed"
    assert scheduler.status()["jobs"][0]["authorized"] is True


@pytest.mark.asyncio
async def test_a_laptop_does_not_run_the_job_the_drone_owns(tmp_path, monkeypatch):
    """The card's requirement: no replay, no duplicate, and no unexplained skip."""
    from app.services import host_ledger
    from app.services import maintenance_scheduler as mod

    ledger = host_ledger.HostLedger(tmp_path / "ownership.db")
    drone = mod.MaintenanceScheduler(
        state_path=tmp_path / "drone-state.json",
        jobs=(mod.MaintenanceJob("backup", "03:00", {"type": "full"}, authorized=True),),
        ledger=ledger,
        host="cmmint-drone#drone",
    )

    calls: list[str] = []

    async def run(skill_id, **params):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(mod, "run_skill_by_id", run)

    assert [entry["skill_id"] for entry in await drone.run_due(datetime(2026, 6, 21, 4, 0))] == [
        "backup"
    ]
    assert calls == ["backup"]

    laptop = mod.MaintenanceScheduler(
        state_path=tmp_path / "laptop-state.json",
        jobs=(mod.MaintenanceJob("backup", "03:00", {"type": "full"}, authorized=True),),
        ledger=ledger,
        host="macbook#laptop",
    )

    refused = await laptop.run_due(datetime(2026, 6, 21, 9, 30))

    assert calls == ["backup"], "the laptop performed no skill call"
    assert refused[0]["outcome"] == mod.OUTCOME_HELD_OVERSEAS
    assert refused[0]["owner"] == "cmmint-drone#drone"
    assert refused[0]["day_key"] == "backup:2026-06-21"
    assert refused[0]["result"]["held_by"] == "cmmint-drone#drone"
    assert laptop.status()["jobs"][0]["last_run"] is None, "a held job is not a run"


@pytest.mark.asyncio
async def test_the_owning_host_retries_its_own_claim(tmp_path, monkeypatch):
    """A re-attach, not a duplicate: the owner is never locked out of its own job."""
    from app.services import host_ledger
    from app.services import maintenance_scheduler as mod

    ledger = host_ledger.HostLedger(tmp_path / "ownership.db")
    calls: list[str] = []

    async def run(skill_id, **params):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    jobs = (mod.MaintenanceJob("docs_mirror_sync", "04:10", {}, authorized=True),)

    for name in ("first.json", "second.json"):
        scheduler = mod.MaintenanceScheduler(
            state_path=tmp_path / name, jobs=jobs, ledger=ledger, host="cmmint-drone#drone"
        )
        await scheduler.run_due(datetime(2026, 6, 21, 4, 30))

    assert calls == ["docs_mirror_sync", "docs_mirror_sync"]


@pytest.mark.asyncio
async def test_a_manual_run_is_an_operator_decision_not_a_replay(tmp_path, monkeypatch):
    """A human asking for one run is not the laptop waking up on its own."""
    from app.services import host_ledger
    from app.services import maintenance_scheduler as mod

    ledger = host_ledger.HostLedger(tmp_path / "ownership.db")
    ledger.admit("backup", datetime.now().astimezone().date().isoformat(), host="cmmint-drone#drone")
    calls: list[str] = []

    async def run(skill_id, **params):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    laptop = mod.MaintenanceScheduler(
        state_path=tmp_path / "state.json",
        jobs=(mod.MaintenanceJob("backup", "03:00", {"type": "full"}, authorized=True),),
        ledger=ledger,
        host="macbook#laptop",
    )

    await laptop.run_once("backup")

    assert calls == ["backup"]


def test_every_unattended_write_job_holds_a_standing_grant():
    """Owner-data jobs run unattended; adding one must still be a reviewed change."""
    import app.services.maintenance_scheduler as mod

    assert {job.skill_id for job in mod.DEFAULT_JOBS if job.authorized} == {
        "backup",
        "vault_sync",
        "tasker_sync",
        "brain_sync",
        "clipboard_maintenance",
        # Reviewed 30 November 2026: duplicate collapse for uFlow tasks and Feed
        # activities. It only merges identical content and archives every removal
        # under $UDOS_HOME/flow/archive before deleting the duplicate row.
        "flow_dedupe",
        # Reviewed 1 December 2026: Spool duplicate compact. It moves duplicate
        # archives aside with a sha256 manifest and index receipt before removal.
        "spool_compact",
        # Reviewed 1 December 2026: Spool archive ageing. Distinct from spool_compact:
        # that one merges duplicates, this one retires archives older than 14 days and
        # archives completed tasks, so the spool cannot grow without bound. It was
        # already on the schedule and had never run, because nobody had granted it.
        "spool_prune",
        # Reviewed 1 December 2026: docs mirror. Copies repository documentation into
        # $UDOS_HOME/docs-mirror so the product serves docs it owns rather than reading
        # a working tree; it writes only inside UDOS_HOME and never touches canon.
        "docs_mirror_sync",
        "engineering_reconcile",
    }


@pytest.mark.asyncio
async def test_engineering_recovery_runs_as_a_daily_granted_job(tmp_path, monkeypatch):
    from app.core.settings import settings
    from app.services import maintenance_scheduler as mod
    from app.skills.builtin.engineering_reconcile import EngineeringReconcile

    script = tmp_path / "uEngineering" / "engineering.py"
    script.parent.mkdir()
    script.write_text(
        'import json, sys\n'
        'assert sys.argv[1:] == ["reconcile"]\n'
        'print(json.dumps({"recovered": [{"card": "a"}], "skipped": []}))\n'
    )
    monkeypatch.setattr(settings, "udos_root", tmp_path)
    monkeypatch.setattr(settings, "udos_home", tmp_path / "state")
    job = next(item for item in mod.DEFAULT_JOBS if item.skill_id == "engineering_reconcile")
    scheduler = mod.MaintenanceScheduler(state_path=tmp_path / "maintenance.json", jobs=(job,))

    async def run(skill_id, *, execution_authorized, **kwargs):
        assert skill_id == "engineering_reconcile"
        assert execution_authorized
        return await EngineeringReconcile().run()

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    result = await scheduler.run_due(datetime(2026, 6, 21, 4, 50))
    assert result[0]["result"]["recovered"] == [{"card": "a"}]
    assert await scheduler.run_due(datetime(2026, 6, 21, 5, 0)) == []


@pytest.mark.asyncio
async def test_engineering_recovery_missing_install_is_a_shape_consistent_skip(tmp_path, monkeypatch):
    """A host without uEngineering skips honestly: lists, counts, installed flag.

    The previous shape (`"skipped": "uEngineering is not installed"`) put a
    bare string where every consumer expects a list of items.
    """
    from app.core.settings import settings
    from app.skills.builtin.engineering_reconcile import EngineeringReconcile

    monkeypatch.setattr(settings, "udos_root", tmp_path)
    result = await EngineeringReconcile().run()
    assert result["success"] is True
    assert result["installed"] is False
    assert result["recovered"] == []
    assert result["recovered_count"] == 0
    assert result["skipped_count"] == 1
    assert result["skipped"][0]["reason"] == "uEngineering is not installed"
    assert result["skipped"][0]["script"].endswith("uEngineering/engineering.py")


@pytest.mark.asyncio
async def test_engineering_recovery_rejects_malformed_reports(tmp_path, monkeypatch):
    """Malformed JSON, a wrong shape and scalar items are all failures."""
    from app.core.settings import settings
    from app.skills.builtin.engineering_reconcile import EngineeringReconcile

    script = tmp_path / "uEngineering" / "engineering.py"
    script.parent.mkdir()
    monkeypatch.setattr(settings, "udos_root", tmp_path)

    script.write_text('print("not json")\n')
    result = await EngineeringReconcile().run()
    assert result["success"] is False
    assert "Invalid Engineering recovery report" in result["error"]

    script.write_text(
        'import json\nprint(json.dumps({"recovered": "a", "skipped": []}))\n'
    )
    result = await EngineeringReconcile().run()
    assert result == {"success": False, "error": "Invalid Engineering recovery report shape"}

    script.write_text(
        'import json\nprint(json.dumps({"recovered": [], "skipped": ["lease busy"]}))\n'
    )
    result = await EngineeringReconcile().run()
    assert result == {"success": False, "error": "Invalid Engineering recovery report shape"}


@pytest.mark.asyncio
async def test_engineering_recovery_reports_a_failed_command(tmp_path, monkeypatch):
    from app.core.settings import settings
    from app.skills.builtin.engineering_reconcile import EngineeringReconcile

    script = tmp_path / "uEngineering" / "engineering.py"
    script.parent.mkdir()
    script.write_text('import sys\nprint("lease busy", file=sys.stderr)\nsys.exit(1)\n')
    monkeypatch.setattr(settings, "udos_root", tmp_path)
    result = await EngineeringReconcile().run()
    assert result == {"success": False, "error": "lease busy"}


@pytest.mark.asyncio
async def test_engineering_recovery_requires_execution_authorization():
    from app.skills.registry import run_skill_by_id

    result = await run_skill_by_id("engineering_reconcile")
    assert result["requires_confirmation"] is True
    assert result["success"] is False


@pytest.mark.asyncio
async def test_a_lost_backup_is_held_for_an_operator_not_replayed(tmp_path, monkeypatch):
    """`backup` has no safe replay: an uncertain outcome holds the day key."""
    from app.services import maintenance_scheduler as mod

    calls: list[str] = []

    async def run(skill_id, **params):
        calls.append(skill_id)
        raise RuntimeError("executor lost")

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    job = mod.MaintenanceJob("backup", "03:00", {"type": "full"}, authorized=True)
    scheduler = mod.MaintenanceScheduler(state_path=tmp_path / "state.json", jobs=(job,))

    first = await scheduler.run_due(datetime(2026, 6, 21, 3, 5))
    second = await scheduler.run_due(datetime(2026, 6, 21, 3, 10))

    assert [entry["skill_id"] for entry in first] == ["backup"]
    assert second == []
    assert calls == ["backup"]
    entry = scheduler.status()["jobs"][0]
    assert entry["lost"]["outcome"] == mod.OUTCOME_HELD
    assert entry["lost"]["reason"] == "executor-lost"
    assert entry["lost"]["day"] == "2026-06-21"
    assert entry["last_result"]["state"] == "held-uncertain"
    assert entry["last_result"]["uncertain"] is True


@pytest.mark.asyncio
async def test_a_lost_dedupe_job_retries_once_and_then_stops(tmp_path, monkeypatch):
    """A retry-safe job may retry once under the same day key, never in a loop."""
    from app.services import maintenance_scheduler as mod

    calls: list[str] = []

    async def run(skill_id, **params):
        calls.append(skill_id)
        if len(calls) == 1:
            raise RuntimeError("executor lost")
        return {"success": True}

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    job = mod.MaintenanceJob("flow_dedupe", "04:40", {}, retry_safe=True, authorized=True)
    scheduler = mod.MaintenanceScheduler(state_path=tmp_path / "state.json", jobs=(job,))

    first = await scheduler.run_due(datetime(2026, 6, 21, 4, 45))
    allowed = scheduler.status()["jobs"][0]["lost"]
    second = await scheduler.run_due(datetime(2026, 6, 21, 4, 48))
    third = await scheduler.run_due(datetime(2026, 6, 21, 4, 52))

    assert [entry["skill_id"] for entry in first] == ["flow_dedupe"]
    assert allowed["outcome"] == mod.OUTCOME_RETRY
    assert [entry["skill_id"] for entry in second] == ["flow_dedupe"]
    assert third == []
    assert calls == ["flow_dedupe", "flow_dedupe"]
    assert scheduler.status()["jobs"][0]["lost"] is None
    assert scheduler.status()["jobs"][0]["last_result"]["state"] == "completed"


@pytest.mark.asyncio
async def test_routine_route_requires_admin_and_confirmation(monkeypatch):
    from unittest.mock import AsyncMock

    from aiohttp import web
    from aiohttp.test_utils import make_mocked_request

    from app.api import connections_api, metadata
    from app.services import identity, maintenance_scheduler

    monkeypatch.setattr(connections_api, "profile", lambda request: "local")
    current = {
        "authenticated": True,
        "active_profile_id": "local",
        "active_profile": {"role": "knight"},
    }
    monkeypatch.setattr(identity, "get_full_identity", lambda: current)
    scheduler = AsyncMock()
    scheduler.run_once.return_value = {"result": {"success": True}}
    monkeypatch.setattr(maintenance_scheduler, "get_maintenance_scheduler", lambda: scheduler)

    def request(headers=None):
        return make_mocked_request(
            "POST", "/api/system/maintenance/backup/run",
            match_info={"skill_id": "backup"}, headers=headers,
        )

    with pytest.raises(web.HTTPForbidden):
        await metadata.maintenance_run_handler(request({"x-ucore-confirm": "true"}))
    current["active_profile"]["role"] = "wizard"
    assert (await metadata.maintenance_run_handler(request())).status == 409
    scheduler.run_once.assert_not_awaited()
    assert (await metadata.maintenance_run_handler(request({"x-ucore-confirm": "true"}))).status == 200
    scheduler.run_once.assert_awaited_once_with("backup")


@pytest.mark.asyncio
async def test_cycle_runs_timed_admission_and_retention(tmp_path, monkeypatch):
    import app.services.maintenance_scheduler as mod
    from app.services.connections import engine

    called: list[str] = []

    async def fake_admit():
        called.append("admit")
        return []

    async def fake_sync():
        called.append("sync")

    async def fake_prune(_self):
        called.append("prune")

    monkeypatch.setattr(mod, "admit_timed_occurrences", fake_admit)
    monkeypatch.setattr(engine, "sync_due_connections", fake_sync)
    monkeypatch.setattr(mod.MaintenanceScheduler, "_prune_gate_b_state", fake_prune)
    scheduler = mod.MaintenanceScheduler(
        state_path=tmp_path / "state.json", jobs=(), interval_seconds=60
    )

    await scheduler.run_cycle()

    assert called == ["sync", "admit", "prune"]


@pytest.mark.asyncio
async def test_start_reconciles_timed_claims(tmp_path, monkeypatch):
    import app.services.maintenance_scheduler as mod
    from app.services.connections import engine

    called: list[str] = []

    async def fake_admit():
        return []

    async def fake_sync():
        return None

    async def fake_prune(_self):
        return None

    monkeypatch.setattr(
        mod, "reconcile_timed_claims", lambda: called.append("reconcile") or 0
    )
    monkeypatch.setattr(mod, "admit_timed_occurrences", fake_admit)
    monkeypatch.setattr(engine, "sync_due_connections", fake_sync)
    monkeypatch.setattr(mod.MaintenanceScheduler, "_prune_gate_b_state", fake_prune)
    scheduler = mod.MaintenanceScheduler(
        state_path=tmp_path / "state.json", jobs=(), interval_seconds=60
    )

    await scheduler.start()
    await scheduler.stop()

    assert called == ["reconcile"]


@pytest.mark.asyncio
async def test_retention_runs_at_most_once_per_day(tmp_path, monkeypatch):
    import app.services.maintenance_scheduler as mod

    calls: list[str] = []

    class _Observations:
        def prune(self, days=30):
            calls.append("observations")
            return 0

    class _Timing:
        def prune_occurrences(self, days=30):
            calls.append("timing")
            return 0

    monkeypatch.setattr(
        "app.services.observation_intake.ObservationStore", _Observations
    )
    monkeypatch.setattr("app.services.timing.TimingStore", _Timing)
    scheduler = mod.MaintenanceScheduler(
        state_path=tmp_path / "state.json", jobs=(), interval_seconds=60
    )

    await scheduler._prune_gate_b_state()
    await scheduler._prune_gate_b_state()

    assert calls == ["observations", "timing"]


@pytest.mark.asyncio
async def test_the_retry_keeps_one_day_key_across_scheduler_and_shadow(tmp_path, monkeypatch):
    """The scheduler, `installation.owner_key` and the shadow spell one day key."""
    from datetime import date

    from app.services import installation, maintenance_shadow
    from app.services import maintenance_scheduler as mod

    async def run(skill_id, **params):
        raise RuntimeError("executor lost")

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    monkeypatch.setattr(installation, "uid", lambda: "host-a")
    job = mod.MaintenanceJob("flow_dedupe", "04:40", {}, retry_safe=True, authorized=True)
    scheduler = mod.MaintenanceScheduler(state_path=tmp_path / "state.json", jobs=(job,))
    expected = installation.owner_key("flow_dedupe", date(2026, 6, 21).isoformat())
    assert expected == "host-a:flow_dedupe:2026-06-21"

    await scheduler.run_due(datetime(2026, 6, 21, 4, 45))
    allowed = scheduler.status()["jobs"][0]["lost"]
    await scheduler.run_due(datetime(2026, 6, 21, 4, 48))
    after_retry = scheduler.status()["jobs"][0]["lost"]

    assert allowed["day_key"] == expected
    assert after_retry["day_key"] == expected
    assert after_retry["outcome"] == mod.OUTCOME_HELD
    shadow = maintenance_shadow.project(
        (job,),
        state=scheduler.state_snapshot(),
        now=datetime(2026, 6, 21, 4, 50),
        installation="host-a",
    )
    assert shadow["evaluations"][0]["owner_key"] == expected


@pytest.mark.asyncio
async def test_a_day_that_already_has_a_receipt_is_reconciled(tmp_path, monkeypatch):
    """A receipt for the same day key means the effect happened: nothing runs."""
    from app.services import maintenance_scheduler as mod

    calls: list[str] = []

    async def run(skill_id, **params):
        calls.append(skill_id)
        return {"success": True}

    monkeypatch.setattr(mod, "run_skill_by_id", run)
    job = mod.MaintenanceJob("backup", "03:00", {"type": "full"}, authorized=True)
    scheduler = mod.MaintenanceScheduler(state_path=tmp_path / "state.json", jobs=(job,))
    scheduler._state["last_success"] = {"backup": "2026-06-21T03:00:30"}

    verdict = mod.classify_lost(
        job, state=scheduler.state_snapshot(), now=datetime(2026, 6, 21, 3, 30)
    )
    record = scheduler.record_lost_outcome("backup", now=datetime(2026, 6, 21, 3, 30))
    ran = await scheduler.run_due(datetime(2026, 6, 21, 3, 35))

    assert verdict["outcome"] == mod.OUTCOME_RECONCILED
    assert verdict["ran_at"] == "2026-06-21T03:00:30"
    assert record["outcome"] == mod.OUTCOME_RECONCILED
    assert ran == []
    assert calls == []





@pytest.mark.asyncio
async def test_a_hold_survives_a_restart(tmp_path, monkeypatch):
    """The uncertain record is persisted, so a restart re-reads the same verdict."""
    from app.services import maintenance_scheduler as mod

    state_path = tmp_path / "state.json"
    job = mod.MaintenanceJob("backup", "03:00", {"type": "full"}, authorized=True)

    async def lost(skill_id, **params):
        raise RuntimeError("executor lost")

    monkeypatch.setattr(mod, "run_skill_by_id", lost)
    first = mod.MaintenanceScheduler(state_path=state_path, jobs=(job,))
    await first.run_due(datetime(2026, 6, 21, 3, 5))
    held = first.state_snapshot()["lost"]["backup"]

    async def unexpected(skill_id, **params):
        pytest.fail("a held day key must not run again")

    monkeypatch.setattr(mod, "run_skill_by_id", unexpected)
    restarted = mod.MaintenanceScheduler(state_path=state_path, jobs=(job,))

    assert restarted.status()["jobs"][0]["lost"] == held
    assert restarted.status()["jobs"][0]["lost"]["outcome"] == mod.OUTCOME_HELD
    assert restarted.status()["jobs"][0]["lost"]["reason"] == "executor-lost"
    assert await restarted.run_due(datetime(2026, 6, 21, 3, 30)) == []
