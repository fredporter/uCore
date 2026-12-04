"""Check that the shadow window is still accruing a receipt every day.

Owner: uCore Engineering, run in CI and by the ``shadow_window`` skill.

The seven-night window before the Cronova cutover only means something if a receipt
lands *every* day. Nothing was watching that: the cutover gate reports how many nights
have been observed, so a window that silently stopped accruing looked exactly like one
that was progressing — just further away than it should be.

This refuses to let the window stall unnoticed. It reports the days observed, the last
receipt day, and whether today has one yet.

Accruing is not the same as *clean*, and on 4 December the difference hid a real
failure: every night was written, every night counted, and 749 owner-lagging job
verdicts sat inside those receipts while this script still printed "window accruing"
and exited 0. ``--require-clean`` makes the card's precondition executable, so a round
that needs a clean window cannot begin by misreading a green accrual check.

    python3 scripts/shadow_window_check.py
    python3 scripts/shadow_window_check.py --json
    python3 scripts/shadow_window_check.py --require-clean   # cutover precondition
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

WINDOW_NIGHTS = 7


def _identity() -> str:
    """This installation's id, or '' when identity has not been initialised.

    Receipts name the installation that wrote them, so drift can only be judged
    against our own id. An uninitialised identity leaves that check unresolvable
    rather than inventing an owner.
    """
    try:
        from app.services.installation import uid

        return uid()
    except Exception:  # noqa: BLE001 - an unreadable identity must not fail the check
        return ""


def check(
    *,
    nights: int = WINDOW_NIGHTS,
    today: date | None = None,
    require_clean: bool = False,
    installation: str | None = None,
) -> dict:
    from app.services import maintenance_shadow

    root = maintenance_shadow.receipts_dir()
    moment = datetime.now(UTC) if today is None else datetime.combine(
        today, datetime.min.time(), tzinfo=UTC
    )
    observed_today = today or moment.date()
    files = sorted(root.glob("*.jsonl")) if root.is_dir() else []
    days = [path.stem for path in files]

    owner = _identity() if installation is None else installation
    summary = maintenance_shadow.summarise(days=nights, now=moment, installation=owner)
    gate = maintenance_shadow.cutover_ready(summary, nights=nights)

    today_name = observed_today.isoformat()
    problems: list[str] = []
    if not days:
        problems.append("no shadow receipts at all: the supervisor has never ticked")
    elif today_name not in days:
        last = days[-1]
        problems.append(
            f"no receipt for {today_name}: the window stalled after {last} "
            "(the supervisor must tick daily or the cutover date slips)"
        )
    if summary.get("stale") and days:
        # The cutover gate uses a five-minute freshness bound because it is asked at the
        # moment of cutover. This check is about whether a *day* was collected, so a
        # receipt from earlier today is fine; requiring a five-minute-old tick made a
        # healthy window look stalled between scheduler ticks.
        last_seen = summary.get("last_receipt_at") or ""
        try:
            seen = datetime.fromisoformat(last_seen) if last_seen else None
        except ValueError:
            seen = None
        if seen is not None and moment - seen > timedelta(hours=26):
            problems.append(
                "no receipt in the last 26 hours: the supervisor has stopped writing"
            )

    # Accrual, not cleanliness: a window can be fully accrued and still unusable.
    stalled = bool(problems)
    total = summary.get("disagreements_total")
    if total is None:  # a summary from before the total was recorded
        total = len(summary.get("disagreements", []))
    if require_clean:
        if not summary.get("clean"):
            problems.append(
                f"{total} owner disagreement(s) recorded: the window is not clean "
                "(the cutover gate requires zero owner-lagging and zero owner-ahead)"
            )
        drift = summary.get("identity_drift") or []
        if drift:
            problems.append(
                f"receipts from {len(drift)} other identity(ies): {', '.join(drift[:3])}"
            )

    return {
        "schema": "udos.shadow.window/1",
        "receipts_dir": str(root),
        "days": len(days),
        "nights_required": nights,
        "received_today": today_name in days,
        "last_day": days[-1] if days else "",
        "window_started": gate.get("window_started", ""),
        "eligible_on": gate.get("eligible_on", ""),
        "ready": gate.get("ready", False),
        "reasons": gate.get("reasons", []),
        "installation": owner,
        "disagreements_total": total,
        "clean": bool(summary.get("clean")),
        "require_clean": require_clean,
        "stalled": stalled,
        "problems": problems,
        "ok": not problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--date", help="Check as if it were this day (YYYY-MM-DD).")
    parser.add_argument(
        "--require-clean",
        action="store_true",
        help="Also refuse a window that recorded any owner disagreement or identity drift.",
    )
    args = parser.parse_args()

    today = date.fromisoformat(args.date) if args.date else None
    report = check(today=today, require_clean=args.require_clean)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"{report['days']} of {report['nights_required']} night(s) observed · "
            f"last {report['last_day'] or '(none)'} · today "
            f"{'received' if report['received_today'] else 'MISSING'}"
        )
        if report["window_started"]:
            print(
                f"  window {report['window_started']} → eligible {report['eligible_on']}"
            )
        if report["require_clean"]:
            print(
                f"  disagreements {report['disagreements_total']} · "
                f"{'clean' if report['clean'] else 'NOT clean'}"
            )
        for problem in report["problems"]:
            print(f"  {problem}")
        if report["ok"]:
            print("  window accruing")
        elif report["stalled"]:
            print("  window STALLED")
        else:
            print("  window NOT CLEAN: the cutover gate cannot open")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
