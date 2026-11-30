"""Verify an Apple contacts merge against its pre-merge snapshot.

Owner: uCore Engineering tooling. Lifecycle: one-shot after
``scripts/contacts_merge_batch.py`` finishes.

Reads the snapshot the merge cited, dumps Contacts again, and checks for every
receipt that the keeper still exists and carries the union of the group's emails,
phones and group memberships. Writes ``verification.json`` beside the receipts and
prints a summary. Read-only.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

DUMP_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "contacts_dump.applescript"


def norm(values) -> set[str]:
    return {value.strip().casefold() for value in values if value and value.strip()}


def explainable(missing: str, values: set[str]) -> bool:
    """True when the missing value is a concatenation of values the keeper holds.

    The first snapshot was taken before the dump's delimiter bug was fixed, so a
    person with two emails was recorded as one joined string. A keeper that holds
    those emails separately is correct, not lossy.
    """
    remaining = missing
    ordered = sorted(values, key=len, reverse=True)
    while remaining:
        for value in ordered:
            if value and remaining.startswith(value):
                remaining = remaining[len(value) :]
                break
        else:
            return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, help="Merge run directory with receipts/.")
    parser.add_argument("--snapshot", required=True, help="Pre-merge contacts.json.")
    parser.add_argument("--dump", default=str(DUMP_SCRIPT), help="AppleScript that dumps Contacts.")
    args = parser.parse_args()

    from app.services import contacts_dedupe as dedupe

    run = Path(args.run).expanduser()
    snapshot = json.loads(Path(args.snapshot).expanduser().read_text(encoding="utf-8"))
    before = {person["id"]: person for person in snapshot["people"]}
    dump = subprocess.run(
        ["osascript", args.dump], capture_output=True, text=True, timeout=600, check=False
    )
    if dump.returncode:
        print(dump.stderr[:300], file=sys.stderr)
        return 1
    after = {person["id"]: person for person in dedupe.parse_dump(dump.stdout)["people"]}

    receipts = [json.loads(path.read_text()) for path in (run / "receipts").glob("*.json")]
    problems = []
    benign = 0
    checked = 0
    for receipt in receipts:
        keep = receipt["keep"]
        keeper = after.get(keep)
        if keeper is None:
            problems.append({"keep": keep, "issue": "keeper missing after merge"})
            continue
        checked += 1
        members = [keep, *receipt["duplicates"]]
        keep_emails, keep_phones, keep_groups = (
            norm(keeper["emails"]),
            norm(keeper["phones"]),
            set(keeper["groups"]),
        )
        missing_emails = sorted(
            set().union(*(norm(before[m]["emails"]) for m in members if m in before))
            - keep_emails
        )
        missing_phones = sorted(
            set().union(*(norm(before[m]["phones"]) for m in members if m in before))
            - keep_phones
        )
        missing_groups = sorted(
            set().union(*(set(before[m]["groups"]) for m in members if m in before))
            - keep_groups
        )
        unexplained_emails = [value for value in missing_emails if not explainable(value, keep_emails)]
        unexplained_phones = [value for value in missing_phones if not explainable(value, keep_phones)]
        unexplained_groups = [value for value in missing_groups if not explainable(value, keep_groups)]
        if missing_emails or missing_phones or missing_groups:
            entry = {
                "keep": keep,
                "name": keeper["name"],
                "missing_emails": missing_emails,
                "missing_phones": missing_phones,
                "missing_groups": missing_groups,
            }
            if unexplained_emails or unexplained_phones or unexplained_groups:
                entry["unexplained"] = {
                    "emails": unexplained_emails,
                    "phones": unexplained_phones,
                    "groups": unexplained_groups,
                }
                problems.append(entry)
            else:
                benign += 1

    report = {
        "checked": checked,
        "receipts": len(receipts),
        "contacts_before": len(before),
        "contacts_after": len(after),
        "benign_baseline_format": benign,
        "problems": problems,
        "at": datetime.now(tz=UTC).isoformat(),
    }
    (run / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("checked", "receipts", "contacts_before", "contacts_after")}, indent=1))
    print("problems", len(problems))
    for problem in problems[:10]:
        print(problem)
    return 0 if not problems else 3


if __name__ == "__main__":
    raise SystemExit(main())
