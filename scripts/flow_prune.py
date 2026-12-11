"""Prune duplicate uFlow tasks, then optionally reset the store to its seed.

Owner: uCore Engineering tooling. Lifecycle: one-shot from Engineering, or by
hand. Not a resident service and not scheduled.

``--apply`` merges each group of identical tasks into one, archiving the files it
consumes under ``$UDOS_HOME/flow/archive/<run>/`` with ``manifest.json`` (sha256
per file) and ``receipt.json`` (``ucore.flow.prune/1``).

``--reset-seed`` then runs the product's own reset — archive, clear the task
store, clear ``workflows.db``, seed the four Sandbox tasks and the Daily Review
workflow (K11: behind the reset's explicit ``seed_tasks: true``, which this
script passes because a maintainer asked for the seed) — and restores the
genuine non-feed tasks (for example ``after-hours-teletext``) from the
pre-reset store. The reset keeps its own archive snapshot, so nothing is
unrecoverable.

Usage:
    python3 scripts/flow_prune.py --check                  # report duplicates
    python3 scripts/flow_prune.py --apply                  # merge, archive, receipt
    python3 scripts/flow_prune.py --reset-seed --apply     # prune, then reset to seed
    python3 scripts/flow_prune.py --check --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _read_keepers(base: Path) -> list[tuple[str, str]]:
    """Raw text of non-feed, unfinished tasks, keyed by their relative path."""
    from app.api.tasker_api import _parse_markdown_task
    from app.services import flow_prune

    keepers: list[tuple[str, str]] = []
    for path in flow_prune.task_files(base):
        record = _parse_markdown_task(path)
        if str(record.get("source") or "").startswith("feed:"):
            continue
        if record.get("status") == "completed":
            continue
        keepers.append((str(path.relative_to(base)), path.read_text(encoding="utf-8")))
    return keepers


def _restore_keepers(base: Path, keepers: list[tuple[str, str]]) -> list[str]:
    restored: list[str] = []
    for relative, content in keepers:
        target = base / relative
        if target.exists():
            target = target.with_name(f"{target.stem}.restored{target.suffix}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        restored.append(str(target))
    return restored


def summarise_check(report: dict) -> None:
    print(
        f"{report['tasks']} task(s) · {report['groups']} duplicate group(s) · "
        f"{report['duplicates']} redundant file(s)"
    )
    for merge in report["merges"][:12]:
        print(f"  {merge['count']:3d}  {merge['title']}  -> {merge['keep']}")
    if report["groups"] > 12:
        print(f"  … {report['groups'] - 12} more group(s)")


def summarise_apply(report: dict) -> None:
    if not report["archived"]:
        print(f"nothing to prune at {report['tasker_dir']}")
        return
    print(
        f"merged {report['before']} -> {report['after']} task(s), "
        f"archived {report['archived']} file(s)"
    )
    for kept in report["kept"]:
        print(f"  KEPT  {kept['path']}  (+{kept['merged']} merged)")
    print(f"  archive {report['archive']}")
    print(f"  receipt {report['receipt']}")



def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report duplicates and change nothing (default).")
    parser.add_argument("--apply", action="store_true", help="Merge duplicates, archive them, write receipts.")
    parser.add_argument(
        "--reset-seed",
        action="store_true",
        help="After merging, reset the task store to its seed and restore manual tasks.",
    )
    parser.add_argument(
        "--drop-non-feed",
        action="store_true",
        help="With --reset-seed, do not restore manual tasks.",
    )
    parser.add_argument("--reason", default="duplicate prune", help="Reason recorded in the archive.")
    parser.add_argument(
        "--activities",
        action="store_true",
        help="Sweep duplicate Feed activities instead of task records.",
    )
    parser.add_argument("--window-hours", type=int, default=24, help="Activity dedupe window (default 24).")
    parser.add_argument(
        "--all-time",
        action="store_true",
        help="With --activities, ignore the window and collapse across all history.",
    )
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON.")
    args = parser.parse_args()

    from app.flow.task_store import default_tasker_dir
    from app.services import activity_prune, flow_prune

    if args.activities:
        try:
            report = (
                activity_prune.apply(
                    window_hours=args.window_hours, all_time=args.all_time, reason=args.reason
                )
                if args.apply
                else activity_prune.plan(window_hours=args.window_hours, all_time=args.all_time)
            )
        except (activity_prune.ActivityPruneError, OSError) as exc:
            print(f"activity prune unavailable: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(report, indent=2))
        elif args.apply:
            print(
                f"collapsed {report['before']} -> {report['after']} activity(ies), "
                f"removed {report['removed']}"
            )
            if report["receipt"]:
                print(f"  archive {report['archive']}")
                print(f"  receipt {report['receipt']}")
        else:
            print(
                f"{report['activities']} activity(ies) · {report['groups']} duplicate group(s) · "
                f"{report['duplicates']} redundant row(s)"
            )
        return 0

    base = default_tasker_dir()
    result: dict = {}
    try:
        if not args.apply and not args.reset_seed:
            report = flow_prune.plan(base)
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                summarise_check(report)
            return 0

        merged = flow_prune.apply(base, reason=args.reason)
        result["prune"] = merged
        if not args.json:
            summarise_apply(merged)

        if args.reset_seed:
            keepers = [] if args.drop_non_feed else _read_keepers(base)
            from app.api.user_workflow import _reset_and_seed_user_workflow

            # Explicit maintainer opt-in (K11 S4): --reset-seed means "restore
            # the technical seed", so pass seed_tasks=True on purpose.
            reset = _reset_and_seed_user_workflow(reason=args.reason, seed_tasks=True)
            restored = _restore_keepers(base, keepers)
            archive_dir = Path(reset["archive"]["manifest"]).parent
            (archive_dir / "restored.json").write_text(
                json.dumps(
                    {
                        "schema": "ucore.flow.restore/1",
                        "at": reset["archive"]["created_at"],
                        "restored": restored,
                        "tasker_dir": str(base),
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            result["reset"] = reset
            result["restored"] = restored
            if not args.json:
                seeded = reset["seed"]["tasks"]["created_count"]
                print(
                    f"reset to seed: {seeded} seed task(s), "
                    f"{reset['cleared']['tasker']['removed_files']} file(s) cleared, "
                    f"{len(restored)} manual task(s) restored"
                )
                print(f"  reset archive {reset['archive']['archive_dir']}")
    except (flow_prune.PruneError, OSError) as exc:
        print(f"flow prune unavailable: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
