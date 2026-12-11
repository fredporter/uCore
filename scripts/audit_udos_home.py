#!/usr/bin/env python3
# path-policy: allow-literals
"""Read-only inventory for consolidating uDOS runtime state into UDOS_HOME."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from vault_roots import LEGACY_VAULT_ROOTS, vault_paths
except ImportError:  # ``from scripts import audit_udos_home``
    from scripts.vault_roots import LEGACY_VAULT_ROOTS, vault_paths

LEGACY_ROOTS = (
    Path("~/.ucore"),
    Path("~/.udos"),
    Path("~/.config/udos"),
    Path("~/.local/share/udos"),
)
#: Configured roots (settings-compatible resolution) — the "keep"/portable
#: set. Reported under their layer names so the audit matches settings.
CONFIGURED_VAULT_ROOTS = vault_paths()
VAULT_ROOTS = tuple(CONFIGURED_VAULT_ROOTS.values())
#: Pre-remapping roots. Read-only visibility during reconciliation: reported
#: separately, never written to by this audit.
LEGACY_VAULT_ROOT_PATHS = LEGACY_VAULT_ROOTS


#: File-count ceiling for the size walk. The audit is a read-only inventory,
#: not a quota tool: past this many files it stops counting and says so in
#: the report instead of stat-ing a whole live vault tree one file at a time.
MAX_SIZED_FILES = 50_000


def directory_size(path: Path) -> tuple[int, bool]:
    """Total file bytes under ``path``; ``(bytes, truncated)``.

    The walk stops at :data:`MAX_SIZED_FILES` files and reports the partial
    total with ``truncated=True``. Broken symlinks and unreadable entries
    contribute zero, as before.
    """
    total = 0
    count = 0
    for root, _, files in os.walk(path, followlinks=False):
        root_path = Path(root)
        for name in files:
            count += 1
            if count > MAX_SIZED_FILES:
                return total, True
            try:
                total += (root_path / name).stat(follow_symlinks=False).st_size
            except (FileNotFoundError, PermissionError):
                continue
    return total, False


def describe(path: Path) -> dict[str, object]:
    resolved = path.expanduser()
    exists = resolved.exists()
    if resolved.is_dir():
        size, truncated = directory_size(resolved)
    elif exists:
        size, truncated = resolved.stat().st_size, False
    else:
        size, truncated = 0, False
    return {
        "path": str(resolved),
        "exists": exists,
        "kind": "symlink" if resolved.is_symlink() else "directory" if resolved.is_dir() else "file" if resolved.is_file() else "missing",
        "bytes": size,
        "bytes_truncated": truncated,
    }


def inventory(target: Path) -> dict[str, object]:
    """Read-only inventory; resolved fresh so env/persisted roots are honoured."""
    configured = vault_paths()
    return {
        "target": describe(target),
        "legacy_runtime_roots": [describe(path) for path in LEGACY_ROOTS],
        "portable_vault_roots": [
            {"layer": key, **describe(path)} for key, path in configured.items()
        ],
        "legacy_vault_roots": [describe(path) for path in LEGACY_VAULT_ROOT_PATHS],
        "policy": {
            "move": "runtime state only, after collision review and backup",
            "keep": [str(path) for path in configured.values()],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        type=Path,
        default=Path(os.environ.get("UDOS_HOME", "~/Code/.udos")),
        help="proposed canonical runtime home (default: UDOS_HOME or ~/Code/.udos)",
    )
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args()
    report = inventory(args.target.expanduser())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Proposed UDOS_HOME: {report['target']['path']}")
        for group in ("legacy_runtime_roots", "portable_vault_roots", "legacy_vault_roots"):
            print(f"\n{group.replace('_', ' ').title()}:")
            for item in report[group]:
                layer = f"{item['layer']}: " if "layer" in item else ""
                print(f"  {layer}{item['path']}: {item['kind']}, {item['bytes']} bytes")
        print("\nNo files were changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
