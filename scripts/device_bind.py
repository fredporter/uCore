"""Bind capability records to pinned Depot artifacts.

Owner: uCore Engineering.

A binding is a claim with a reason: *this* artifact is needed to make *this* device
useful. Two rules can make that claim, and both are computed from evidence rather than
typed by hand:

``platform``
    Capsule editions encode their platform triple in the edition id
    (``node-22.23.1-darwin-arm64``). A record whose platform was **observed** on a real
    host is therefore bindable to exactly those capsules, and to nothing else. An
    unobserved record has no platform, so the rule binds nothing for it — which is the
    honest outcome, not a gap to paper over.

``explicit``
    ``--record --artifact --why`` for the judgement the Wizard makes by hand, such as
    declaring revival media for a machine that has not been seen yet.

Every binding is checked against the catalogue, so an artifact id that does not exist
cannot be written. Bindings are public pins: canon may not cite shared or personal.

    python3 scripts/device_bind.py --rule platform --dry-run
    python3 scripts/device_bind.py --record thinkpad-t480 --artifact mint-xfce-iso \
        --why "declared revival target: 8 GB x86 laptop"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import device_capabilities as capabilities

DEFAULT_CATALOGUE = capabilities.DEFAULT_CATALOGUE
catalogue_index = capabilities.catalogue_index


def platform_artifacts(
    record: dict[str, Any], index: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Artifacts whose platform triple matches an observed platform.

    The triple appears in the capsule id for most titles (``node-22.23.1-darwin-arm64``)
    and in the edition id for others (``cronova-0.5.0-darwin-arm64``), so both are
    checked. Matching only the edition silently bound one artifact out of five, which is
    the kind of quiet under-reporting that makes a rule look satisfied while it is not.
    Capsules with no triple — an x86 ISO, a platform-agnostic npm tarball — are left
    unbound: the catalogue makes no platform claim for them, so neither do we.
    """
    platform = record.get("platform") or {}
    if not platform.get("os") or not platform.get("arch"):
        return []
    suffix = f"-{platform['os']}-{platform['arch']}"
    chosen = [
        {
            **candidate,
            "pin": "public",
            "why": "platform triple matches the observed platform "
                   f"{platform['os']}/{platform['arch']}",
        }
        for candidate in index.values()
        if candidate["artifact"].endswith(suffix) or candidate["edition"].endswith(suffix)
    ]
    return sorted(chosen, key=lambda item: item["artifact"])


def bind(record: dict[str, Any], binding: dict[str, Any]) -> bool:
    """Add a binding unless the artifact is already bound. Returns True if changed."""
    bindings = record.setdefault("bindings", [])
    if any(existing.get("artifact") == binding["artifact"] for existing in bindings):
        return False
    bindings.append({
        "artifact": binding["artifact"],
        "kind": binding.get("kind", ""),
        "edition": binding.get("edition", ""),
        "pin": binding.get("pin", "public"),
        "licence": binding.get("licence", "bundled"),
        "why": binding.get("why", ""),
    })
    bindings.sort(key=lambda item: item["artifact"])
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=capabilities.DEFAULT_DATASET)
    parser.add_argument("--catalogue", type=Path, default=DEFAULT_CATALOGUE)
    parser.add_argument("--rule", choices=["platform"], help="Computed binding rule.")
    parser.add_argument("--record", help="Record id for an explicit binding.")
    parser.add_argument("--artifact", help="Catalogue artifact id to bind.")
    parser.add_argument("--why", default="", help="Reason recorded with the binding.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    dataset = capabilities.load(args.dataset)
    index = catalogue_index(json.loads(args.catalogue.read_text(encoding="utf-8")))
    records = {record["id"]: record for record in dataset.get("records", [])}

    changed: list[str] = []
    if args.rule == "platform":
        for record in dataset.get("records", []):
            for binding in platform_artifacts(record, index):
                if bind(record, binding):
                    changed.append(f"{record['id']} += {binding['artifact']}")
    elif args.record:
        if args.record not in records:
            print(f"no record {args.record!r}", file=sys.stderr)
            return 1
        if args.artifact not in index:
            print(
                f"{args.artifact!r} is not a catalogue artifact; the Depot cannot restore "
                "what the catalogue does not describe",
                file=sys.stderr,
            )
            return 1
        if not args.why:
            print("an explicit binding needs --why: a claim without a reason is a guess",
                  file=sys.stderr)
            return 1
        binding = {**index[args.artifact], "pin": "public", "why": args.why}
        if bind(records[args.record], binding):
            changed.append(f"{args.record} += {args.artifact}")
    else:
        parser.error("pass --rule platform or --record/--artifact/--why")

    problems = capabilities.validate(dataset, catalogue=index)
    if problems:
        print("dataset would be invalid; refusing to write:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    for line in changed:
        print(f"  {line}")
    print(f"  {len(changed)} binding(s) added")
    if args.dry_run:
        print("  dry run: canon unchanged")
        return 0
    capabilities.save(dataset, args.dataset)
    print(f"  canon updated: {args.dataset}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

