"""Merge duplicate Apple Contacts groups from a reviewed plan, one receipt each.

Owner: uCore Engineering tooling. Lifecycle: one-shot operational script, not a
resident service and not scheduled.

Inputs are the plan written by ``contacts_dedupe`` review
(``[{"keep": "...", "duplicates": [...], "name": "..."}]``) and the snapshot
manifest the merge must cite. Every group is one literal-id AppleScript run
(variables in ``whose`` clauses do not compile inside a ``tell`` block, and
``duplicate`` is a reserved Contacts command name), so a failure is isolated to
that group. Each merge writes a ``ucore.contacts.dedupe/1`` receipt; the run ends
with ``summary.json`` in the same directory.

Usage:
    python3 scripts/contacts_merge_batch.py --plan /tmp/merge_plan.json \
        --manifest $UDOS_HOME/flow/archive/apple-contacts-<stamp>/manifest.json
    ... --limit 25          # first batch only
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path


def quote(value: str) -> str:
    return '"' + str(value).replace('"', '\\"') + '"'


def script_for(pair: dict, membership: dict[str, list[str]]) -> str:
    lines = ['tell application "Contacts"', "  try"]
    lines.append(f"    set keeper to first person whose id is {quote(pair['keep'])}")
    for duplicate in pair["duplicates"]:
        lines.append(f"    set dupPerson to first person whose id is {quote(duplicate)}")
        lines.append("    repeat with e in (emails of dupPerson)")
        lines.append("      set v to value of e")
        lines.append("      if (count of (emails of keeper whose value is v)) is 0 then")
        lines.append("        make new email at end of emails of keeper with properties {value:v}")
        lines.append("      end if")
        lines.append("    end repeat")
        lines.append("    repeat with p in (phones of dupPerson)")
        lines.append("      set v to value of p")
        lines.append("      if (count of (phones of keeper whose value is v)) is 0 then")
        lines.append("        make new phone at end of phones of keeper with properties {value:v}")
        lines.append("      end if")
        lines.append("    end repeat")
        lines.append(
            '    if (note of keeper is "") and (note of dupPerson is not "") then '
            "set note of keeper to (note of dupPerson)"
        )
        lines.append("    delete dupPerson")
    groups = list(
        dict.fromkeys(
            group for duplicate in pair["duplicates"] for group in membership.get(duplicate, [])
        )
    )
    for group in groups:
        lines.append(f"    set g to first group whose id is {quote(group)}")
        lines.append("    if keeper is not in (people of g) then add keeper to g")
    lines.append("    save")
    lines.append('    return "ok"')
    lines.append("  on error errMsg number errNum")
    lines.append('    return "error|" & errMsg')
    lines.append("  end try")
    lines.append("end tell")
    return "\n".join(lines)


def run(script: str, timeout: int = 90) -> tuple[int, str, str]:
    path = Path("/tmp/udos_merge_step.scpt")
    path.write_text(script, encoding="utf-8")
    result = subprocess.run(
        ["osascript", str(path)], capture_output=True, text=True, timeout=timeout, check=False
    )
    return result.returncode, (result.stdout or "").strip(), (result.stderr or "").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, help="Reviewed plan JSON written by contacts_dedupe.")
    parser.add_argument("--manifest", required=True, help="Snapshot manifest the merge must cite.")
    parser.add_argument("--limit", type=int, default=0, help="Merge at most this many groups (0 = all).")
    args = parser.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    manifest_path = Path(args.manifest).expanduser()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != "ucore.contacts.dedupe/1" or not manifest.get("sha256"):
        print("manifest is not a contacts dedupe snapshot", flush=True)
        return 2
    snapshot = json.loads((manifest_path.parent / manifest["file"]).read_text(encoding="utf-8"))
    membership = {person["id"]: person.get("groups", []) for person in snapshot["people"]}

    stamp = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%S")
    run_dir = manifest_path.parent / f"apple-contacts-merge-{stamp}"
    (run_dir / "receipts").mkdir(parents=True, exist_ok=False)
    progress = run_dir / "progress.log"
    plan = plan[: args.limit] if args.limit else plan

    def log(message: str) -> None:
        with progress.open("a", encoding="utf-8") as handle:
            handle.write(f"{datetime.now(tz=UTC).isoformat()} {message}\n")

    ok = errors = 0
    started = time.time()
    for index, pair in enumerate(plan):
        code, out, err = run(script_for(pair, membership))
        if code != 0 or not out.startswith("ok"):
            errors += 1
            log(f"error {pair['keep']} code={code} out={out[:80]} err={err[:120]}")
            continue
        ok += 1
        receipt = {
            "schema": "ucore.contacts.dedupe/1",
            "actor": "contacts-dedupe",
            "at": datetime.now(tz=UTC).isoformat(),
            "keep": pair["keep"],
            "name": pair.get("name", ""),
            "duplicates": pair["duplicates"],
            "merged": len(pair["duplicates"]),
            "snapshot": str(manifest_path),
            "snapshot_sha256": manifest["sha256"],
        }
        (run_dir / "receipts" / f"{pair['keep'].split(':')[0]}.json").write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
        )
        if (index + 1) % 25 == 0:
            log(f"progress {index + 1}/{len(plan)} ok={ok} err={errors}")

    summary = {
        "schema": "ucore.contacts.dedupe/1",
        "actor": "contacts-dedupe",
        "at": datetime.now(tz=UTC).isoformat(),
        "snapshot": str(manifest_path),
        "snapshot_sha256": manifest["sha256"],
        "groups": len(plan),
        "duplicates_planned": sum(len(item["duplicates"]) for item in plan),
        "merged_groups": ok,
        "errors": errors,
        "seconds": round(time.time() - started, 1),
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    log(json.dumps(summary))
    print(json.dumps({"run": str(run_dir), **summary}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

