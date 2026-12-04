"""Gate B milestone 2: durable timing adapter."""
from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import threading
from datetime import UTC, date, datetime, timedelta

import pytest

from app.services import identity
from app.services.timing import (
    STALE_CLAIM_SECONDS,
    Schedule,
    ScheduleError,
    TimingStore,
    admit_due,
    load_schedules,
    normalise_correlation_id,
    occurrence_id_for,
    plan_calendar_window,
    resolve_local,
)
from app.services.workflow_manager import WorkflowManager


def _store(tmp_path) -> TimingStore:
    return TimingStore(tmp_path / "timing.db")


def _calendar(**overrides) -> Schedule:
    values = {
        "schedule_id": "s-1",
        "workflow_id": "wf-1",
        "owner": "alice",
        "kind": "calendar",
        "timezone": "UTC",
        "local_time": "09:00",
    }
    values.update(overrides)
    return Schedule(**values)


def _delay(seconds: int = 60, **overrides) -> Schedule:
    values = {
        "schedule_id": "s-delay",
        "workflow_id": "wf-1",
        "owner": "alice",
        "kind": "delay",
        "delay_seconds": seconds,
    }
    values.update(overrides)
    return Schedule(**values)


def _manager(tmp_path, monkeypatch):
    manager = WorkflowManager()
    manager._db_path = tmp_path / "workflows.db"
    manager._init_db()
    manager.create_workflow(
        "wf-1",
        "Workflow",
        [{"type": "skill", "skill_id": "local", "params": {}}],
        owner="alice",
    )
    monkeypatch.setattr(
        identity,
        "get_full_identity",
        lambda: {
            "authenticated": True,
            "active_profile_id": "alice",
            "active_profile": {"id": "alice", "role": "developer"},
        },
    )
    return manager


@pytest.fixture(autouse=True)
def _fake_skill(monkeypatch):
    from app.skills import registry

    async def fake_run(skill_id, **_kwargs):
        return {"success": True, "skill_id": skill_id}

    monkeypatch.setattr(registry, "run_skill_by_id", fake_run)


def test_resolve_local_skips_gaps_and_picks_the_first_ambiguous_occurrence():
    noon = resolve_local(date(2026, 11, 27), "09:00", "UTC")
    assert noon == datetime(2026, 11, 27, 9, 0, tzinfo=UTC)

    # 02:30 does not exist on the US spring-forward date.
    assert resolve_local(date(2026, 3, 8), "02:30", "America/New_York") is None

    ambiguous = resolve_local(date(2026, 11, 1), "01:30", "America/New_York")
    assert ambiguous is not None
    assert ambiguous.utcoffset() == timedelta(hours=-4)


def test_calendar_occurrence_identity_is_stable(tmp_path):
    store = _store(tmp_path)
    schedule = _calendar()
    store.upsert_schedule(schedule)

    first = store.plan_calendar(schedule, date(2026, 11, 27))
    second = store.plan_calendar(schedule, date(2026, 11, 27))

    expected = occurrence_id_for(
        "s-1", 1, datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
    )
    assert first == second == expected
    occurrence = store.get_occurrence(first)
    assert occurrence["due_at"] == "2026-11-27T09:00:00+00:00"
    assert occurrence["status"] == "pending"


def test_occurrences_are_listed_newest_first_and_bounded(tmp_path):
    store = _store(tmp_path)
    schedule = _calendar()
    store.upsert_schedule(schedule)
    for day in (date(2026, 11, 26), date(2026, 11, 27), date(2026, 11, 28)):
        store.plan_calendar(schedule, day)

    rows = store.list_occurrences("s-1")
    assert [row["due_at"] for row in rows] == [
        "2026-11-28T09:00:00+00:00",
        "2026-11-27T09:00:00+00:00",
        "2026-11-26T09:00:00+00:00",
    ]

    assert len(store.list_occurrences("s-1", limit=2)) == 2
    assert store.list_occurrences("s-1", limit=0)  # clamped, never empty by request
    assert store.list_occurrences("missing") == []
    assert [row["schedule_id"] for row in store.list_schedules()] == ["s-1"]


def test_an_obsolete_revision_is_never_claimed(tmp_path):
    store = _store(tmp_path)
    store.upsert_schedule(_calendar())
    old = store.plan_calendar(_calendar(), date(2026, 11, 27))

    revised = _calendar(revision=2, local_time="10:00")
    store.upsert_schedule(revised)
    new = store.plan_calendar(revised, date(2026, 11, 27))

    at_0930 = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    assert store.claim_due(now=at_0930) == []
    assert store.get_occurrence(old)["status"] == "pending"

    at_1000 = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    assert [row["occurrence_id"] for row in store.claim_due(now=at_1000)] == [new]


