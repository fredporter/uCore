"""Reconcile the Depot against what the catalogue and ignore file declare.

Owner: uCore Engineering, run in CI and by the ``depot_reconcile`` skill.

``depot_coverage`` compares the manifest against the catalogue, which means a file in
*neither* agrees with nothing and reports clean. That is how twenty-two megabytes of BBC
BASIC — and then forty-seven more files including the entire retro font library — sat in
the Depot looking tracked while being invisible.

This walks the filesystem instead and puts every file in one of three states:

* **declared** — a manifest entry covers it (directly, or as part of a bundle directory);
* **ignored** — named in ``depot_ignore.json`` with a reason, so ignoring is a decision
  with a written justification rather than an oversight;
* **undeclared** — anything else, which is an error.

    python3 scripts/depot_reconcile.py
    python3 scripts/depot_reconcile.py --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

DEFAULT_DEPOT = Path(os.environ.get("SONIC_DEPOT_ROOT", "~/Code/Depot")).expanduser()
IGNORE_FILE = "depot_ignore.json"
#: Files that are never artifacts: OS noise and the Depot's own bookkeeping.
ALWAYS_IGNORED = {".DS_Store", "depot_manifest.json", IGNORE_FILE, "README.md"}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bundle_digest(directory: Path) -> tuple[str, int]:
    """Content identity for a directory treated as one artifact.

    Fonts and asset trees are not archives, and tarring them just to hash them would
    duplicate the bytes. A digest over the sorted (path, hash) pairs is the same proof
    with no copy: change any file inside and the bundle digest changes.
    """
    lines = []
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            lines.append(f"{sha256_of(path)}  {path.relative_to(directory).as_posix()}")
    return hashlib.sha256("\n".join(lines).encode()).hexdigest(), len(lines)


def load_ignore(depot: Path) -> list[tuple[str, str]]:
    """Return (path-or-prefix, reason) pairs.

    A prefix entry ends in ``/`` and covers everything beneath it, because some
    directories are generated continuously — retention receipts appear on every removal,
    and enumerating them one by one guarantees the ignore file is always out of date.
    """
    path = depot / IGNORE_FILE
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("ignored", data)
    return [(str(item["path"]), str(item.get("reason", ""))) for item in entries]


def ignore_reason(relative: str, ignored: list[tuple[str, str]]) -> str | None:
    for pattern, reason in ignored:
        if pattern.endswith("/"):
            if relative.startswith(pattern):
                return reason
        elif relative == pattern:
            return reason
    return None


def declared_paths(manifest: dict[str, Any]) -> tuple[set[str], set[str]]:
    files: set[str] = set()
    bundles: set[str] = set()
    for entry in manifest.values():
        relative = str(entry.get("relative_path") or "").rstrip("/")
        if not relative:
            continue
        if entry.get("kind") == "bundle":
            bundles.add(relative)
        else:
            files.add(relative)
    return files, bundles


def reconcile(depot: Path = DEFAULT_DEPOT) -> dict[str, Any]:
    manifest_path = depot / "depot_manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    )
    files, bundles = declared_paths(manifest)
    ignored = load_ignore(depot)

    undeclared: list[str] = []
    ignored_hits: list[dict[str, str]] = []
    covered = 0

    for path in sorted(depot.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(depot).as_posix()
        if path.name in ALWAYS_IGNORED:
            continue
        if relative in files:
            covered += 1
            continue
        if any(relative == bundle or relative.startswith(bundle + "/") for bundle in bundles):
            covered += 1
            continue
        reason = ignore_reason(relative, ignored)
        if reason is not None:
            ignored_hits.append({"path": relative, "reason": reason})
            covered += 1
            continue
        undeclared.append(relative)

    return {
        "schema": "udos.depot.reconcile/1",
        "depot": str(depot),
        "manifest_entries": len(manifest),
        "bundles": sorted(bundles),
        "covered": covered,
        "ignored": ignored_hits,
        "undeclared": undeclared,
        "ok": not undeclared,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depot", type=Path, default=DEFAULT_DEPOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report = reconcile(args.depot)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"{report['manifest_entries']} manifest entr(ies) · {report['covered']} file(s) "
            f"covered · {len(report['ignored'])} ignored · {len(report['undeclared'])} undeclared"
        )
        for item in report["ignored"]:
            print(f"  ignored    {item['path']} — {item['reason'] or 'no reason given'}")
        for relative in report["undeclared"]:
            print(f"  UNDECLARED {relative}")
        print("  depot reconciled" if report["ok"] else "  undeclared files are errors")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
