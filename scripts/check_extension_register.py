#!/usr/bin/env python3
"""Check that ``docs/EXTENSION_REGISTER.md`` still describes the real packages.

Owner: Product owners (N06, closing consolidation C04).

The extension disposition used to be a prose table in a plan document: unlinked from the
registry contract, unchecked against any manifest, and silent about packages that ship no
manifest at all. The register is now the single source for disposition and this check fails
when it drifts:

- every column is filled;
- every row with a discoverable manifest matches that manifest's ``kind``, ``api_prefix``
  and ``dependencies``;
- every package without a manifest is declared in the pending section, and no such package
  silently gains or loses a manifest;
- every extension id referenced by ``config/capability_requirements.json`` exists;
- register ids and ``config/app-catalogue.json`` application ids agree, via the
  documented alias map (``sonic`` ↔ ``sonicscrewdriver``) and explained sets:
  catalogue-only applications must be register-explained, register-only ids must
  be declared in ``REGISTER_ONLY_EXPLAINED``;
- the manifest field table in ``docs/EXTENSION_REGISTRY_SPEC.md`` equals
  ``ALLOWED_MANIFEST_FIELDS``.

    python3 scripts/check_extension_register.py
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (str(ROOT / "scripts"), str(ROOT / "backend")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from app.extensions.manifest import ALLOWED_MANIFEST_FIELDS, ExtensionManifest  # noqa: E402

import validate_extension_manifests as manifest_gate  # noqa: E402

REGISTER = ROOT / "docs" / "EXTENSION_REGISTER.md"
SPEC = ROOT / "docs" / "EXTENSION_REGISTRY_SPEC.md"
REQUIREMENTS = ROOT / "config" / "capability_requirements.json"
CATALOGUE = ROOT / "config" / "app-catalogue.json"

# Register id -> catalogue application id, where the two sides deliberately
# use different identifiers (C04 Q3, 2026-12-11). Renaming either side is a
# deliberate breaking change; record it here when it happens.
CATALOGUE_ALIASES = {"sonic": "sonicscrewdriver"}

# Catalogue application ids with no register row, and why they have none.
CATALOGUE_ONLY_EXPLAINED = {
    "ollama": "host-provided model runtime, not an extension",
}

# Register ids with no catalogue application entry, and why they have none.
REGISTER_ONLY_EXPLAINED = {
    "ucore-mac": "platform addon discovered via manifest; not a catalogue application",
    "ucore-linux": "platform addon discovered via manifest; not a catalogue application",
}

BEGIN = "<!-- register:begin -->"
END = "<!-- register:end -->"
PENDING_BEGIN = "<!-- register:pending:begin -->"
PENDING_END = "<!-- register:pending:end -->"

NONE = "none"

COLUMNS = (
    "Extension id",
    "Repo",
    "Owner",
    "Kind",
    "API prefix",
    "Dependencies",
    "Qualification",
    "Lifecycle",
    "Budget",
    "Removal",
    "Disposition",
    "Evidence",
)

DISPOSITIONS = {
    "retained-optional",
    "retained-pending-qualification",
    "archive",
}

SPEC_SECTION = "### Fields"


def _block(text: str, begin: str, end: str) -> str:
    start = text.find(begin)
    if start < 0:
        raise ValueError(f"register is missing the {begin} delimiter")
    stop = text.find(end, start)
    if stop < 0:
        raise ValueError(f"register is missing the {end} delimiter")
    return text[start + len(begin) : stop]


def _cells(line: str) -> list[str]:
    trimmed = line.strip()
    if trimmed.startswith("|"):
        trimmed = trimmed[1:]
    if trimmed.endswith("|"):
        trimmed = trimmed[:-1]
    return [cell.strip() for cell in trimmed.split("|")]


def _tokens(cell: str) -> list[str]:
    """Split a comma separated cell into its recorded values."""
    raw = cell.replace("`", "").strip()
    if not raw or raw.lower() == NONE:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _scalar(cell: str) -> str:
    tokens = _tokens(cell)
    return tokens[0] if tokens else NONE


def parse_register(text: str) -> tuple[list[dict[str, str]], list[str]]:
    """Return the disposition rows and the declared have-no-manifest ids."""
    block = _block(text, BEGIN, END)
    lines = [line for line in block.splitlines() if line.strip().startswith("|")]
    if len(lines) < 2:
        raise ValueError("register table is missing its header or separator row")

    header = tuple(_cells(lines[0]))
    if header != COLUMNS:
        raise ValueError(
            f"register columns drifted: recorded {list(header)}, expected {list(COLUMNS)}"
        )

    rows: list[dict[str, str]] = []
    for line in lines[2:]:
        cells = _cells(line)
        if len(cells) != len(COLUMNS):
            raise ValueError(
                f"register row has {len(cells)} cells, expected {len(COLUMNS)}: {line}"
            )
        rows.append(dict(zip(COLUMNS, cells)))

    pending_block = _block(text, PENDING_BEGIN, PENDING_END)
    pending: list[str] = []
    for line in pending_block.splitlines():
        stripped = line.strip()
        if not stripped.startswith("- "):
            continue
        if "`" not in stripped:
            raise ValueError(f"pending entry is missing a backticked id: {stripped}")
        pending.append(stripped.split("`")[1].strip())

    return rows, pending


def parse_spec_fields(text: str) -> set[str]:
    """Return the manifest fields recorded in the specification's field table."""
    start = text.find(SPEC_SECTION)
    if start < 0:
        raise ValueError(f"specification is missing the {SPEC_SECTION} section")
    section = text[start:].split("\n", 1)[1]
    fields: set[str] = set()
    started = False
    for line in section.splitlines():
        stripped = line.strip()
        if stripped.startswith("|"):
            started = True
            cells = _cells(stripped)
            if not cells or not cells[0] or cells[0].lower() == "field":
                continue
            if set(cells[0]) <= {"-", ":", " "}:
                continue
            fields.add(cells[0].replace("`", "").strip())
            continue
        if started:
            break
    if not fields:
        raise ValueError("specification field table is empty")
    return fields