def test_a_missed_window_is_receipted_not_run(tmp_path):
    store = _store(tmp_path)
    schedule = _calendar()
    store.upsert_schedule(schedule)
    occurrence = store.plan_calendar(schedule, date(2026, 11, 27))

    late = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    assert store.claim_due(now=late, grace_seconds=300) == []

    stored = store.get_occurrence(occurrence)
    assert stored["status"] == "missed"
    assert stored["reason"] == "missed-window"


def test_overlapping_occurrences_are_skipped(tmp_path):
    store = _store(tmp_path)
    schedule = _delay(seconds=10)
    store.upsert_schedule(schedule)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    first = store.plan_delay(schedule, now=base)
    second = store.plan_delay(schedule, now=base + timedelta(seconds=20))

    claimed = store.claim_due(now=base + timedelta(seconds=60))

    assert [row["occurrence_id"] for row in claimed] == [first]
    assert store.get_occurrence(second)["status"] == "skipped"
    assert store.get_occurrence(second)["reason"] == "overlap"


def test_reconcile_returns_claims_to_pending(tmp_path):
    store = _store(tmp_path)
    schedule = _delay(seconds=10)
    store.upsert_schedule(schedule)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    occurrence = store.plan_delay(schedule, now=base)

    store.claim_due(now=base + timedelta(seconds=30))
    assert store.get_occurrence(occurrence)["status"] == "claimed"

    assert store.reconcile() == 1
    assert store.get_occurrence(occurrence)["status"] == "pending"
    assert [row["occurrence_id"] for row in store.claim_due(now=base + timedelta(seconds=30))] == [
        occurrence
    ]


def test_disabled_schedule_is_not_claimed(tmp_path):
    store = _store(tmp_path)
    schedule = _delay(seconds=10, enabled=False)
    store.upsert_schedule(schedule)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    occurrence = store.plan_delay(schedule, now=base)

    assert store.claim_due(now=base + timedelta(seconds=30)) == []
    assert store.get_occurrence(occurrence)["status"] == "pending"


@pytest.mark.asyncio
async def test_admission_is_deterministic_and_idempotent(tmp_path, monkeypatch):
    store = _store(tmp_path)
    manager = _manager(tmp_path, monkeypatch)
    schedule = _delay(seconds=10)
    store.upsert_schedule(schedule)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    occurrence = store.plan_delay(schedule, now=base)

    from app.flow import workflow_api

    def unexpected_manager():
        pytest.fail("Scheduled runs must log through their admission manager")

    monkeypatch.setattr(workflow_api, "get_workflow_manager", unexpected_manager)
    first = await admit_due(store, manager, now=base + timedelta(seconds=30))

    assert first[0]["status"] == "admitted"
    run_id = first[0]["run_id"]
    assert store.get_occurrence(occurrence)["status"] == "completed"
    assert store.get_occurrence(occurrence)["run_id"] == run_id
    assert manager.get_run(run_id, owner="alice")["status"] == "completed"

    # Emulate a crash after admission but before the occurrence was marked done.
    with sqlite3.connect(store._db_path) as conn:
        conn.execute(
            "UPDATE occurrence SET status='claimed', run_id=NULL WHERE occurrence_id=?",
            (occurrence,),
        )
    assert store.reconcile(now=base + timedelta(seconds=30)) == 1
    replay = await admit_due(store, manager, now=base + timedelta(seconds=30))

    assert replay[0]["run_id"] == run_id
    assert replay[0]["deduplicated"] is True
    assert len(manager.get_all_runs(owner="alice")) == 1



def _planned_burst(store: TimingStore, *, count: int = 25, base: datetime | None = None) -> datetime:
    """Plan ``count`` due occurrences, one per schedule, all due within seconds."""
    moment = base or datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    for index in range(count):
        schedule = _delay(seconds=10, schedule_id=f"s-{index:02d}")
        store.upsert_schedule(schedule, now=moment)
        store.plan_delay(schedule, now=moment)
    return moment + timedelta(seconds=30)


def _run_id_for(occurrence_id: str) -> str:
    return "run-" + hashlib.sha256(occurrence_id.encode("utf-8")).hexdigest()[:10]


@pytest.mark.asyncio
async def test_a_burst_of_wakeups_admits_one_run_per_occurrence(tmp_path, monkeypatch):
    """Several wakeups at once still admit exactly one run per occurrence id."""
    store = _store(tmp_path)
    manager = _manager(tmp_path, monkeypatch)
    at = _planned_burst(store)

    burst = await asyncio.gather(*[admit_due(store, manager, now=at) for _ in range(5)])
    repeated = await admit_due(store, manager, now=at)

    admitted = [item for batch in burst for item in batch if item["status"] == "admitted"]
    assert len(admitted) == 25
    assert repeated == []
    assert len({item["run_id"] for item in admitted}) == 25
    assert len(manager.get_all_runs(owner="alice")) == 25
    rows = store.list_occurrences(limit=50)
    assert [row["status"] for row in rows] == ["completed"] * 25
    assert len({row["run_id"] for row in rows}) == 25


