from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.core.logging import log
from app.core.settings import settings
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


async def admit_timed_occurrences() -> list[dict]:
    """Admit due timing occurrences through the Gate A run contract."""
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
        results = await admit_due(store, get_workflow_manager())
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
    ) -> None:
        self.state_path = state_path or (settings.data_dir / "maintenance_state.json")
        self.jobs = jobs
        self.interval_seconds = max(15, int(interval_seconds))
        self._state = self._load_state()
        self._task: asyncio.Task | None = None
        self._run_lock = asyncio.Lock()

    def _load_state(self) -> dict:
        if not self.state_path.exists():
            return {"last_run": {}, "last_result": {}, "started_at": None}
        try:
            import json

            with self.state_path.open("r", encoding="utf-8") as f:
                state = json.load(f)
                if not isinstance(state, dict):
                    raise ValueError("Invalid maintenance state")
                for key in ("last_run", "last_result", "last_success", "attempts"):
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
        }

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

    async def _execute_job(self, job: MaintenanceJob, now: datetime, *, manual: bool = False) -> dict:
        attempt = self._state.setdefault("attempts", {}).get(job.skill_id, {})
        count = attempt.get("count", 0) if attempt.get("date") == now.date().isoformat() else 0
        # Persist the attempt before execution so restart cannot loop forever.
        self._state["attempts"][job.skill_id] = {
            "date": now.date().isoformat(),
            "count": count + 1,
            "next_retry": (now + timedelta(minutes=2**min(count, 2))).isoformat(),
        }
        self._save_state()
        params = dict(job.params)
        authorized = manual or job.authorized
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
            result = {"success": False, "error": str(exc) or type(exc).__name__}
        success = bool(result.get("success"))
        needs_approval = bool(result.get("requires_confirmation"))
        retry = not manual and job.retry_safe and not success and not needs_approval and count + 1 < 3
        if success or not retry:
            self._state.setdefault("last_run", {})[job.skill_id] = now.date().isoformat()
        if success:
            self._state.setdefault("last_success", {})[job.skill_id] = now.isoformat()
        self._state.setdefault("last_result", {})[job.skill_id] = {
            "success": success,
            "timestamp": now.isoformat(),
            "state": "completed"
            if success
            else "needs_approval"
            if needs_approval
            else "retrying"
            if retry
            else "failed",
            "error": result.get("error"),
            "next_retry": self._state["attempts"][job.skill_id]["next_retry"]
            if retry
            else None,
        }
        self._save_state()
        log.info("Maintenance job ran: %s success=%s", job.skill_id, success)
        return {"skill_id": job.skill_id, "result": result}

    def _is_due(self, job: MaintenanceJob, now: datetime) -> bool:
        last_run = self._state.get("last_run", {}).get(job.skill_id)
        if last_run == now.date().isoformat():
            return False
        attempt = self._state.get("attempts", {}).get(job.skill_id, {})
        if attempt.get("date") == now.date().isoformat():
            if attempt.get("count", 0) >= 3:
                return False
            retry_at = attempt.get("next_retry")
            if retry_at and now < datetime.fromisoformat(retry_at):
                return False
        hour_str, minute_str = job.time_hhmm.split(":", 1)
        due_hour = int(hour_str)
        due_minute = int(minute_str)
        return (now.hour, now.minute) >= (due_hour, due_minute)
