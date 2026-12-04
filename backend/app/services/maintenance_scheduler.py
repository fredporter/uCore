from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.core.logging import log
from app.core.settings import settings
from app.services.host_ledger import OUTCOME_HELD_OVERSEAS, Claim, HostLedger
from app.services.installation import host_id as installation_host_id
from app.services.installation import owner_key as installation_owner_key
from app.services.installation import uid as installation_uid
from app.services.timing import REASON_EXECUTOR_LOST
from app.skills.registry import run_skill_by_id


@dataclass(frozen=True)
class MaintenanceJob:
    skill_id: str
    time_hhmm: str
    params: dict
    retry_safe: bool = False
    timeout_seconds: float = 300
    # Standing grant for unattended execution. A job that writes owner data must
    # opt in explicitly; the skill confirmation gate is never bypassed globally.
    authorized: bool = False
    #: Where this job is meaningful. ``host`` runs on any machine uCore runs on and
    #: acts on that host's data, so a laptop and an always-on CMMint drone are both
    #: valid owners. ``user-session`` needs a logged-in human (clipboard capture) and
    #: is meaningless on a headless drone. ``macos`` needs macOS-only APIs. Ownership
    #: still has to resolve to exactly one host at a time; scope only says where a job
    #: is *eligible* to run.
    scope: str = "host"


#: Scopes a job may declare.
JOB_SCOPES = frozenset({"host", "user-session", "macos"})

#: What an uncertain outcome may do next, in the vocabulary of the day key.
OUTCOME_RECONCILED = "reconciled"
OUTCOME_RETRY = "retry-allowed"
OUTCOME_HELD = "held-uncertain"

#: One retry per day key. The day key protects the *effect*; this bounds the attempts,
#: so a job whose first attempt may have applied its effect is not replayed in a loop.
LOST_RETRY_BUDGET = 1


def _local_day(now: datetime) -> str:
    """The local calendar day, which is the unit ownership is expressed in."""
    moment = now.astimezone() if now.tzinfo else now
    return moment.date().isoformat()


def _ran_on(state: dict, skill_id: str, day: str) -> str:
    """The day-stamped run the owner recorded for this job today, or ''."""
    for key in ("last_run", "last_success"):
        recorded = (state.get(key) or {}).get(skill_id)
        if not recorded:
            continue
        try:
            stamp = datetime.fromisoformat(str(recorded))
        except ValueError:
            continue
        if _local_day(stamp) == day:
            return stamp.isoformat()
    return ""


def classify_lost(
    job: MaintenanceJob,
    *,
    state: dict,
    now: datetime,
    installation: str = "",
) -> dict:
    """Decide what an uncertain outcome means for this job today. Pure.

    A receipt for the same day key means the effect already happened, so the job is
    reconciled and nothing runs. A retry-safe job with the day's retry budget unspent
    may retry once under the *same* day key. Anything else is held for an operator:
    replaying an interrupted backup is worse than a late one.
    """
    day = _local_day(now)
    key = installation_owner_key(job.skill_id, day, installation=installation or None)
    record = (state.get("lost") or {}).get(job.skill_id) or {}
    same_day = record.get("day") == day
    retries = int(record.get("retries") or 0) if same_day else 0
    ran_at = _ran_on(state, job.skill_id, day)
    if ran_at or (same_day and record.get("outcome") == OUTCOME_RECONCILED):
        outcome = OUTCOME_RECONCILED
    elif job.retry_safe and retries < LOST_RETRY_BUDGET:
        outcome = OUTCOME_RETRY
    else:
        outcome = OUTCOME_HELD
    return {
        "skill_id": job.skill_id,
        "day": day,
        "day_key": key,
        "outcome": outcome,
        "reason": REASON_EXECUTOR_LOST,
        "retry_safe": job.retry_safe,
        "retries": retries,
        "retry_budget": LOST_RETRY_BUDGET,
        "ran_at": ran_at,
    }