def _manifest_for(
    row: dict[str, str],
    repo_root: Path,
    discovered: dict[str, ExtensionManifest],
) -> ExtensionManifest | None:
    """Prefer a discovered manifest, then the owning repository's own manifest file."""
    manifest = discovered.get(_scalar(row["Extension id"]))
    if manifest is not None:
        return manifest
    candidate = repo_root / row["Repo"] / manifest_gate.MANIFEST_FILE_NAME
    if not candidate.is_file():
        return None
    return ExtensionManifest.from_dict(json.loads(candidate.read_text(encoding="utf-8")))


def _compare(row: dict[str, str], manifest: ExtensionManifest) -> list[str]:
    """Return the fields where the register disagrees with the manifest."""
    ext_id = _scalar(row["Extension id"])
    problems: list[str] = []

    recorded_kind = _scalar(row["Kind"])
    manifest_kind = (
        manifest.kind.value if hasattr(manifest.kind, "value") else str(manifest.kind)
    )
    if recorded_kind != manifest_kind:
        problems.append(
            f"{ext_id}: Kind records '{recorded_kind}', manifest declares '{manifest_kind}'"
        )

    recorded_prefix = _scalar(row["API prefix"])
    manifest_prefix = manifest.api_prefix or NONE
    if recorded_prefix != manifest_prefix:
        problems.append(
            f"{ext_id}: API prefix records '{recorded_prefix}', "
            f"manifest declares '{manifest_prefix}'"
        )

    recorded_deps = _tokens(row["Dependencies"])
    if recorded_deps != list(manifest.dependencies):
        problems.append(
            f"{ext_id}: Dependencies record {recorded_deps}, "
            f"manifest declares {list(manifest.dependencies)}"
        )

    return problems


