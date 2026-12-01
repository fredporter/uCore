"""Lint the knowledge corpus for doctrine, provenance and generated-doc drift.

Owner: uCore Engineering, run in CI and by ``scripts/check_all.sh``.

The corpus is meant to answer "how to do anything universally with uDos". Three rules
keep it that way, and each exists because the opposite nearly happened:

* **doctrine** — a document whose subject is a third-party product ("how to set up your
  iPhone") is not canon. A brand may appear as an example inside a universal procedure,
  never as the organising frame.
* **primitive routing** — a canon document that cannot name a uDos primitive is advice,
  not a procedure: which command does the reader actually run?
* **generated drift** — a generated document carries the digest of its source dataset.
  If the digest no longer matches, someone edited the rendition instead of the source,
  which is how two sources of truth are born.

Reference material (``status: reference``/``generated`` or a ``references/`` path) is
exempt: a scanned vendor quick-start is evidence, and turning it into the uDos way is a
separate, deliberate act.

    python3 scripts/knowledge_lint.py
    python3 scripts/knowledge_lint.py --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_ROOT = Path("~/Code/global-knowledge").expanduser()
SKIP_TOP = {"bin", ".git", "_site", "node_modules", "datasets"}

FRONT_MATTER = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
REQUIRED_KEYS = ("title", "tags")

#: Ways a document drifts into being a third-party guide. Matched against the title and
#: first heading only: a universal procedure may mention a brand as a tested example.
BRAND_SUBJECT = re.compile(
    r"\b(iphone|ipad|ios|android|windows\s*\d*|macos|office\s*\d*|excel|outlook|"
    r"samsung|pixel|playstation|xbox|alexa)\b",
    re.IGNORECASE,
)
UNIVERSAL_MARKER = re.compile(
    r"\b(universal|uDos way|any device|arbitrary|portable)\b", re.IGNORECASE
)

#: The primitives a uDos procedure routes through. ``ucode`` belongs here because it is
#: the declared tech stack for this knowledge base: a procedure that teaches programming
#: without naming it is teaching a different stack.
PRIMITIVES = (
    "sonic", "ucore", "ucode", "uflow", "vault", "depot", "binder", "gridcore",
    "teletext", "uknowledge", "spool", "feed",
)
REFERENCE_STATUS = {"reference", "generated", "archive"}


def front_matter(text: str) -> dict[str, Any]:
    """Parse the small YAML subset these documents use: scalars and inline lists."""
    match = FRONT_MATTER.match(text)
    if not match:
        return {}
    data: dict[str, Any] = {}
    for line in match.group(1).splitlines():
        if not line or line.startswith((" ", "-", "#")) or ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            data[key.strip()] = [item.strip() for item in value[1:-1].split(",") if item.strip()]
        elif value:
            data[key.strip()] = value
    return data


def first_heading(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def lint_document(path: Path, root: Path) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors block a release; warnings are hygiene."""
    text = path.read_text(encoding="utf-8", errors="replace")
    relative = str(path.relative_to(root))
    meta = front_matter(text)
    errors: list[str] = []
    warnings: list[str] = []

    for key in REQUIRED_KEYS:
        if not meta.get(key):
            warnings.append(f"{relative}: missing front-matter {key!r}")

    if str(meta.get("generated", "")).lower() == "true":
        source = meta.get("source_dataset")
        recorded = str(meta.get("source_digest", ""))
        if not source or not recorded:
            errors.append(f"{relative}: generated document without source_dataset/source_digest")
            return errors, warnings
        target = root / source
        if not target.is_file():
            errors.append(f"{relative}: generated from {source!r}, which does not exist")
            return errors, warnings
        actual = "sha256:" + hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != recorded:
            errors.append(
                f"{relative}: stale generated document "
                f"(source is {actual[7:19]}…, document says {recorded[7:19]}…)"
            )
        return errors, warnings

    status = str(meta.get("status", "")).lower()
    if status in REFERENCE_STATUS or "/references/" in relative:
        return errors, warnings

    subject = first_heading(text) or str(meta.get("title", ""))
    if BRAND_SUBJECT.search(subject) and not UNIVERSAL_MARKER.search(text[:2000]):
        errors.append(
            f"{relative}: subject {subject!r} is a third-party product; write the universal "
            "procedure and use the brand as an example"
        )

    # Which documents are uDos procedures is declared, not inferred. The corpus tags
    # almost everything "guide", and tech/ also holds general computing knowledge, so a
    # path or tag heuristic produces false positives on 198 legitimate documents. A
    # document opts in with `doctrine: udos-procedure` on promotion into canon, and the
    # rule then applies to exactly that set.
    if str(meta.get("doctrine", "")).strip().lower() == "udos-procedure":
        lowered = text.casefold()
        if not any(primitive in lowered for primitive in PRIMITIVES):
            errors.append(
                f"{relative}: declared a uDos procedure but names no uDos primitive"
            )
    return errors, warnings


def lint(root: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    scanned = 0
    for path in sorted(root.rglob("*.md")):
        parts = path.relative_to(root).parts
        if parts and parts[0] in SKIP_TOP:
            continue
        scanned += 1
        document_errors, document_warnings = lint_document(path, root)
        errors.extend(document_errors)
        warnings.extend(document_warnings)
    return {
        "schema": "udos.knowledge.lint/1",
        "root": str(root),
        "documents": scanned,
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report = lint(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{report['documents']} document(s) under {report['root']}")
        for problem in report["errors"]:
            print(f"  error   {problem}")
        for problem in report["warnings"][:5]:
            print(f"  warning {problem}")
        if len(report["warnings"]) > 5:
            print(f"  warning … and {len(report['warnings']) - 5} more hygiene note(s)")
        print("  knowledge OK" if report["ok"] else f"  {len(report['errors'])} doctrine error(s)")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

REFERENCE_STATUS = {"reference", "generated", "archive"}
