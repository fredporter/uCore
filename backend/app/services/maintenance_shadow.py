"""Project what the maintenance scheduler owes today without running anything.

Owner: uCore Engineering. This is the evidence the Cronova cutover rests on.

The timing wakeup needs no shadow mode: ``/api/host/schedules/tick`` is idempotent
per occurrence, so two callers cannot double-admit. Maintenance jobs are the
opposite — ``backup``, ``vault_sync``, ``flow_dedupe`` and friends have side effects
and no occurrence ledger, so a second dispatcher would duplicate work. Before
Cronova is allowed to own that clock, this module records what it *would* run and
compares it with what the in-process scheduler actually did.

Nothing here mutates: no skill is invoked, no state file is written, no timer is
touched. The only write is an append-only receipt line, which is the comparison
record itself.
"""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.services.installation import owner_key as installation_owner_key
from app.services.maintenance_scheduler import MaintenanceJob

SCHEMA = "ucore.shadow.tick/1"

VERDICT_AGREES = "agrees"
VERDICT_DUE = "due-now"
VERDICT_LAGGING = "owner-lagging"
VERDICT_AHEAD = "owner-ahead"
VERDICT_BLOCKED = "blocked"
VERDICT_PAUSED = "paused"
#: Scope says the job cannot run on this host at all (a headless drone has no
#: user clipboard). It is neither late nor blocked by policy, so it never counts
#: as a disagreement.
VERDICT_INELIGIBLE = "ineligible-here"

#: A job that became due inside this window is on time, not late. The scheduler
#: ticks once a minute, so five minutes is five missed cycles before we care.
GRACE = timedelta(minutes=5)

#: A minute-cadence shadow DAG that has not written for this long is not trustworthy
#: evidence, however clean its older receipts look.
STALE_AFTER = timedelta(minutes=5)

#: Receipts grow about 3 MB/day at one tick a minute, so they are pruned like occurrences.
RECEIPT_RETENTION_DAYS = 30



def _job_due_at(job: MaintenanceJob) -> time | None:
    hour, _, minute = job.time_hhmm.partition(":")
    if not (hour.isdigit() and minute.isdigit()):
        return None
    hour_value, minute_value = int(hour), int(minute)
    if not (0 <= hour_value <= 23 and 0 <= minute_value <= 59):
        return None
    return time(hour_value, minute_value)


def _ran_on(state: dict, skill_id: str, day: date) -> str:
    """The timestamp the owner recorded for this job today, or ''."""
    for key in ("last_run", "last_success"):
        recorded = (state.get(key) or {}).get(skill_id)
        if not recorded:
            continue
        try:
            stamp = datetime.fromisoformat(str(recorded))
        except ValueError:
            continue
        if stamp.date() == day:
            return stamp.isoformat()
    return ""



def evaluate(
    job: MaintenanceJob,
    *,
    state: dict,
    now: datetime,
    paused: bool = False,
    session: bool = True,
    owner: str = "",
    host: str = "",
) -> dict[str, Any]:
    """One job's verdict for today. Pure: reads state, never writes it.

    ``session`` says whether this host has a logged-in user. A headless drone passes
    False, which makes ``user-session`` jobs ineligible here rather than late.

    ``owner`` is the host the ledger says owns this job-day; ``host`` is this host.
    When another host owns it, the verdict is ``ineligible-here`` — the job is not
    late, it is somebody else's — which is precisely why it adds no disagreement to
    the gate. A laptop asleep is not a failure; a drone missing is.
    """
    local_now = now.astimezone() if now.tzinfo else now
    today = local_now.date()
    due_at = _job_due_at(job)
    ran_at = _ran_on(state, job.skill_id, today)
    scope = getattr(job, "scope", "host")
    eligible = scope == "host" or (scope == "user-session" and session)
    held_by = owner if owner and host and owner != host else ""

    verdict = VERDICT_AGREES
    reason = ""
    if held_by:
        verdict, reason = VERDICT_INELIGIBLE, f"owned by {held_by}"
    elif not eligible:
        verdict, reason = (
            VERDICT_INELIGIBLE,
            f"scope {scope}: this host cannot run it",
        )
    elif not job.authorized:
        verdict, reason = VERDICT_BLOCKED, "no standing grant; the scheduler would refuse it"
    elif paused:
        verdict, reason = VERDICT_PAUSED, "scheduler stopped"
    elif due_at is None:
        verdict, reason = VERDICT_BLOCKED, f"unreadable time {job.time_hhmm!r}"
    else:
        scheduled = datetime.combine(today, due_at, tzinfo=local_now.tzinfo)
        if ran_at:
            verdict = VERDICT_AGREES if local_now >= scheduled else VERDICT_AHEAD
            reason = "" if verdict == VERDICT_AGREES else "ran before its scheduled time"
        elif local_now < scheduled:
            verdict, reason = VERDICT_AGREES, "not due yet"
        elif local_now - scheduled <= GRACE:
            verdict, reason = VERDICT_DUE, "due within the grace window"
        else:
            verdict, reason = VERDICT_LAGGING, "due and the owner has not run it today"

    return {
        "skill_id": job.skill_id,
        "time": job.time_hhmm,
        "scope": scope,
        "eligible": eligible,
        "authorized": job.authorized,
        "retry_safe": job.retry_safe,
        "ran_at": ran_at,
        "verdict": verdict,
        "reason": reason,
        "owner": held_by,
    }


