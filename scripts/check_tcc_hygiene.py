#!/usr/bin/env python3
# path-policy: allow-literals
"""Audit macOS TCC hygiene: venvs, broken shims, npx caches, uv tools.

macOS Privacy & Security grants consent per binary path, so every distinct
Python interpreter or npx cache hash that touches protected folders leaves
its own entry. This check fails when:

- a pyvenv.cfg exists outside the product-owned allowlist
- a symlink in ~/.local/bin is broken
- the npx cache holds more than the allowed number of entries
- a uv tool venv exists that is not declared

Allowlist lives in ALLOWED_VENVS / ALLOWED_UV_TOOLS below. Update it in the
same commit that adds or removes a product environment.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HOME = Path.home()
CODE = HOME / "Code"

# Product-owned venvs: <repo>/.venv only (see AGENTS.md storage boundary).
ALLOWED_VENVS = {
    CODE / "uCore" / "backend" / ".venv",
    CODE / "SonicScrewdriver" / ".venv",
    CODE / "SonicScrewdriver" / "cli" / ".venv",
    CODE / "HomeNook" / ".venv",
    CODE / "SnackMachine" / ".venv",
    CODE / "uCode" / ".venv",
    CODE / "uEngineering" / ".venv",
}

# uv tools installed at a stable path (not per-run npx hashes).
# mistral-vibe was removed 2026-12-12 (uv tool list empty, shims orphaned).
ALLOWED_UV_TOOLS: set[str] = set()

MAX_NPX_ENTRIES = 50

SKIP_PARTS = {"node_modules", ".git"}


def find_venvs(root: Path) -> list[Path]:
    found: list[Path] = []
    if not root.exists():
        return found
    for cfg in root.rglob("pyvenv.cfg"):
        if any(part in SKIP_PARTS for part in cfg.parts):
            continue
        found.append(cfg.parent)
    return sorted(found)


def broken_symlinks(bin_dir: Path) -> list[Path]:
    if not bin_dir.exists():
        return []
    return sorted(p for p in bin_dir.iterdir() if p.is_symlink() and not p.exists())


def npx_entries(cache_dir: Path) -> list[Path]:
    if not cache_dir.exists():
        return []
    return sorted(p for p in cache_dir.iterdir() if p.is_dir())


def uv_tools(tools_dir: Path) -> list[str]:
    if not tools_dir.exists():
        return []
    return sorted(
        p.name for p in tools_dir.iterdir() if p.is_dir() and p.name not in {".gitignore", ".lock"}
    )


def audit() -> list[str]:
    problems: list[str] = []

    for venv in find_venvs(CODE):
        if venv not in ALLOWED_VENVS:
            problems.append(f"undeclared venv: {venv} (add to ALLOWED_VENVS or remove)")

    global_venv = HOME / ".venvs" / "global"
    if global_venv.exists():
        problems.append(f"shared global venv: {global_venv} (use product-owned <repo>/.venv)")

    for link in broken_symlinks(HOME / ".local" / "bin"):
        problems.append(f"broken symlink: {link} -> {link.readlink()}")

    entries = npx_entries(HOME / ".local" / "share" / "npm" / "_npx")
    if len(entries) > MAX_NPX_ENTRIES:
        problems.append(
            f"npx cache has {len(entries)} entries (max {MAX_NPX_ENTRIES}); "
            "purge stale hashes under ~/.local/share/npm/_npx"
        )

    for tool in uv_tools(HOME / ".local" / "share" / "uv" / "tools"):
        if tool not in ALLOWED_UV_TOOLS:
            problems.append(f"undeclared uv tool: {tool} (uv tool uninstall {tool} or declare it)")

    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    args = parser.parse_args()

    problems = audit()
    if args.json:
        print(json.dumps({"ok": not problems, "problems": problems}, indent=2))
    elif problems:
        print("TCC hygiene: FAILED")
        for item in problems:
            print(f"  {item}")
    else:
        print("TCC hygiene: OK")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
