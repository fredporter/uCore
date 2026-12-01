"""Report and merge duplicate contacts in Apple Contacts and uCore, with receipts.

Owner: uCore Engineering tooling. Lifecycle: one-shot. Not a resident service.

    python3 scripts/contacts_dedupe.py --check                 # Apple + uCore report
    python3 scripts/contacts_dedupe.py --snapshot              # JSON snapshot + sha256
    python3 scripts/contacts_dedupe.py --apply-apple --snapshot-manifest PATH --limit 20
    python3 scripts/contacts_dedupe.py --apply-store --profile default

Apple reads are bounded by OS automation; the census over a large address book can
take several minutes. ``--apply-apple`` refuses to run without a verified snapshot
and writes one receipt per merged group.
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
    if report.get("action") in {"store-report", None} and "pairs" in report:
        print(
            f"uCore contacts ({report['profile']}): {report['contacts']} record(s), "
            f"{report['count']} duplicate pair(s) "
            f"[{report.get('strong', 0)} strong, {report.get('weak', 0)} title-only]"
        )
        for pair in report["pairs"][:10]:
            print(f"  {pair['left']} + {pair['right']}  {pair.get('reason')}")
    if "people" in report and "groups" in report and "detail" in report:
        print(
            f"Apple Contacts: {report['people']} people, {report['groups']} duplicate group(s), "
            f"{report['redundant']} redundant record(s)"
        )
        for group in report["detail"][:10]:
            print(f"  {group['size']}  {' / '.join(group['names'][:3])}  {group['emails'][:1]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report Apple and uCore duplicates; changes nothing.")
    parser.add_argument("--snapshot", action="store_true", help="Write a JSON snapshot with a sha256 manifest.")
    parser.add_argument("--apply-apple", action="store_true", help="Merge reported Apple groups into their keepers.")
    parser.add_argument("--apply-store", action="store_true", help="Merge duplicate uCore contact records.")
    parser.add_argument("--import-apple", action="store_true", help="Mirror Apple contacts into uCore records.")
    parser.add_argument("--from-dump", action="store_true", help="With --import-apple, read one bulk dump instead of paging Contacts.")
    parser.add_argument("--connection", default="", help="Apple connection id for --import-apple.")
    parser.add_argument("--snapshot-manifest", default="", help="Snapshot manifest required by --apply-apple.")
    parser.add_argument("--profile", default="default", help="uCore profile for the store operations.")
    parser.add_argument("--limit", type=int, default=25, help="Maximum Apple groups merged per run.")
    parser.add_argument("--report", default="", help="Read groups from this saved report instead of re-reading Apple.")
    parser.add_argument("--json", action="store_true", help="Print the full result as JSON.")
    args = parser.parse_args()

    from app.services import contacts_dedupe as dedupe

    try:
        if args.snapshot:
            result = dedupe.snapshot()
            print(f"snapshot {result['people']} people · {result['sha256'][:16]}…")
            print(f"  manifest {result['manifest_path']}")
            return 0

        if args.apply_store:
            report = dedupe.store_report(args.profile)
            if not report["pairs"]:
                print(f"no duplicate uCore contacts for {args.profile}")
                return 0
            result = dedupe.store_apply(args.profile, report["pairs"])
            print(f"merged {result['count']} uCore contact pair(s)")
            print(f"  receipt {result['receipt']}")
            return 0

        if args.import_apple:
            if not args.connection:
                print("--import-apple needs --connection", file=sys.stderr)
                return 2
            result = dedupe.import_apple(
                args.profile, args.connection, from_dump=args.from_dump
            )
            print(
                f"imported {result['pulled']} Apple contact(s): "
                f"{result['created']} new, {result['updated']} updated"
            )
            print(f"  receipt {result['receipt']}")
            return 0

        if args.apply_apple:
            if not args.snapshot_manifest:
                print("--apply-apple needs --snapshot-manifest", file=sys.stderr)
                return 2
            if args.report:
                data = json.loads(Path(args.report).read_text(encoding="utf-8"))
            else:
                data = dedupe.report()
            groups = (data.get("detail") or [])[: args.limit]
            if not groups:
                print("no duplicate Apple contacts to merge")
                return 0
            receipts = [
                dedupe.merge_group(group, snapshot_manifest=args.snapshot_manifest)
                for group in groups
            ]
            print(f"merged {len(receipts)} Apple group(s)")
            for receipt in receipts:
                print(f"  {receipt['keep']}  {receipt['merged']} merged  receipt {receipt['receipt']}")
            return 0

        result = {"store": dedupe.store_report(args.profile), "apple": dedupe.report()}
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            summarise(result["store"])
            summarise(result["apple"])
        return 0
    except (dedupe.ContactsDedupeError, OSError) as exc:
        print(f"contacts dedupe unavailable: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
