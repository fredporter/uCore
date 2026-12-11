#!/usr/bin/env python3
"""Check the canonical user guides and their redirects.

Owner: Product owners (N06, closing consolidation C06).

The consolidation register used to list source-to-destination *candidates* with no status, no
date and no redirect artifact, so a superseded page could keep pointing at a moved route and no
gate would notice. This check makes the guide set canonical:

- ``docs/guides/README.md`` links every guide, and every guide is linked from it;
- every local link in the index and in the guides resolves;
- every row of the redirect table resolves on both sides;
- each redirected source carries the matching ``superseded-by`` banner;
- no guide links into ``docs/archive``, ``docs/archived`` or ``docs/legacy``;
- the canonical index ``docs/UDOS_DOCUMENTATION.md`` has no broken local link and
  every ``guides/*.md`` target it names exists;
- the environment guides (``QUICKSTART``, ``INSTALL_MACOS``, ``RECOVERY``,
  ``OFFLINE_MODELS_APPS_AND_SKILLS``) are listed in the canonical index, so the
  beginner setup/recovery set cannot silently drop out of it (K08).

    python3 scripts/check_documentation_guides.py
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

GUIDES = ROOT / "docs" / "guides"
INDEX = GUIDES / "README.md"
CANONICAL_INDEX = ROOT / "docs" / "UDOS_DOCUMENTATION.md"

# Environment guides every beginner/recovery entry point must list in the
# canonical index (K08 subtask 7). Task guides stay recommended, not required.
ENVIRONMENT_GUIDES = (
    "QUICKSTART.md",
    "INSTALL_MACOS.md",
    "RECOVERY.md",
    "OFFLINE_MODELS_APPS_AND_SKILLS.md",
)

REDIRECT_HEADING = "## Superseded pages and their redirects"
MARKER = "superseded-by:"
MARKER_WINDOW = 5

LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
FORBIDDEN_DIRS = ("archive", "archived", "legacy")


def _cells(line: str) -> list[str]:
    trimmed = line.strip()
    if trimmed.startswith("|"):
        trimmed = trimmed[1:]
    if trimmed.endswith("|"):
        trimmed = trimmed[:-1]
    return [cell.strip() for cell in trimmed.split("|")]


def _local_targets(text: str) -> list[str]:
    """Return the local link targets in a document body."""
    targets: list[str] = []
    for raw in LINK.findall(text):
        target = raw.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1].strip()
        if not target or target.startswith("#"):
            continue
        if "://" in target or target.startswith("mailto:"):
            continue
        target = target.split("#", 1)[0].strip()
        if target:
            targets.append(target)
    return targets


def _redirect_rows(index_text: str) -> list[tuple[str, str, str]]:
    start = index_text.find(REDIRECT_HEADING)
    if start < 0:
        raise ValueError(f"guide index is missing the '{REDIRECT_HEADING}' section")
    rows: list[tuple[str, str, str]] = []
    started = False
    for line in index_text[start:].splitlines()[1:]:
        if not line.strip().startswith("|"):
            if started:
                break
            continue
        started = True
        cells = _cells(line)
        if len(cells) < 3 or set(cells[0]) <= {"-", ":", " "}:
            continue
        if cells[0].lower() == "superseded source":
            continue
        sources = LINK.findall(cells[0])
        targets = LINK.findall(cells[1])
        if not sources or not targets:
            raise ValueError(f"redirect row is missing a link: {line.strip()}")
        rows.append((sources[0], targets[0], cells[2]))
    if not rows:
        raise ValueError("redirect table has no rows")
    return rows



def _rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def check(index_path: Path | None = None) -> list[str]:
    """Return every finding; an empty list means the guides and redirects agree."""
    index_path = index_path or INDEX
    guides_dir = index_path.parent

    errors: list[str] = []

    try:
        index_text = index_path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"guide index unreadable: {exc}"]

    documents = sorted(guides_dir.glob("*.md"))
    if len(documents) < 2:
        errors.append("guide set is empty; expected the index plus task guides")

    for document in documents:
        text = document.read_text(encoding="utf-8")
        for target in _local_targets(text):
            if any(part in FORBIDDEN_DIRS for part in Path(target).parts):
                errors.append(
                    f"{_rel(document)}: links into an archived tree ({target})"
                )
                continue
            resolved = (document.parent / target).resolve()
            if not resolved.exists():
                errors.append(f"{_rel(document)}: broken link to {target}")

    linked = {
        (guides_dir / target).resolve()
        for target in _local_targets(index_text)
        if (guides_dir / target).resolve().parent == guides_dir.resolve()
        and (guides_dir / target).suffix == ".md"
    }
    for document in documents:
        if document.name == index_path.name:
            continue
        if document.resolve() not in linked:
            errors.append(f"{_rel(document)}: not linked from {index_path.name}")

    try:
        rows = _redirect_rows(index_text)
    except ValueError as exc:
        errors.append(str(exc))
        rows = []

    for source, target, recorded in rows:
        if not recorded.strip():
            errors.append(f"redirect '{source}' has no recorded date")

        source_path = (guides_dir / source).resolve()
        target_path = (guides_dir / target).resolve()
        if not source_path.is_file():
            errors.append(f"redirect source is missing: {source}")
            continue
        if not target_path.is_file():
            errors.append(f"redirect target is missing: {target}")
            continue

        try:
            expected = target_path.relative_to(guides_dir.parent).as_posix()
        except ValueError:
            errors.append(f"redirect target is outside the documentation root: {target}")
            continue

        header = source_path.read_text(encoding="utf-8").splitlines()[:MARKER_WINDOW]
        marker = next((line for line in header if MARKER in line), "")
        if not marker:
            errors.append(f"{source}: missing the '{MARKER}' banner")
            continue

        recorded_target = marker.split(MARKER, 1)[1].split("|", 1)[0].strip()
        if recorded_target != expected:
            errors.append(
                f"{source}: banner records '{recorded_target}', "
                f"the redirect table records '{expected}'"
            )

    return errors


def check_canonical_index(index_path: Path | None = None) -> list[str]:
    """Return findings for the canonical uDos Documentation index.

    The canonical index is the single user-facing entry beside the uCode learning
    tab, so it must not rot: every local link resolves and every ``guides/*.md``
    target it names exists in the guides directory.
    """
    index_path = index_path or CANONICAL_INDEX

    try:
        text = index_path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"canonical documentation index unreadable: {exc}"]

    guides_dir = (index_path.parent / "guides").resolve()
    errors: list[str] = []
    listed = {Path(target).name for target in _local_targets(text)}
    for guide in ENVIRONMENT_GUIDES:
        if guide not in listed:
            errors.append(
                f"{_rel(index_path)}: environment guide guides/{guide} "
                "is not listed in the canonical index"
            )
    for target in _local_targets(text):
        if any(part in FORBIDDEN_DIRS for part in Path(target).parts):
            errors.append(
                f"{_rel(index_path)}: links into an archived tree ({target})"
            )
            continue
        resolved = (index_path.parent / target).resolve()
        if not resolved.exists():
            errors.append(f"{_rel(index_path)}: broken link to {target}")
            continue
        if target.startswith("guides/") and target.endswith(".md"):
            if resolved.parent != guides_dir:
                errors.append(
                    f"{_rel(index_path)}: guide target is outside the guides "
                    f"directory ({target})"
                )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=INDEX)
    args = parser.parse_args()

    errors = check(index_path=args.index)
    errors.extend(check_canonical_index())

    if errors:
        print("Documentation guides FAILED:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Documentation guides and redirects resolve")
    return 0


if __name__ == "__main__":
    sys.exit(main())