@pytest.mark.asyncio
async def test_a_freeze_longer_than_the_claim_limit_drains_across_wakeups(tmp_path, monkeypatch):
    """A backlog larger than one claim pass drains 10/10/5 and then stops."""
    store = _store(tmp_path)
    manager = _manager(tmp_path, monkeypatch)
    at = _planned_burst(store)

    batches = []
    for _ in range(4):
        results = await admit_due(store, manager, now=at, limit=10)
        batches.append(len(results))

    assert batches == [10, 10, 5, 0]
    assert len(manager.get_all_runs(owner="alice")) == 25
    assert {row["status"] for row in store.list_occurrences(limit=50)} == {"completed"}


def test_two_wakers_cannot_claim_the_same_occurrence(tmp_path):
    """The reproduced race: two connections claiming the same rows must be disjoint."""
    store = _store(tmp_path)
    at = _planned_burst(store)
    claimed: list[str] = []
    lock = threading.Lock()

    def waker() -> None:
        waker_store = TimingStore(tmp_path / "timing.db")
        while True:
            rows = waker_store.claim_due(now=at, limit=5)
            if not rows:
                return
            with lock:
                claimed.extend(row["occurrence_id"] for row in rows)

    threads = [threading.Thread(target=waker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert len(claimed) == 25
    assert len(set(claimed)) == 25


@pytest.mark.asyncio
async def test_a_stale_claim_is_reconciled_through_the_ledger(tmp_path, monkeypatch):
    """A wakeup lost after its claim is reconciled on the next tick, not lost."""
    store = _store(tmp_path)
    manager = _manager(tmp_path, monkeypatch)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    settled_schedule = _delay(seconds=10, schedule_id="s-settled")
    pending_schedule = _delay(seconds=10, schedule_id="s-pending")
    store.upsert_schedule(settled_schedule)
    store.plan_delay(settled_schedule, now=base)
    store.upsert_schedule(pending_schedule)
    store.plan_delay(pending_schedule, now=base + timedelta(seconds=1))

    claims = store.claim_due(now=base + timedelta(seconds=30))
    assert len(claims) == 2
    by_schedule = {claim["schedule_id"]: claim["occurrence_id"] for claim in claims}
    settled = by_schedule["s-settled"]
    pending = by_schedule["s-pending"]
    # The settled effect finished before its wakeup died: the receipt is durable.
    manager.save_run(
        run_id=_run_id_for(settled),
        workflow_id="wf-1",
        workflow_name="Workflow",
        started_at=base.isoformat(),
        finished_at=(base + timedelta(seconds=20)).isoformat(),
        status="completed",
        steps=[],
        owner="alice",
    )

    later = base + timedelta(minutes=16)
    assert later - base > timedelta(seconds=STALE_CLAIM_SECONDS)
    results = await admit_due(store, manager, now=later, grace_seconds=3600)
    by_occurrence = {item["occurrence_id"]: item for item in results}

    assert by_occurrence[settled]["deduplicated"] is True
    assert store.get_occurrence(settled)["run_id"] == _run_id_for(settled)
    assert by_occurrence[pending]["status"] == "admitted"
    assert "deduplicated" not in by_occurrence[pending]
    assert len(manager.get_all_runs(owner="alice")) == 2
    assert store.get_occurrence(pending)["status"] == "completed"


def test_a_stale_claim_past_the_grace_window_is_receipted_not_abandoned(tmp_path):
    """Released and then receipted as missed: the row never stays 'claimed' forever."""
    store = _store(tmp_path)
    schedule = _delay(seconds=10)
    store.upsert_schedule(schedule)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    occurrence = store.plan_delay(schedule, now=base)
    claimed = store.claim_due(now=base + timedelta(seconds=15))
    assert [row["occurrence_id"] for row in claimed] == [occurrence]

    assert store.claim_due(now=base + timedelta(minutes=16)) == []
    row = store.get_occurrence(occurrence)
    assert row["status"] == "missed"
    assert row["reason"] == "missed-window"


@pytest.mark.asyncio
async def test_an_interrupted_run_makes_the_occurrence_uncertain(tmp_path, monkeypatch):
    """Executor loss is uncertain: the occurrence is reconciled, never replayed."""
    store = _store(tmp_path)
    manager = _manager(tmp_path, monkeypatch)
    schedule = _delay(seconds=10)
    store.upsert_schedule(schedule)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    occurrence = store.plan_delay(schedule, now=base)
    run_id = _run_id_for(occurrence)
    manager.start_run(
        run_id=run_id,
        workflow_id="wf-1",
        workflow_name="Workflow",
        started_at=base.isoformat(),
        owner="alice",
    )
    assert manager.recover_interrupted_runs() == 1

    results = await admit_due(
        store, manager, now=base + timedelta(seconds=30), cronova_run="cronova-9:3"
    )

    assert results[0]["status"] == "uncertain"
    assert results[0]["reason"] == "executor-lost"
    assert results[0]["reconciled"] is True
    row = store.get_occurrence(occurrence)
    assert row["status"] == "uncertain"
    assert row["reason"] == "executor-lost"
    assert row["run_id"] == run_id
    assert len(manager.get_all_runs(owner="alice")) == 1  # no replay
    # Uncertain is operator evidence, so retention leaves it alone.
    assert store.prune_occurrences(days=1, now=base + timedelta(days=90)) == 0
    assert store.get_occurrence(occurrence)["status"] == "uncertain"


@pytest.mark.asyncio
async def test_cronova_run_is_recorded_beside_the_run_receipt(tmp_path, monkeypatch):
    store = _store(tmp_path)
    manager = _manager(tmp_path, monkeypatch)
    schedule = _delay(seconds=10)
    store.upsert_schedule(schedule)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    occurrence = store.plan_delay(schedule, now=base)

    results = await admit_due(
        store, manager, now=base + timedelta(seconds=30), cronova_run="cronova-7:run-42"
    )

    row = store.get_occurrence(occurrence)
    assert row["run_id"] == results[0]["run_id"]
    assert row["cronova_run"] == "cronova-7:run-42"
    assert normalise_correlation_id("cronova-7:run-42") == "cronova-7:run-42"
    assert normalise_correlation_id(" has spaces/slashes ") is None
    assert normalise_correlation_id("x" * 129) is None
    assert normalise_correlation_id("") is None
    assert normalise_correlation_id(None) is None


def test_occurrence_table_migrates_to_carry_the_cronova_run_id(tmp_path):
    """An existing ledger upgrades in place; old rows stay readable."""
    path = tmp_path / "timing.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE occurrence (
                occurrence_id TEXT PRIMARY KEY,
                schedule_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                due_at TEXT NOT NULL,
                status TEXT NOT NULL,
                run_id TEXT,
                reason TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO occurrence VALUES (
                'occ-old', 's-1', 1, '2026-11-26T09:00:00+00:00', 'completed',
                'run-old', NULL, '2026-11-26T09:00:00+00:00', '2026-11-26T09:00:01+00:00'
            );
            """
        )

    store = TimingStore(path)

    row = store.get_occurrence("occ-old")
    assert row["status"] == "completed"
    assert row["run_id"] == "run-old"
    assert row["cronova_run"] is None
    store.mark_uncertain("occ-old", "executor-lost", cronova_run="cronova-1")
    assert store.get_occurrence("occ-old")["cronova_run"] == "cronova-1"


def test_prune_removes_finished_occurrences_only(tmp_path):
    store = _store(tmp_path)
    schedule = _delay(seconds=10)
    store.upsert_schedule(schedule)
    base = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    finished = store.plan_delay(schedule, now=base)
    store.claim_due(now=base + timedelta(seconds=30))
    store.complete(finished, "run-1")
    pending = store.plan_delay(schedule, now=base + timedelta(days=2))

    removed = store.prune_occurrences(days=30, now=base + timedelta(days=40))

    assert removed == 1
    assert store.get_occurrence(finished) is None
    assert store.get_occurrence(pending) is not None


def test_load_schedules_reads_reviewed_config(tmp_path):
    import json

    path = tmp_path / "schedules.json"
    path.write_text(
        json.dumps(
            {
                "schedules": [
                    {
                        "schedule_id": "s-1",
                        "workflow_id": "wf-1",
                        "owner": "alice",
                        "kind": "calendar",
                        "timezone": "UTC",
                        "local_time": "09:00",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    schedules = load_schedules(path)

    assert [schedule.schedule_id for schedule in schedules] == ["s-1"]
    assert schedules[0].owner == "alice"


def test_missing_schedule_file_means_none_configured(tmp_path):
    assert load_schedules(tmp_path / "absent.json") == []


def test_invalid_schedule_config_is_rejected(tmp_path):
    import json

    path = tmp_path / "schedules.json"
    path.write_text(json.dumps({"schedules": [{"workflow_id": "wf-1"}]}), encoding="utf-8")

    with pytest.raises(ScheduleError):
        load_schedules(path)


def test_calendar_window_plans_each_day_once(tmp_path):
    store = _store(tmp_path)
    schedule = _calendar()
    now = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)

    first = plan_calendar_window(store, [schedule], now=now, days=2)
    second = plan_calendar_window(store, [schedule], now=now, days=2)

    assert first == second
    assert len(first) == 2