def _requirement_ids(path: Path) -> set[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    ids: set[str] = set()
    for entry in payload.values():
        if not isinstance(entry, dict):
            continue
        for value in entry.get("extensions", []) or []:
            if isinstance(value, str) and value.strip():
                ids.add(value.strip())
    return ids
_USE_DEFAULT_CATALOGUE = object()


def _catalogue_app_ids(path: Path) -> set[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        entry["id"]
        for entry in payload.get("entries", [])
        if isinstance(entry, dict)
        and entry.get("type") == "application"
        and isinstance(entry.get("id"), str)
        and entry["id"].strip()
    }


def _catalogue_findings(row_ids: set[str], catalogue_ids: set[str]) -> list[str]:
    """Cross-check register ids against catalogue application ids (C04 S3)."""
    problems: list[str] = []
    mapped = {CATALOGUE_ALIASES.get(ext_id, ext_id) for ext_id in row_ids}
    for cat_id in sorted(catalogue_ids - mapped):
        if cat_id not in CATALOGUE_ONLY_EXPLAINED:
            problems.append(
                f"catalogue application '{cat_id}' has no register row "
                f"(add one, an alias, or explain it in CATALOGUE_ONLY_EXPLAINED)"
            )
    for ext_id in sorted(row_ids):
        cat_id = CATALOGUE_ALIASES.get(ext_id, ext_id)
        if cat_id not in catalogue_ids and ext_id not in REGISTER_ONLY_EXPLAINED:
            problems.append(
                f"register id '{ext_id}' has no catalogue application "
                f"and is not explained in REGISTER_ONLY_EXPLAINED"
            )
    for src, dst in sorted(CATALOGUE_ALIASES.items()):
        if src in row_ids and dst not in catalogue_ids:
            problems.append(
                f"register id '{src}' aliases catalogue id '{dst}', "
                f"which is absent from the catalogue"
            )
    for ext_id in sorted(REGISTER_ONLY_EXPLAINED):
        if ext_id in row_ids and ext_id in catalogue_ids:
            problems.append(
                f"register id '{ext_id}' is explained as register-only "
                f"but also exists in the catalogue; remove the explanation"
            )
    for cat_id in sorted(CATALOGUE_ONLY_EXPLAINED):
        if cat_id in catalogue_ids and cat_id in mapped:
            problems.append(
                f"catalogue id '{cat_id}' is explained as catalogue-only "
                f"but also has a register row; remove the explanation"
            )
    return problems


def check(
    register_path: Path | None = None,
    spec_path: Path | None = None,
    requirements_path: Path | None = None,
    catalogue_path: Path | None | object = _USE_DEFAULT_CATALOGUE,
    repo_root: Path | None = None,
    discovered: dict[str, ExtensionManifest] | None = None,
) -> list[str]:
    """Return every drift finding; an empty list means the register is current."""
    register_path = register_path or REGISTER
    spec_path = spec_path or SPEC
    requirements_path = requirements_path or REQUIREMENTS
    # Explicit None opts out of the catalogue cross-check (hermetic fixtures);
    # omitting the argument uses the checked-in catalogue.
    if catalogue_path is _USE_DEFAULT_CATALOGUE:
        catalogue_path = CATALOGUE

    try:
        rows, pending = parse_register(register_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [str(exc)]

    if repo_root is None:
        from app.core.settings import settings

        repo_root = settings.udos_root
    if discovered is None:
        files = manifest_gate._discover_manifest_files()
        discovered, _errors = manifest_gate._load_and_validate(files)

    errors: list[str] = []
    seen: set[str] = set()
    row_ids: set[str] = set()

    for row in rows:
        ext_id = _scalar(row["Extension id"])
        if not ext_id:
            errors.append(f"register row without an extension id: {row}")
            continue
        if ext_id in seen:
            errors.append(f"{ext_id}: recorded more than once")
            continue
        seen.add(ext_id)
        row_ids.add(ext_id)

        for column, value in row.items():
            if not value.strip():
                errors.append(f"{ext_id}: column '{column}' is empty")
            elif value.strip().lower() == NONE and column in {"Owner", "Repo", "Qualification"}:
                errors.append(f"{ext_id}: column '{column}' cannot be '{NONE}'")

        disposition = _scalar(row["Disposition"])
        if disposition not in DISPOSITIONS:
            errors.append(
                f"{ext_id}: Disposition '{disposition}' is not one of {sorted(DISPOSITIONS)}"
            )
        if disposition == "archive" and _scalar(row["Evidence"]) == NONE:
            errors.append(f"{ext_id}: archived without an evidence reference")

        try:
            manifest = _manifest_for(row, Path(repo_root), discovered)
        except (OSError, ValueError) as exc:
            errors.append(f"{ext_id}: unreadable manifest: {exc}")
            continue

        if manifest is not None:
            errors.extend(_compare(row, manifest))
            if ext_id in pending:
                errors.append(
                    f"{ext_id}: declared as having no manifest, "
                    f"but {manifest_gate.MANIFEST_FILE_NAME} exists"
                )
        elif ext_id not in pending and (Path(repo_root) / row["Repo"]).is_dir():
            # A package whose owning repository is not part of this checkout cannot
            # be verified here — CI checks out uCore alone, so its sibling repos are
            # absent — and that absence is not drift. A repository that *is* present
            # but ships no manifest, and is not declared pending, still fails.
            errors.append(
                f"{ext_id}: no discoverable manifest and not declared under "
                f"{PENDING_BEGIN} (record the absence or fill the fields)"
            )

    for ext_id in pending:
        if ext_id not in row_ids:
            errors.append(f"pending section names '{ext_id}', which has no register row")

    for manifest_id in sorted(discovered):
        if manifest_id not in row_ids:
            errors.append(f"discovered manifest '{manifest_id}' has no register row")

    try:
        required = _requirement_ids(Path(requirements_path))
    except (OSError, ValueError) as exc:
        errors.append(f"capability requirements unreadable: {exc}")
        required = set()
    known = row_ids | set(manifest_gate.BUILTIN_IDS)
    for ext_id in sorted(required - known):
        errors.append(
            f"capability_requirements.json names '{ext_id}', which is neither a built-in "
            f"nor a register row"
        )

    if catalogue_path is not None:
        try:
            catalogue_ids = _catalogue_app_ids(Path(catalogue_path))
        except (OSError, ValueError) as exc:
            errors.append(f"app catalogue unreadable: {exc}")
        else:
            errors.extend(_catalogue_findings(row_ids, catalogue_ids))

    try:
        recorded_fields = parse_spec_fields(Path(spec_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"extension specification unreadable: {exc}")
        recorded_fields = set(ALLOWED_MANIFEST_FIELDS)
    if recorded_fields != set(ALLOWED_MANIFEST_FIELDS):
        errors.append(
            "EXTENSION_REGISTRY_SPEC.md field table drifted: "
            f"missing {sorted(set(ALLOWED_MANIFEST_FIELDS) - recorded_fields)}, "
            f"extra {sorted(recorded_fields - set(ALLOWED_MANIFEST_FIELDS))}"
        )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", type=Path, default=REGISTER)
    args = parser.parse_args()

    errors = check(register_path=args.register)

    if errors:
        print("Extension register FAILED:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Extension register matches the packages and the manifest contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

