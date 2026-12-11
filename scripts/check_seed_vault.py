#!/usr/bin/env python3
"""Gate the distribution-ready seed vault package (K11, ``fb070``).

Rebuilds the package from ``plates/vault/user_vault_seed.yaml`` through the
K10 content contract and requires the committed manifest
(``plates/vault/user_vault_seed.manifest.json``) to digest-match. A
credential/home-path leak in any seed file fails the rebuild by name.

    python3 scripts/check_seed_vault.py          # verify (CI gate)
    python3 scripts/check_seed_vault.py --write  # regenerate the manifest
    python3 scripts/check_seed_vault.py --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (str(ROOT / "backend"), str(ROOT / "scripts")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from app.services.seed_vault import (  # noqa: E402
    MANIFEST_PATH,
    SeedPackageError,
    build_package,
    load_manifest,
)


def check() -> list[str]:
    """Return every problem with the committed package; empty means honest."""
    problems: list[str] = []
    try:
        manifest, _contents = build_package()
    except SeedPackageError as exc:
        return [f"seed package refused by the K10 content contract: {exc}"]
    try:
        committed = load_manifest()
    except SeedPackageError as exc:
        return [f"seed manifest: {exc}"]
    if committed["digest"] != manifest["digest"]:
        problems.append(
            "seed manifest digest does not match the plate; "
            "run `python3 scripts/check_seed_vault.py --write`"
        )
    if committed["seed_id"] != manifest["seed_id"]:
        problems.append("seed manifest seed_id disagrees with the plate")
    if committed["version"] != manifest["version"]:
        problems.append("seed manifest version disagrees with the plate")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="regenerate the committed manifest")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)

    if args.write:
        try:
            manifest, _contents = build_package()
        except SeedPackageError as exc:
            print(f"Seed vault: refused\n- {exc}")
            return 1
        MANIFEST_PATH.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(f"Seed vault: wrote {MANIFEST_PATH} (digest {manifest['digest'][:12]}...)")
        return 0

    problems = check()
    if args.json:
        print(json.dumps({"ok": not problems, "problems": problems}, indent=2))
    elif problems:
        print("Seed vault: refused")
        for problem in problems:
            print(f"- {problem}")
    else:
        print(f"Seed vault: {MANIFEST_PATH} digests match the plate")
    return 1 if problems else 0


if __name__ == "__main__":  # pragma: no cover - exercised as a script
    raise SystemExit(main())
