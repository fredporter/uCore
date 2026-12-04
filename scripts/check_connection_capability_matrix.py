"""Check that the recorded capability matrix still matches the adapters.

Owner: uCore Engineering (N03 provider/collection inventory).

The operation matrix in ``docs/plans/WORKSPACE_CAPABILITY_AUDIT_2026-11-10.md`` used to be
prose, and it drifted: it listed a Google Drive notes adapter that does not exist and
carried no native identity, precondition or per-platform column. The matrix is now
rendered from ``backend/app/services/connections/capabilities.py`` between two
delimiters, so this check fails when the document and the declared contract disagree.

    python3 scripts/check_connection_capability_matrix.py --check
    python3 scripts/check_connection_capability_matrix.py --write
"""
from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

DOC = ROOT / "docs" / "plans" / "WORKSPACE_CAPABILITY_AUDIT_2026-11-10.md"
BEGIN = "<!-- capabilities:begin -->"
END = "<!-- capabilities:end -->"


def render_block() -> str:
    """The exact block the document must carry."""
    from app.services.connections.capabilities import render_matrix

    return f"{BEGIN}\n\n{render_matrix()}\n\n{END}"


def replace_block(text: str, block: str) -> str:
    start, end = text.find(BEGIN), text.find(END)
    if start < 0 or end < start:
        raise ValueError(f"Document is missing the {BEGIN} ... {END} delimiters")
    return text[:start] + block + text[end + len(END) :]


def current_block(path: Path = DOC) -> str:
    text = path.read_text(encoding="utf-8")
    start, end = text.find(BEGIN), text.find(END)
    if start < 0 or end < start:
        raise ValueError(f"{path} is missing the {BEGIN} ... {END} delimiters")
    return text[start : end + len(END)]


def check(path: Path = DOC) -> int:
    """Return 0 when the document records the current contract, 1 on drift."""
    expected = render_block()
    try:
        recorded = current_block(path)
    except (OSError, ValueError) as exc:
        print(f"capability matrix: {exc}")
        return 1
    if recorded == expected:
        print("capability matrix matches the declared adapter contract")
        return 0
    print(f"capability matrix DRIFTED in {path.relative_to(ROOT)}")
    for line in difflib.unified_diff(
        recorded.splitlines(), expected.splitlines(), "recorded", "declared", lineterm=""
    ):
        print(line)
    return 1


def write(path: Path = DOC) -> int:
    """Rewrite the document block from the declared contract."""
    text = path.read_text(encoding="utf-8")
    try:
        path.write_text(replace_block(text, render_block()), encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"capability matrix: {exc}")
        return 1
    print(f"rewrote the capability matrix in {path.relative_to(ROOT)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="Fail when the document drifted.")
    group.add_argument("--write", action="store_true", help="Regenerate the document block.")
    args = parser.parse_args()
    if args.write:
        return write()
    return check()


if __name__ == "__main__":
    sys.exit(main())
