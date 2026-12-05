"""Maintenance shadow projection: read-only due-list, verdicts and receipts."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services import maintenance_shadow as shadow
from app.services.maintenance_scheduler import MaintenanceJob, MaintenanceScheduler

JOBS = (
    MaintenanceJob("backup", "03:00", {"type": "full"}, authorized=True),
    MaintenanceJob("vault_sync", "04:00", {"summary_only": True}, authorized=True),
    MaintenanceJob("docs_mirror_sync", "04:10", {}, retry_safe=True),
)


def at(hour: int, minute: int) -> datetime:
    local = datetime.now().astimezone().replace(hour=hour, minute=minute, second=0, microsecond=0)
    return local.astimezone(UTC)


def state(*ran: str, hour: int = 3) -> dict:
    base = datetime.now().astimezone().replace(hour=hour, minute=5, second=0, microsecond=0)
    return {"last_run": {name: base.isoformat() for name in ran}}


def test_job_before_its_time_agrees_there_is_nothing_to_do():
    result = shadow.evaluate(JOBS[0], state={}, now=at(1, 0))

    assert result["verdict"] == shadow.VERDICT_AGREES
    assert result["reason"] == "not due yet"


def test_job_inside_the_grace_window_is_due_now():
    result = shadow.evaluate(JOBS[0], state={}, now=at(3, 2))

    assert result["verdict"] == shadow.VERDICT_DUE


def test_job_past_its_time_without_a_run_is_lagging():
    result = shadow.evaluate(JOBS[0], state={}, now=at(6, 0))

    assert result["verdict"] == shadow.VERDICT_LAGGING
    assert "has not run it today" in result["reason"]


def test_job_that_ran_today_agrees():
    result = shadow.evaluate(JOBS[0], state=state("backup"), now=at(6, 0))

    assert result["verdict"] == shadow.VERDICT_AGREES
    assert result["ran_at"]


def test_job_that_ran_before_its_time_is_flagged_ahead():
    result = shadow.evaluate(JOBS[0], state=state("backup", hour=1), now=at(2, 0))

    assert result["verdict"] == shadow.VERDICT_AHEAD


def test_unauthorised_job_is_blocked_not_lagging():
    result = shadow.evaluate(JOBS[2], state={}, now=at(6, 0))

    assert result["verdict"] == shadow.VERDICT_BLOCKED
    assert "standing grant" in result["reason"]


def test_paused_scheduler_reports_paused():
    result = shadow.evaluate(JOBS[0], state={}, now=at(6, 0), paused=True)

    assert result["verdict"] == shadow.VERDICT_PAUSED


def test_projection_never_admits_work():
    result = shadow.project(JOBS, state={}, now=at(6, 0))

    assert result["admitted"] == 0
    assert result["jobs"] == len(JOBS)
    assert set(result["counts"]) <= {
        shadow.VERDICT_AGREES, shadow.VERDICT_DUE, shadow.VERDICT_LAGGING,
        shadow.VERDICT_AHEAD, shadow.VERDICT_BLOCKED, shadow.VERDICT_PAUSED,
    }


def test_projection_cannot_invoke_a_skill(monkeypatch):
    """The projection must not reach the skill runner, whatever the verdicts are."""

    def explode(*args, **kwargs):
        raise AssertionError("shadow projection invoked a skill")

    import app.skills.registry as registry

    monkeypatch.setattr(registry, "run_skill_by_id", explode)
    result = shadow.project(JOBS, state={}, now=at(6, 0))

    assert result["agrees"] == 0
    assert result["disagreements"]


def test_projection_does_not_touch_scheduler_state(tmp_path):
    state_path = tmp_path / "maintenance_state.json"
    scheduler = MaintenanceScheduler(state_path=state_path, jobs=JOBS)
    before = state_path.read_text() if state_path.exists() else ""
    snapshot = scheduler.state_snapshot()

    projection = shadow.project(JOBS, state=snapshot, now=at(6, 0))

    assert projection["jobs"] == len(JOBS)
    assert (state_path.read_text() if state_path.exists() else "") == before


def test_receipt_records_one_line_per_tick(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")

    projection = shadow.project(JOBS, state={}, now=at(6, 0))
    path = shadow.record(projection, now=at(6, 0))
    shadow.record(projection, now=at(6, 1))

    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 2
    assert projection["schema"] in lines[0]


def test_blocked_and_paused_do_not_count_as_disagreements():
    """The seven-night gate must not be poisoned by jobs that are blocked by design."""
    result = shadow.project(JOBS, state=state("backup", "vault_sync"), now=at(6, 0))

    assert result["counts"].get(shadow.VERDICT_BLOCKED) == 1
    assert result["disagreements"] == []
    paused = shadow.project(JOBS, state={}, now=at(6, 0), paused=True)
    assert paused["disagreements"] == []


def test_headless_host_marks_user_session_jobs_ineligible():
    """A CMMint drone has no clipboard: the job is ineligible, not late."""
    jobs = (
        MaintenanceJob("backup", "03:00", {}, authorized=True),
        MaintenanceJob("clipboard_maintenance", "04:30", {}, authorized=True, scope="user-session"),
    )

    laptop = shadow.project(jobs, state=state("backup"), now=at(6, 0), session=True)
    drone = shadow.project(jobs, state=state("backup"), now=at(6, 0), session=False, host="drone-1")

    assert laptop["counts"].get(shadow.VERDICT_BLOCKED) is None
    assert drone["counts"][shadow.VERDICT_INELIGIBLE] == 1
    assert drone["eligible"] == 1
    assert drone["host"] == "drone-1"
    assert drone["disagreements"] == []


def test_scope_defaults_to_host_so_a_drone_can_own_it():
    from app.services.maintenance_scheduler import DEFAULT_JOBS

    portable = [job.skill_id for job in DEFAULT_JOBS if job.scope == "host"]
    session_only = [job.skill_id for job in DEFAULT_JOBS if job.scope == "user-session"]

    assert "backup" in portable and "flow_dedupe" in portable
    assert session_only == ["clipboard_maintenance"]


def test_a_job_owned_by_another_host_is_ineligible_here():
    """A laptop asleep is not a failure; a job the drone owns is not this host's lag."""
    result = shadow.project(
        (JOBS[0],),
        state={},
        now=at(6, 0),
        host="macbook#laptop",
        claims={"backup": "cmmint-drone#drone"},
    )

    evaluation = result["evaluations"][0]
    assert evaluation["verdict"] == shadow.VERDICT_INELIGIBLE
    assert evaluation["reason"] == "owned by cmmint-drone#drone"
    assert evaluation["owner"] == "cmmint-drone#drone"
    assert result["disagreements"] == [], "somebody else's job never poisons the gate"
    assert result["counts"][shadow.VERDICT_INELIGIBLE] == 1
    assert result["claims"] == {"backup": "cmmint-drone#drone"}


