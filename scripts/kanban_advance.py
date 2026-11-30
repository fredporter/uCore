"""Advance completed phase cards on the Cline Kanban board, with receipts.

Owner: uCore Engineering tooling. Lifecycle: one-shot from
``scripts/kanban_supervisor.py --tick`` every minute, or by hand from
Engineering. This script is not a resident service and does not own the board
data.

It moves an allowlisted card from ``review`` to ``trash`` (the board's done
column) only when the phase recorded a complete result under
``$UDOS_HOME/runtime/rounds/<chain>/<card>.json``, that result's commit is an
ancestor of the repository ``HEAD``, the working tree is clean and no session is
live. The move uses the board runtime's ``workspace.saveState`` with its
revision check and writes a ``ucore.round.receipt/1`` receipt under
``$UDOS_HOME/runtime/approvals/<card>/rounds/``. It never approves a commit,
never pushes and never deletes a branch or worktree.

Removal: delete this script, ``config/kanban-advance.json``, its
``engineering-commands.json`` entry, and drop ``--tick`` from the supervisor.

Usage:
    python3 scripts/kanban_advance.py --check          # report, change nothing
    python3 scripts/kanban_advance.py --apply          # advance what is proven
    python3 scripts/kanban_advance.py --check --json   # machine-readable
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def summarise(report: dict) -> None:
    for item in report["results"]:
        decision = item["decision"].upper().ljust(7)
        print(f"{decision} {item['card']:6} {item['chain']:8} {item['reason']}")


def summarise_apply(report: dict) -> None:
    for receipt in report["moved"]:
        print(f"MOVED   {receipt['card']:6} review -> {receipt['after']['column']}  {receipt['reason']}")
        print(f"        receipt {receipt['receipt']}")
    for item in report["held"]:
        print(f"HELD    {item['card']:6} {item['reason']}")
    for failure in report["errors"]:
        print(f"ERROR   {failure['card']:6} {failure['error']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report decisions and change nothing (default).")
    parser.add_argument("--apply", action="store_true", help="Advance the cards that pass every check.")
    parser.add_argument("--chain", default=None, help="Limit to one configured chain.")
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON.")
    args = parser.parse_args()

    from app.services.round_advance import AdvanceError, apply, check

    try:
        if args.apply:
            report = apply(args.chain)
        else:
            report = check(args.chain)
    except AdvanceError as exc:
        print(f"advance unavailable: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2))
    elif args.apply:
        summarise_apply(report)
    else:
        summarise(report)
    return 0 if not report.get("errors") else 2


if __name__ == "__main__":
    raise SystemExit(main())