def project(
    jobs: tuple[MaintenanceJob, ...],
    *,
    state: dict,
    now: datetime | None = None,
    paused: bool = False,
    owner: str = "inproc",
    host: str = "this-mac",
    session: bool = True,
    installation: str = "",
    claims: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Whole-board projection plus the agreement counts a reviewer reads.

    ``claims`` is the host ledger's answer for today (``skill_id → owning host``).
    Passing it changes nothing about admission — the projection still cannot run a
    job — but it lets the board say "owned by cmmint-drone" instead of reporting the
    drone's work as this host lagging.
    """
    moment = now or datetime.now(UTC)
    day = moment.astimezone().date().isoformat()
    held = dict(claims or {})
    evaluations = [
        evaluate(
            job,
            state=state,
            now=moment,
            paused=paused,
            session=session,
            owner=held.get(job.skill_id, ""),
            host=host,
        )
        for job in jobs
    ]
    for item in evaluations:
        # Ownership is per installation: the same job on the same day in another
        # installation is a different owner, never a duplicate of this one. The key is
        # spelled once, in installation.owner_key, so it joins the scheduler's own
        # uncertain record instead of being a second convention.
        item["owner_key"] = (
            installation_owner_key(item["skill_id"], day, installation=installation)
            if installation
            else ""
        )
        item["day"] = day
    counts: dict[str, int] = {}
    for item in evaluations:
        counts[item["verdict"]] = counts.get(item["verdict"], 0) + 1
    eligible = [item for item in evaluations if item["eligible"]]
    # Only lagging and ahead are true disagreements. A blocked job has no standing
    # grant under either dispatcher, a paused scheduler is not a fault, and a job
    # this host cannot run is not late, so none of them may poison the gate.
    disagreements = [
        item for item in evaluations
        if item["verdict"] in {VERDICT_LAGGING, VERDICT_AHEAD}
    ]
    return {
        "schema": SCHEMA,
        "at": moment.astimezone(UTC).isoformat(),
        "owner": owner,
        "installation": installation,
        "host": host,
        "session": session,
        "paused": paused,
        "jobs": len(evaluations),
        "eligible": len(eligible),
        "counts": counts,
        "agrees": counts.get(VERDICT_AGREES, 0) + counts.get(VERDICT_DUE, 0),
        "disagreements": disagreements,
        "evaluations": evaluations,
        "claims": held,
        "admitted": 0,
    }


def receipts_dir() -> Path:
    return settings.udos_home / "runtime" / "shadow"


def receipt_path(now: datetime | None = None) -> Path:
    day = (now or datetime.now(UTC)).astimezone().date().isoformat()
    return receipts_dir() / f"{day}.jsonl"


def record(projection: dict[str, Any], *, now: datetime | None = None) -> Path:
    """Append one projection line. The only write in this module."""
    path = receipt_path(now)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(projection, sort_keys=True) + "\n")
    return path


def summarise(*, days: int = 7, now: datetime | None = None,
              installation: str = "") -> dict[str, Any]:
    """Read the receipts back: agreement per day, freshness and every disagreement.

    ``clean`` alone is not a gate: a dead supervisor writes nothing, and old clean
    receipts would pass forever. ``stale`` and ``last_receipt_at`` are what make the
    seven-night window falsifiable.
    """
    moment = now or datetime.now(UTC)
    bounded = max(1, min(int(days), 30))
    files = sorted(receipts_dir().glob("*.jsonl"))[-bounded:]
    per_day: list[dict[str, Any]] = []
    disagreements: list[dict[str, Any]] = []
    identities: dict[str, int] = {}
    last_receipt: datetime | None = None
    for path in files:
        ticks = 0
        agrees = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            ticks += 1
            agrees += int(entry.get("agrees", 0))
            recorded = str(entry.get("installation") or "(none)")
            identities[recorded] = identities.get(recorded, 0) + 1
            stamp = str(entry.get("at", ""))
            if stamp:
                try:
                    parsed = datetime.fromisoformat(stamp)
                except ValueError:
                    parsed = None
                if parsed and (last_receipt is None or parsed > last_receipt):
                    last_receipt = parsed
            for item in entry.get("disagreements", []):
                if item.get("verdict") not in {VERDICT_LAGGING, VERDICT_AHEAD}:
                    continue  # receipts written before the gate was narrowed
                disagreements.append({"day": path.stem, "at": entry.get("at", ""), **item})
        per_day.append({"day": path.stem, "ticks": ticks, "agreements": agrees})

    stale = True
    if last_receipt is not None:
        stale = (moment - last_receipt) > STALE_AFTER
    current = installation or ""
    drift = sorted(uid for uid in identities if current and uid != current)
    return {
        "schema": "ucore.shadow.summary/1",
        "days": len(per_day),
        "per_day": per_day,
        "first_day": per_day[0]["day"] if per_day else "",
        "last_day": per_day[-1]["day"] if per_day else "",
        "last_receipt_at": last_receipt.isoformat() if last_receipt else "",
        "stale": stale,
        "identities": identities,
        "identity_drift": drift,
        # The payload is capped so a bad night cannot make the summary huge, but the
        # *number* is the evidence the gate and the operator act on: reporting the
        # truncated length said "50 disagreements" on a night that recorded 745.
        "disagreements": disagreements[:50],
        "disagreements_total": len(disagreements),
        "clean": not disagreements,
    }


def cutover_ready(summary: dict[str, Any], *, nights: int = 7) -> dict[str, Any]:
    """Whether the shadow window has earned the cutover. Falsifiable by design.

    A count alone tells you how far along the window is, not when it will clear. The
    window start and the earliest eligible date are reported too, so the gate answers
    "when?" instead of only "not yet" — and a window that resets is visible as a new
    start rather than as a smaller number.
    """
    reasons: list[str] = []
    if summary.get("stale"):
        reasons.append("no fresh receipt: the supervisor may be down")
    if not summary.get("clean"):
        total = summary.get("disagreements_total")
        if total is None:  # a summary from before the total was recorded
            total = len(summary.get("disagreements", []))
        reasons.append(f"{total} disagreement(s) recorded")
    if int(summary.get("days", 0)) < nights:
        reasons.append(f"{summary.get('days', 0)} of {nights} nights observed")
    drift = summary.get("identity_drift") or []
    if drift:
        reasons.append(
            f"receipts from {len(drift)} other identity(ies): {', '.join(drift[:3])}"
        )

    started = str(summary.get("first_day") or "")
    eligible = ""
    if started:
        try:
            start = datetime.fromisoformat(started).date()
            eligible = (start + timedelta(days=nights - 1)).isoformat()
        except ValueError:
            eligible = ""

    return {
        "ready": not reasons,
        "reasons": reasons,
        "nights": nights,
        "window_started": started,
        "eligible_on": eligible,
    }


def prune(*, days: int = RECEIPT_RETENTION_DAYS, now: datetime | None = None) -> int:
    """Delete receipts older than the retention window. Returns files removed."""
    moment = now or datetime.now(UTC)
    cutoff = (moment - timedelta(days=max(1, int(days)))).astimezone().date()
    removed = 0
    for path in receipts_dir().glob("*.jsonl"):
        try:
            day = datetime.fromisoformat(path.stem).date()
        except ValueError:
            continue
        if day < cutoff:
            path.unlink(missing_ok=True)
            removed += 1
    return removed


