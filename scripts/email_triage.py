"""Census mail into text-only collation records. Never deletes or moves a message.

Owner: uCore Engineering tooling, run by hand or by the Cronova pipeline.

    python3 scripts/email_triage.py --eml-dir ~/Mail/Export --out $UDOS_HOME/feed/collation
    python3 scripts/email_triage.py --eml-dir DIR --json

Reads ``.eml`` files, classifies each message (invoice, confirmation, report, stats,
notification, noise, personal), detects the reporting period and scope, summarises
deterministically and flags notifications whose event has passed or been resolved.
Writes JSONL collation records and prints bytes by class, so the space a cleanup
would recover is visible before anything is touched.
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
    print(f"{report['messages']} message(s) · {report['bytes']:,} bytes")
    for name, bucket in sorted(report["by_class"].items(), key=lambda item: -item[1]["bytes"]):
        print(f"  {name:14} {bucket['count']:6} msg  {bucket['bytes']:12,} bytes")
    redundant = report["redundant"]
    print(f"  redundant      {redundant['count']:6} msg  {redundant['bytes']:12,} bytes")
    for sender in report["top_senders"][:5]:
        print(f"  sender {sender['sender'][:48]:48} {sender['bytes']:12,} bytes")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eml-dir", default="", help="Directory of .eml files to census.")
    parser.add_argument("--eml-file", action="append", default=[], help="Individual .eml file (repeatable).")
    parser.add_argument("--out", default="", help="Write JSONL collation records here.")
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON.")
    args = parser.parse_args()

    from app.services import email_triage

    paths: list[Path] = [Path(item).expanduser() for item in args.eml_file]
    if args.eml_dir:
        paths.extend(sorted(Path(args.eml_dir).expanduser().glob("**/*.eml")))
    paths = [path for path in dict.fromkeys(paths) if path.is_file()]
    if not paths:
        print("no .eml files found; pass --eml-dir or --eml-file", file=sys.stderr)
        return 2

    report = email_triage.census(paths)
    record_path = None
    if args.out:
        record_path = email_triage.write_collation(report, Path(args.out).expanduser())

    if args.json:
        printable = {key: value for key, value in report.items() if key != "records"}
        printable["records"] = report["records"][:20]
        print(json.dumps(printable, indent=2))
    else:
        summarise(report)
    if record_path:
        print(f"  collation {record_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
