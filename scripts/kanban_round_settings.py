"""Backfill round settings on active Cline Kanban cards, with receipts.

Owner: uCore Engineering tooling. Lifecycle: one-shot from Engineering, or by
hand. This is a board migration, not a resident service and not a scheduler.

It gives every active card (backlog, in progress, review) the settings a Cline
round needs — plan mode, auto review, agent ``cline`` and the current Cline
Credits provider — while keeping any value the card already chose. The write goes through
the board runtime's ``workspace.saveState`` with ``expectedRevision`` and every
configured card gets a ``ucore.round.receipt/1`` receipt with
``intent: configure`` under ``$UDOS_HOME/runtime/approvals/<card>/rounds/``.

``--repair`` fixes only what cannot work: a ``baseRef`` naming a branch that no
longer exists in the checkout, and the ``cline-pass`` provider that the pinned
Kanban runtime refuses. A live base ref and a deliberate provider choice stay.

It never moves a card, never touches a Done card and never launches a session.

Usage:
    python3 scripts/kanban_round_settings.py --check                 # report only
    python3 scripts/kanban_round_settings.py --apply                 # write + receipts
    python3 scripts/kanban_round_settings.py --check --json          # machine-readable
    python3 scripts/kanban_round_settings.py --apply --review-mode pr --limit 10
    python3 scripts/kanban_round_settings.py --check --repair        # dead refs/providers
    python3 scripts/kanban_round_settings.py --apply --repair        # write + receipts
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

FIELDS = {
    "baseRef": "baseRef",
    "clineSettings": "clineSettings",
    "agentId": "agentId",
    "startInPlanMode": "startInPlanMode",
    "autoReviewEnabled": "autoReviewEnabled",
    "autoReviewMode": "autoReviewMode",
}


def fields(changes: dict) -> str:
    return ",".join(sorted(FIELDS.get(name, name) for name in changes))


def summarise_check(report: dict) -> None:
    print(
        f"board revision {report['board_revision']} · "
        f"{report['cards']} active card(s) need round settings"
    )
    for item in report["candidates"]:
        print(f"SET     {item['id']!s:8} {item['column']!s:12} {fields(item['changes'])}")


def summarise_repair_check(report: dict) -> None:
    print(
        f"board revision {report['board_revision']} · "
        f"{report['cards']} active card(s) name a dead base ref or a refused provider "
        f"(checked {report.get('refs', 0)} refs)"
    )
    for item in report["candidates"]:
        print(f"REPAIR  {item['id']!s:8} {item['column']!s:12} {fields(item['changes'])}")


def summarise_apply(report: dict) -> None:
    for receipt in report["configured"]:
        print(
            f"CONFIGURED {receipt['card']!s:8} "
            f"revision {report['board_revision']} · {fields(receipt['after']['settings'])}"
        )
        print(f"           receipt {receipt['receipt']}")
    if not report["configured"]:
        print(f"nothing to configure at board revision {report['board_revision']}")


def summarise_repair_apply(report: dict) -> None:
    for receipt in report["configured"]:
        print(
            f"REPAIRED {receipt['card']!s:8} "
            f"revision {report['board_revision']} · {fields(receipt['after']['settings'])}"
        )
        print(f"         receipt {receipt['receipt']}")
    if not report["configured"]:
        print(
            f"nothing to repair at board revision {report['board_revision']} "
            f"(checked {report.get('refs', 0)} refs)"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report cards and change nothing (default).")
    parser.add_argument("--apply", action="store_true", help="Write the missing settings with receipts.")
    parser.add_argument(
        "--repair",
        action="store_true",
        help="Repair dead base refs and refused providers instead of filling missing settings.",
    )
    parser.add_argument(
        "--review-mode",
        choices=("pr", "commit"),
        default=None,
        help="Auto-review mode for cards that have none (default: pr).",
    )
    parser.add_argument("--limit", type=int, default=None, help="Configure at most this many cards.")
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON.")
    parser.add_argument("--card", help="Configure one card explicitly.")
    parser.add_argument("--provider", default="cline", help="Provider for --card (default: cline).")
    parser.add_argument(
        "--model", default="deepseek/deepseek-v4.1-flash-1017",
        help="Model for --card (default: deepseek/deepseek-v4.1-flash-1017).",
    )
    parser.add_argument("--reopen", action="store_true", help="Move a settled --card back to backlog.")
    args = parser.parse_args()

    from app.services.round_settings import (
        SettingsError,
        apply,
        check,
        configure_card,
        repair_apply,
        repair_check,
    )

    try:
        if args.card:
            report = configure_card(args.card, args.provider, args.model, reopen=args.reopen)
        elif args.repair:
            report = repair_apply(limit=args.limit) if args.apply else repair_check(limit=args.limit)
        else:
            report = apply(args.review_mode, args.limit) if args.apply else check(args.review_mode, args.limit)
    except SettingsError as exc:
        print(f"round settings unavailable: {exc}", file=sys.stderr)
        return 1

    if args.card or args.json:
        print(json.dumps(report, indent=2))
    elif args.repair:
        summarise_repair_apply(report) if args.apply else summarise_repair_check(report)
    elif args.apply:
        summarise_apply(report)
    else:
        summarise_check(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