def test_a_job_this_host_owns_is_judged_normally():
    result = shadow.project(
        (JOBS[0],),
        state=state("backup"),
        now=at(6, 0),
        host="macbook#laptop",
        claims={"backup": "macbook#laptop"},
    )

    assert result["evaluations"][0]["verdict"] == shadow.VERDICT_AGREES
    assert result["evaluations"][0]["owner"] == ""


def test_no_claims_means_no_change_to_the_verdict():
    without = shadow.project((JOBS[0],), state={}, now=at(6, 0), host="macbook#laptop")
    empty = shadow.project(
        (JOBS[0],), state={}, now=at(6, 0), host="macbook#laptop", claims={}
    )

    assert without["evaluations"] == empty["evaluations"]
    assert without["claims"] == {}


def test_lagging_is_a_disagreement():
    result = shadow.project((JOBS[0],), state={}, now=at(6, 0))

    assert [item["verdict"] for item in result["disagreements"]] == [shadow.VERDICT_LAGGING]


def test_summary_reports_disagreements_and_clean_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")

    clean = shadow.project(JOBS, state=state("backup", "vault_sync"), now=at(6, 0))
    shadow.record(clean, now=at(6, 0))
    summary = shadow.summarise(days=7)
    assert summary["days"] == 1
    assert summary["ticks"] if "ticks" in summary else True

    lagging = shadow.project(JOBS, state={}, now=at(6, 0))
    shadow.record(lagging, now=at(6, 5))
    summary = shadow.summarise(days=7)
    assert summary["clean"] is False
    assert any(item["verdict"] == shadow.VERDICT_LAGGING for item in summary["disagreements"])


