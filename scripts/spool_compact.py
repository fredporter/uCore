"""Compact duplicate Spool archives, then optionally report tangles.

Owner: uCore Engineering tooling. Lifecycle: one-shot from Engineering, or by
hand; the same capability also runs unattended from the ``spool_compact``
maintenance skill (04:45, beside ``flow_dedupe`` 04:40). ``--check`` (the
default) reports duplicate groups (``plan``) and unresolved references
(``detangle``) and changes nothing under ``$UDOS_HOME`` — no archive, no
index, no receipt. ``--apply`` moves duplicates into
``$UDOS_HOME/flow/archive/spool-compact-<run>/`` with ``manifest.json``
(sha256 + archive path per removal) and ``receipt.json``
(``ucore.spool.compact/1``), and unions superseded names into
``$UDOS_HOME/spool/index.json``. Archive directories are never auto-deleted.

Removal: delete ``app.services.spool_compact``, this script, its tests, the
skill and its catalogue entries, and the ``DEFAULT_JOBS`` entry; then delete
``$UDOS_HOME/spool/index.json`` and any ``spool-compact-*`` archive dirs.

Usage:
    python3 scripts/spool_compact.py --check            # report only (default)
    python3 scripts/spool_compact.py --apply            # compact, archive, receipt
    python3 scripts/spool_compact.py --check --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def summarise_check(report: dict, detangled: dict) -> None:
    print(
        f"{report['archives']} archive(s) · {report['groups']} duplicate group(s) · "
        f"{report['duplicates']} duplicate(s)"
    )
    for merge in report["merges"][:12]:
        print(f"  {merge['count']:3d}  {merge['keep']}  <- {', '.join(merge['duplicates'])}")
    if report["groups"] > 12:
        print(f"  … {report['groups'] - 12} more group(s)")
    tangles = (
        len(detangled.get("dangling_backups") or [])
        + len(detangled.get("missing_canonical") or [])
        + len(detangled.get("missing_archives") or [])
    )
    if detangled.get("index_error"):
        tangles += 1
    print(f"detangle: {tangles} unresolved reference(s)")


def summarise_apply(report: dict) -> None:
    if not report["archived"]:
        print(f"nothing to compact at {report['index']}")
        return
    print(
        f"compacted {report['before']} -> {report['after']} archive(s), "
        f"archived {report['archived']} duplicate(s)"
    )
    for kept in report["kept"]:
        print(f"  KEPT  {kept}")
    print(f"  archive {report['archive']}")
    print(f"  receipt {report['receipt']}")
    print(f"  index   {report['index']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report duplicates and tangles, change nothing (default).")
    parser.add_argument("--apply", action="store_true", help="Move duplicates aside, index them, write receipts.")
    parser.add_argument("--reason", default="spool compact", help="Reason recorded in the archive.")
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON.")
    args = parser.parse_args()

    from app.services import spool_compact

    try:
        if args.apply:
            report = spool_compact.apply(reason=args.reason)
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                summarise_apply(report)
            return 0

        report = spool_compact.plan()
        detangled = spool_compact.detangle()
        if args.json:
            print(json.dumps({"plan": report, "detangle": detangled}, indent=2))
        else:
            summarise_check(report, detangled)
        return 0
    except (spool_compact.SpoolCompactError, OSError) as exc:
        print(f"spool compact unavailable: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
