"""Check that the shadow window is still accruing a receipt every day.

Owner: uCore Engineering, run in CI and by the ``shadow_window`` skill.

The seven-night window before the Cronova cutover only means something if a receipt
lands *every* day. Nothing was watching that: the cutover gate reports how many nights
have been observed, so a window that silently stopped accruing looked exactly like one
that was progressing — just further away than it should be.

This refuses to let the window stall unnoticed. It reports the days observed, the last
receipt day, and whether today has one yet.

    python3 scripts/shadow_window_check.py
    python3 scripts/shadow_window_check.py --json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

WINDOW_NIGHTS = 7


def check(*, nights: int = WINDOW_NIGHTS, today: date | None = None) -> dict:
    from app.services import maintenance_shadow

    root = maintenance_shadow.receipts_dir()
    moment = datetime.now(UTC) if today is None else datetime.combine(
        today, datetime.min.time(), tzinfo=UTC
    )
    observed_today = today or moment.date()
    files = sorted(root.glob("*.jsonl")) if root.is_dir() else []
    days = [path.stem for path in files]

    summary = maintenance_shadow.summarise(days=nights, now=moment, installation="")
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
        "problems": problems,
        "ok": not problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--date", help="Check as if it were this day (YYYY-MM-DD).")
    args = parser.parse_args()

    today = date.fromisoformat(args.date) if args.date else None
    report = check(today=today)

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
        for problem in report["problems"]:
            print(f"  {problem}")
        print("  window accruing" if report["ok"] else "  window STALLED")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
