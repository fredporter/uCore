"""Record a verification attestation on a capability record.

Owner: uCore Engineering. Wizard-invoked, with an evidence file that must exist.

The ladder has four rungs and three of them are easy to fake by accident:

``unverified``  a datasheet says so;
``observed``    a capture saw the machine;
``verified``    a profile was *reproduced on this hardware, offline*;
``qualified``   it shipped in an edition.

This script is the only supported way to reach ``verified``, and it insists on an
evidence file — the output of whatever proved the restore — so the rung rests on an
artifact rather than an opinion. It also refuses to jump rungs or to demote.

    python3 scripts/device_verify.py --record macbook-air \
        --evidence /tmp/depot-drill.json --note "21/21 artifacts restored with no network"
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import device_capabilities as capabilities

RUNGS = capabilities.RUNGS


def verify(
    dataset: dict, record_id: str, evidence_path: Path, note: str
) -> dict:
    """Promote one record to ``verified`` with the evidence named. Returns the record."""
    entry = next((r for r in dataset.get("records", []) if r["id"] == record_id), None)
    if entry is None:
        raise SystemExit(f"no record {record_id!r}")
    if not evidence_path.is_file():
        raise SystemExit(f"evidence {evidence_path} does not exist")

    current = (entry.get("verification") or {}).get("level", "unverified")
    if RUNGS.index(current) > RUNGS.index("verified"):
        raise SystemExit(
            f"{record_id} is already {current}: verification never demotes"
        )
    if RUNGS.index(current) == RUNGS.index("unverified"):
        raise SystemExit(
            f"{record_id} is unverified: capture it to observed before claiming verified"
        )

    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    entry["verification"] = {
        "level": "verified",
        "evidence": {
            "kind": "verified",
            "drill": str(evidence_path),
            "note": note,
            "at": stamp,
        },
        "at": stamp,
    }
    entry["caveats"] = [
        caveat for caveat in entry.get("caveats", [])
        if "no profile has been reproduced" not in caveat
    ]
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=capabilities.DEFAULT_DATASET)
    parser.add_argument("--catalogue", type=Path, default=capabilities.DEFAULT_CATALOGUE)
    parser.add_argument("--record", required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--note", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    dataset = capabilities.load(args.dataset)
    entry = verify(dataset, args.record, args.evidence, args.note)

    index = (
        capabilities.catalogue_index(json.loads(args.catalogue.read_text(encoding="utf-8")))
        if args.catalogue.is_file()
        else None
    )
    problems = capabilities.validate(dataset, catalogue=index)
    if problems:
        print("dataset would be invalid; refusing to write:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    print(f"{args.record}: rung {entry['verification']['level']} · "
          f"evidence {args.evidence}")
    if args.dry_run:
        print("  dry run: canon unchanged")
        return 0
    capabilities.save(dataset, args.dataset)
    print(f"  canon updated: {args.dataset}")
    print("  regenerate the docs: python3 ~/Code/global-knowledge/bin/generate_device_docs.py --stamp")
    return 0


if __name__ == "__main__":
    sys.exit(main())