DEFAULT_JOBS = (
    MaintenanceJob("backup", "03:00", {"type": "full"}, authorized=True),
    MaintenanceJob(
        "vault_sync",
        "04:00",
        {"summary_only": True},
        authorized=True,
    ),
    MaintenanceJob(
        "tasker_sync",
        "04:05",
        {
            "db": "database",
            "board": "inbox",
        },
        authorized=True,
    ),
    MaintenanceJob("docs_mirror_sync", "04:10", {}, retry_safe=True, authorized=True),
    MaintenanceJob(
        "brain_sync",
        "04:15",
        {
            "hours": 24,
            "limit": 20,
            "include_spool": True,
            "include_vault_activity": True,
        },
        authorized=True,
    ),
    MaintenanceJob(
        "clipboard_maintenance",
        "04:30",
        {"capture_current": True},
        authorized=True,
        scope="user-session",
    ),
    MaintenanceJob(
        "spool_prune",
        "04:35",
        {"max_age_days": 14, "archive_completed_tasks": True},
        authorized=True,
    ),
    MaintenanceJob(
        "flow_dedupe",
        "04:40",
        {"tasks": True, "activities": True, "window_hours": 24},
        authorized=True,
    ),
    MaintenanceJob(
        "spool_compact",
        "04:45",
        {"apply": True, "detangle": True},
        authorized=True,
    ),
    MaintenanceJob("engineering_reconcile", "04:50", {}, retry_safe=True, authorized=True),
)


_scheduler: MaintenanceScheduler | None = None


def get_maintenance_scheduler() -> MaintenanceScheduler | None:
    return _scheduler


def _system_context():
    """The OS scheduler acts on owner data under its own standing grant."""
    from app.services.execution_authority import build_context

    return build_context(
        lane="maintenance",
        surface="maintenance-scheduler",
        owner="system",
        role="owner",
    )


async def admit_timed_occurrences(*, cronova_run: str | None = None) -> list[dict]:
    """Admit due timing occurrences through the Gate A run contract.

    ``cronova_run`` is the caller's Cronova run id, recorded beside the uFlow receipt
    so an operator can join the two logs without guessing.
    """
    try:
        from app.flow.workflow_api import get_workflow_manager
        from app.services.timing import (
            TimingStore,
            admit_due,
            load_schedules,
            plan_calendar_window,
        )

        store = TimingStore()
        plan_calendar_window(store, load_schedules())
        results = await admit_due(
            store, get_workflow_manager(), cronova_run=cronova_run
        )
    except Exception as exc:
        log.warning("Timed admission failed: %s", exc)
        return []
    if results:
        log.info("Timed admission: %d occurrence(s)", len(results))
    return results


def reconcile_timed_claims() -> int:
    """Return interrupted claims to pending when the service starts."""
    try:
        from app.services.timing import TimingStore

        return TimingStore().reconcile()
    except Exception as exc:
        log.warning("Timing reconciliation failed: %s", exc)
        return 0


def set_maintenance_scheduler(
    scheduler: MaintenanceScheduler | None,
) -> None:
    global _scheduler
    _scheduler = scheduler


