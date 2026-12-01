"""Curate the capability dataset: archive records, declare devices.

Owner: uCore Engineering. Wizard operations on canon, in the two directions that matter.

``--archive``
    Takes records out of the working set without destroying them. The record moves to
    ``datasets/device-capabilities-archive.json`` with the reason and the date, and a
    receipt is written under ``$UDOS_HOME/receipts``. Canon is meant to be small enough
    to act on; an archive keeps that honest instead of an ever-growing library nobody
    works through.

``--declare``
    Adds a device the Wizard says they use or will use, at the ``unverified`` rung with
    ``evidence.kind: declared``. A declaration is not evidence: it says *this exists and
    I care about it*, not what it can do. Capture and observation raise it from there.

    python3 scripts/device_curate.py --archive pro-m1,thinkpad-t480 --reason "outside the working set"
    python3 scripts/device_curate.py --declare declarations.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import device_capabilities as capabilities

ARCHIVE = Path("~/Code/global-knowledge/datasets/device-capabilities-archive.json").expanduser()
RECEIPTS = Path("~/Code/.udos/receipts").expanduser()


def archive(dataset: dict[str, Any], ids: list[str], reason: str) -> dict[str, Any]:
    """Move records out of the working set, keeping them and a receipt."""
    moved = [record for record in dataset.get("records", []) if record["id"] in ids]
    kept = [record for record in dataset.get("records", []) if record["id"] not in ids]

    missing = sorted(set(ids) - {record["id"] for record in moved})
    if missing:
        raise SystemExit(f"not in the dataset: {', '.join(missing)}")
    if not moved:
        raise SystemExit("nothing to archive")

    dataset["records"] = kept
    store = (
        json.loads(ARCHIVE.read_text(encoding="utf-8"))
        if ARCHIVE.is_file()
        else {"schema": "udos.device.capabilities.archive/1", "archived": []}
    )
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    for record in moved:
        store["archived"].append({"record": record, "archived_at": stamp, "reason": reason})
    store["archived"].sort(key=lambda item: item["record"]["id"])
    ARCHIVE.write_text(json.dumps(store, indent=2) + "\n", encoding="utf-8")

    return {
        "archived": [record["id"] for record in moved],
        "remaining": len(kept),
        "archive_file": str(ARCHIVE),
    }


def declare(dataset: dict[str, Any], declarations: list[dict[str, Any]]) -> list[str]:
    """Add declared devices at the unverified rung."""
    added: list[str] = []
    known = {record["id"] for record in dataset.get("records", [])}
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    for entry in declarations:
        if entry["id"] in known:
            continue
        dataset["records"].append({
            "id": entry["id"],
            "class": entry.get("class", ""),
            "vendor": entry.get("vendor", ""),
            "model": entry.get("model", ""),
            "hardware_revision": None,
            "mesh": {"kind": entry.get("mesh", "candidate"),
                     "why": entry.get("why", "declared by the Wizard")},
            "library_ids": [],
            "identifiers": {},
            "support": entry.get("support", {}),
            "bindings": [],
            "provisioning": {
                "flash_eligible": False,
                "boot_from_usb": None,
                "ventoy_compatible": None,
                "profile_fit": entry.get("profile_fit", []),
                "firmware_lock": "",
            },
            "procedure": "",
            "references": [],
            "legacy_claims": {},
            "verification": {
                "level": "unverified",
                "evidence": {"kind": "declared", "source": "wizard declaration", "at": stamp},
                "at": stamp,
            },
            "caveats": entry.get("caveats", []),
        })
        known.add(entry["id"])
        added.append(entry["id"])
    dataset["records"].sort(key=lambda record: record["id"])
    return added


def receipt(name: str, payload: dict[str, Any]) -> Path:
    RECEIPTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = RECEIPTS / f"{name}-{stamp}.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=capabilities.DEFAULT_DATASET)
    parser.add_argument("--catalogue", type=Path, default=capabilities.DEFAULT_CATALOGUE)
    parser.add_argument("--archive", help="Comma-separated record ids to archive.")
    parser.add_argument("--reason", default="outside the working set")
    parser.add_argument("--declare", type=Path, help="JSON file of devices to declare.")
    args = parser.parse_args()

    dataset = capabilities.load(args.dataset)
    index = (
        capabilities.catalogue_index(json.loads(args.catalogue.read_text(encoding="utf-8")))
        if args.catalogue.is_file()
        else None
    )

    result: dict[str, Any] = {}
    if args.archive:
        ids = [item.strip() for item in args.archive.split(",") if item.strip()]
        result["archive"] = archive(dataset, ids, args.reason)
    if args.declare:
        result["declare"] = declare(dataset, json.loads(args.declare.read_text(encoding="utf-8")))

    problems = capabilities.validate(dataset, catalogue=index)
    if problems:
        print("dataset would be invalid; refusing to write:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    capabilities.save(dataset, args.dataset)
    result["records"] = len(dataset["records"])
    result["receipt"] = str(receipt("device-curate", result))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

