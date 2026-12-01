"""Check that the uKnowledge index still describes the files on disk.

Owner: uCore Engineering, run in CI and by the ``knowledge_index`` skill.

Freshness used to be an mtime, which an edit, a copy or a restore can preserve, so
"the index is current" was an assumption. Every indexed document now carries a
``content_sha256``; this compares them and reports drift by name.

    python3 scripts/knowledge_index_check.py
    python3 scripts/knowledge_index_check.py --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--limit", type=int, default=10, help="Examples to show per class.")
    args = parser.parse_args()

    from app.services import library_index

    report = library_index.verify_content(limit=args.limit)
    if args.json:
        print(json.dumps(report, indent=2))
        return 0 if report.get("in_sync", False) else 1

    if report["status"] != "ok":
        print(f"index {report['status']}")
        return 1

    print(
        f"{report['entries']} entries · {report['checked']} hash-checked · "
        f"{report['changed_total']} changed · {report['missing_total']} missing"
    )
    for item in report["changed"]:
        print(f"  changed  {item['path']}")
    for path in report["missing"]:
        print(f"  missing  {path}")
    print("  index in sync" if report["in_sync"] else "  index DRIFTED")
    return 0 if report["in_sync"] else 1


if __name__ == "__main__":
    sys.exit(main())