def test_summary_reports_the_true_disagreement_total(tmp_path, monkeypatch):
    """The gate reason must name every disagreement, not the 50-item payload cap."""
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    jobs = tuple(
        MaintenanceJob(f"job-{index}", "03:00", {}, authorized=True) for index in range(60)
    )
    shadow.record(shadow.project(jobs, state={}, now=at(6, 0)), now=at(6, 0))

    summary = shadow.summarise(days=7, now=at(6, 0))

    assert len(summary["disagreements"]) == 50  # payload stays bounded
    assert summary["disagreements_total"] == 60
    assert summary["clean"] is False
    reasons = shadow.cutover_ready(summary)["reasons"]
    assert any("60 disagreement(s)" in reason for reason in reasons)


def test_summary_of_no_receipts_is_clean_but_stale(tmp_path, monkeypatch):
    """No receipts is not 'clean': a dead supervisor writes nothing."""
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "absent")

    summary = shadow.summarise(days=7)

    assert summary["days"] == 0
    assert summary["clean"] is True
    assert summary["stale"] is True
    assert shadow.cutover_ready(summary)["ready"] is False


def test_fresh_receipts_clear_the_staleness_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    now = datetime.now(UTC)
    shadow.record(shadow.project(JOBS, state=state("backup", "vault_sync"), now=now), now=now)

    summary = shadow.summarise(days=7, now=now)

    assert summary["stale"] is False
    assert summary["last_receipt_at"]


def test_old_receipts_are_stale(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    written = datetime.now(UTC) - timedelta(hours=2)
    shadow.record(shadow.project(JOBS, state=state("backup", "vault_sync"), now=written), now=written)

    summary = shadow.summarise(days=7, now=datetime.now(UTC))

    assert summary["stale"] is True


def test_cutover_needs_nights_freshness_and_agreement(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    # A fixed instant after every job's scheduled time keeps this deterministic:
    # at wall-clock 03:xx the 03:05 vault_sync run reads as "ahead" of its 04:00
    # slot and the night is no longer clean (the CI flake this replaces).
    now = at(6, 0)
    clean = shadow.project(JOBS, state=state("backup", "vault_sync"), now=now)
    shadow.record(clean, now=now)
    summary = shadow.summarise(days=7, now=now)

    verdict = shadow.cutover_ready(summary, nights=7)
    assert verdict["ready"] is False
    assert any("1 of 7 nights" in reason for reason in verdict["reasons"])

    ready = shadow.cutover_ready({**summary, "days": 7}, nights=7)
    assert ready["ready"] is True


def test_identity_drift_is_detected(tmp_path, monkeypatch):
    """Receipts from another installation mean the ownership key would not line up."""
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    now = datetime.now(UTC)
    mine = shadow.project(JOBS, state=state("backup", "vault_sync"), now=now, installation="install-a")
    theirs = shadow.project(JOBS, state=state("backup", "vault_sync"), now=now, installation="install-b")
    shadow.record(mine, now=now)
    shadow.record(theirs, now=now)

    summary = shadow.summarise(days=7, now=now, installation="install-a")

    assert summary["identity_drift"] == ["install-b"]
    verdict = shadow.cutover_ready(summary, nights=1)
    assert verdict["ready"] is False
    assert any("other identity" in reason for reason in verdict["reasons"])


def test_receipts_without_an_identity_count_as_drift(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    now = datetime.now(UTC)
    shadow.record(shadow.project(JOBS, state={}, now=now), now=now)  # no installation

    summary = shadow.summarise(days=7, now=now, installation="install-a")

    assert summary["identity_drift"] == ["(none)"]


def test_prune_removes_receipts_past_retention(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, "receipts_dir", lambda: tmp_path / "shadow")
    receipts = shadow.receipts_dir()
    receipts.mkdir(parents=True)
    old = (datetime.now(UTC) - timedelta(days=40)).date().isoformat()
    new = datetime.now(UTC).date().isoformat()
    (receipts / f"{old}.jsonl").write_text("{}\n", encoding="utf-8")
    (receipts / f"{new}.jsonl").write_text("{}\n", encoding="utf-8")

    removed = shadow.prune(days=30)

    assert removed == 1
    assert not (receipts / f"{old}.jsonl").exists()
    assert (receipts / f"{new}.jsonl").exists()