class MaintenanceScheduler:
    def __init__(
        self,
        *,
        state_path: Path | None = None,
        jobs: tuple[MaintenanceJob, ...] = DEFAULT_JOBS,
        interval_seconds: int = 60,
        ledger: HostLedger | None = None,
        host: str = "",
    ) -> None:
        self.state_path = state_path or (settings.data_dir / "maintenance_state.json")
        self.jobs = jobs
        self.interval_seconds = max(15, int(interval_seconds))
        self._state = self._load_state()
        self._task: asyncio.Task | None = None
        self._run_lock = asyncio.Lock()
        # Ownership is per host, so the ledger lives beside the scheduler's own state
        # rather than in a second configured location. ``host`` lets a drill pretend
        # to be the other machine without changing the environment.
        self._ledger = ledger
        self._host = (host or "").strip()

    def host_id(self) -> str:
        """This scheduler's host identity; empty when the installation is unnamed."""
        return self._host or installation_host_id()

    def _ledger_store(self) -> HostLedger:
        if self._ledger is None:
            self._ledger = HostLedger(self.state_path.parent / "ownership.db")
        return self._ledger

    def claim(self, job: MaintenanceJob, now: datetime) -> Claim:
        """Ask the ledger whether this host may run this job today."""
        return self._ledger_store().admit(
            job.skill_id,
            _local_day(now),
            host=self.host_id(),
            installation=installation_uid(),
            now=now,
        )

    def _load_state(self) -> dict:
        if not self.state_path.exists():
            return {"last_run": {}, "last_result": {}, "started_at": None}
        try:
            import json

            with self.state_path.open("r", encoding="utf-8") as f:
                state = json.load(f)
                if not isinstance(state, dict):
                    raise ValueError("Invalid maintenance state")
                for key in ("last_run", "last_result", "last_success", "attempts", "lost", "claims"):
                    if not isinstance(state.get(key, {}), dict):
                        state[key] = {}
                return state
        except Exception:
            return {"last_run": {}, "last_result": {}, "started_at": None}

    def _save_state(self) -> None:
        import json

        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self._state, indent=2, sort_keys=True), encoding="utf-8")
        temporary.replace(self.state_path)

    def state_snapshot(self) -> dict:
        """Read-only copy of the persisted state, for shadow comparison."""
        return {
            "last_run": dict(self._state.get("last_run") or {}),
            "last_success": dict(self._state.get("last_success") or {}),
            "last_result": dict(self._state.get("last_result") or {}),
            "attempts": dict(self._state.get("attempts") or {}),
            "lost": dict(self._state.get("lost") or {}),
            "claims": dict(self._state.get("claims") or {}),
        }

    def _lost_record(self, skill_id: str) -> dict:
        record = (self._state.get("lost") or {}).get(skill_id)
        return dict(record) if isinstance(record, dict) else {}

    def record_lost_outcome(
        self,
        skill_id: str,
        *,
        reason: str = REASON_EXECUTOR_LOST,
        now: datetime | None = None,
        installation: str = "",
    ) -> dict:
        """Record an uncertain outcome and decide what happens to the day key.

        The record is keyed by installation, job and day, so a restart reads the same
        verdict instead of guessing, and ``status()`` can name the reason instead of
        leaving an unexplained skip.
        """
        job = next((item for item in self.jobs if item.skill_id == skill_id), None)
        if job is None:
            raise KeyError(skill_id)
        moment = now or datetime.now()
        verdict = classify_lost(
            job, state=self._state, now=moment, installation=installation
        )
        record = {
            "skill_id": skill_id,
            "day": verdict["day"],
            "day_key": verdict["day_key"],
            "installation": installation,
            "outcome": verdict["outcome"],
            "reason": reason,
            "retries": verdict["retries"],
            "retry_budget": verdict["retry_budget"],
            "ran_at": verdict["ran_at"],
            "at": moment.isoformat(),
        }
        self._state.setdefault("lost", {})[skill_id] = record
        self._save_state()
        log.warning(
            "Maintenance job uncertain: %s (%s) day_key=%s",
            skill_id,
            verdict["outcome"],
            verdict["day_key"],
        )
        return record

    def status(self) -> dict:
        return {
            "status": "running" if self._task and not self._task.done() else "stopped",
            "jobs": [
                {
                    "skill_id": job.skill_id,
                    "time": job.time_hhmm,
                    "params": job.params,
                    "authorized": job.authorized,
                    "last_success": self._state.get("last_success", {}).get(job.skill_id),
                    "attempt": self._state.get("attempts", {}).get(job.skill_id, {}),
                    "last_run": self._state.get("last_run", {}).get(
                        job.skill_id,
                    ),
                    "last_result": self._state.get("last_result", {}).get(
                        job.skill_id,
                    ),
                    "lost": self._lost_record(job.skill_id) or None,
                }
                for job in self.jobs
            ],
            "started_at": self._state.get("started_at"),
            "interval_seconds": self.interval_seconds,
        }

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._state["started_at"] = datetime.now().isoformat()
        self._save_state()
        reconcile_timed_claims()
        self._task = asyncio.create_task(self.run_forever())
        log.info("Maintenance scheduler started with %d jobs", len(self.jobs))

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        self._task = None
        log.info("Maintenance scheduler stopped")

    async def run_forever(self) -> None:
        while True:
            await self.run_cycle()
            await asyncio.sleep(self.interval_seconds)

    async def run_cycle(self) -> list[dict]:
        """One maintenance cycle: scheduled jobs, connections, due runs, retention."""
        ran: list[dict] = []
        try:
            ran = await self.run_due()
        except Exception as exc:
            log.warning("Scheduled jobs failed: %s", exc)
        try:
            from app.services.connections.engine import sync_due_connections

            await sync_due_connections()
        except Exception as exc:
            log.warning("Connection sync failed: %s", exc)
        await admit_timed_occurrences()
        await self._prune_gate_b_state()
        return ran

    async def _prune_gate_b_state(self) -> None:
        today = datetime.now(UTC).date().isoformat()
        if self._state.get("last_prune") == today:
            return
        try:
            from app.services import maintenance_shadow
            from app.services.observation_intake import ObservationStore
            from app.services.timing import TimingStore

            removed = ObservationStore().prune() + TimingStore().prune_occurrences()
            # Shadow receipts grow ~3 MB/day at a minute cadence; keep the window
            # rather than the archive.
            removed += maintenance_shadow.prune()
        except Exception as exc:
            log.warning("Gate B retention failed: %s", exc)
            return
        self._state["last_prune"] = today
        self._save_state()
        if removed:
            log.info("Pruned %d expired Gate B records", removed)

    async def run_due(self, now: datetime | None = None) -> list[dict]:
        # Manual recovery and the timer share one execution lane.
        async with self._run_lock:
            return await self._run_due(now or datetime.now())

    async def _run_due(self, now: datetime) -> list[dict]:
        ran: list[dict] = []
        for job in self.jobs:
            if not self._is_due(job, now):
                continue
            ran.append(await self._execute_job(job, now))
        return ran

    async def run_once(self, skill_id: str) -> dict:
        job = next((job for job in self.jobs if job.skill_id == skill_id), None)
        if job is None:
            raise KeyError(skill_id)
        if self._run_lock.locked():
            raise RuntimeError("Maintenance is already running. Try again shortly.")
        async with self._run_lock:
            return await self._execute_job(job, datetime.now(), manual=True)

    def _hold_for_another_host(
        self, job: MaintenanceJob, day: str, now: datetime
    ) -> dict | None:
        """Refuse a job another host already owns today. Returns the refusal, or None.

        A laptop waking while the drone owns the night must not replay it: the damage
        is not a duplicate receipt, it is a second full backup. The refusal is
        recorded under ``claims`` so the ops view can name the owner instead of
        showing an unexplained skip, and the ``lost`` day-key machinery is untouched.
        """
        host = self.host_id()
        claim = self.claim(job, now)
        if not claim.owner or claim.owner == host:
            # No unresolved identity, a fresh claim, or a re-attach by the owner
            # itself. Only a *different* host turns the job away.
            return None
        record = {
            "skill_id": job.skill_id,
            "day": day,
            "day_key": claim.day_key,
            "owner_key": claim.owner_key,
            "owner": claim.owner,
            "outcome": OUTCOME_HELD_OVERSEAS,
            "at": now.isoformat(),
        }
        self._state.setdefault("claims", {})[job.skill_id] = record
        self._save_state()
        log.info(
            "Maintenance job held overseas: %s owned by %s (day_key=%s)",
            job.skill_id,
            claim.owner,
            claim.day_key,
        )
        return {
            "skill_id": job.skill_id,
            "outcome": OUTCOME_HELD_OVERSEAS,
            "owner": claim.owner,
            "day_key": claim.day_key,
            "owner_key": claim.owner_key,
            "result": {
                "success": False,
                "held_by": claim.owner,
                "error": f"owned by {claim.owner}",
            },
        }

    async def _execute_job(self, job: MaintenanceJob, now: datetime, *, manual: bool = False) -> dict:
        day = _local_day(now)
        if not manual:
            held = self._hold_for_another_host(job, day, now)
            if held is not None:
                return held
        attempt = self._state.setdefault("attempts", {}).get(job.skill_id, {})
        count = attempt.get("count", 0) if attempt.get("date") == day else 0
        # A retry under an uncertain day key spends the day's retry budget before it
        # runs, so a second loss is held rather than replayed again.
        lost = self._lost_record(job.skill_id)
        retrying = (
            not manual
            and lost.get("day") == day
            and lost.get("outcome") == OUTCOME_RETRY
        )
        if retrying:
            lost["retries"] = int(lost.get("retries") or 0) + 1
            self._state.setdefault("lost", {})[job.skill_id] = lost
        # Persist the attempt before execution so restart cannot loop forever.
        self._state["attempts"][job.skill_id] = {
            "date": day,
            "count": count + 1,
            "next_retry": (now + timedelta(minutes=2**min(count, 2))).isoformat(),
        }
        self._save_state()
        params = dict(job.params)
        authorized = manual or job.authorized
        uncertain = False
        try:
            result = await asyncio.wait_for(
                run_skill_by_id(
                    job.skill_id,
                    execution_authorized=authorized,
                    context=_system_context(),
                    **params,
                ),
                timeout=job.timeout_seconds,
            )
        except Exception as exc:
            # A timeout or an exception after the skill started means the effect may
            # have happened: that is unknown, not failed, so it is classified below
            # instead of being retried blindly.
            uncertain = True
            result = {"success": False, "error": str(exc) or type(exc).__name__}
        success = bool(result.get("success"))
        needs_approval = bool(result.get("requires_confirmation"))
        retry = not manual and job.retry_safe and not success and not needs_approval and count + 1 < 3
        lost_record = None
        if uncertain and not needs_approval:
            lost_record = self.record_lost_outcome(
                job.skill_id,
                now=now,
                installation=str(lost.get("installation") or ""),
            )
        held = bool(lost_record and lost_record.get("outcome") == OUTCOME_HELD)
        if success or not retry:
            self._state.setdefault("last_run", {})[job.skill_id] = day
        if success:
            self._state.setdefault("last_success", {})[job.skill_id] = now.isoformat()
            # A run that completed today reconciles the day key.
            if self._state.get("lost", {}).pop(job.skill_id, None) is not None:
                self._save_state()
        self._state.setdefault("last_result", {})[job.skill_id] = {
            "success": success,
            "timestamp": now.isoformat(),
            "state": "completed"
            if success
            else "needs_approval"
            if needs_approval
            else "held-uncertain"
            if held
            else "retrying"
            if retry
            else "failed",
            "error": result.get("error"),
            "uncertain": uncertain,
            "day_key": (lost_record or {}).get("day_key"),
            "reason": (lost_record or {}).get("reason"),
            "next_retry": self._state["attempts"][job.skill_id]["next_retry"]
            if retry and not held
            else None,
        }
        self._save_state()
        log.info("Maintenance job ran: %s success=%s", job.skill_id, success)
        return {"skill_id": job.skill_id, "result": result}

    def _is_due(self, job: MaintenanceJob, now: datetime) -> bool:
        today = _local_day(now)
        last_run = self._state.get("last_run", {}).get(job.skill_id)
        if last_run == today:
            return False
        # An uncertain outcome holds the day key: a lost executor is evidence awaiting
        # an operator, not permission to replay the effect. Only an unspent retry for a
        # retry-safe job is allowed through, and only once.
        lost = self._lost_record(job.skill_id)
        if lost.get("day") == today:
            if lost.get("outcome") != OUTCOME_RETRY:
                return False
            if int(lost.get("retries") or 0) >= LOST_RETRY_BUDGET:
                return False
        attempt = self._state.get("attempts", {}).get(job.skill_id, {})
        if attempt.get("date") == today:
            if attempt.get("count", 0) >= 3:
                return False
            retry_at = attempt.get("next_retry")
            if retry_at and now < datetime.fromisoformat(retry_at):
                return False
        hour_str, minute_str = job.time_hhmm.split(":", 1)
        due_hour = int(hour_str)
        due_minute = int(minute_str)
        return (now.hour, now.minute) >= (due_hour, due_minute)
