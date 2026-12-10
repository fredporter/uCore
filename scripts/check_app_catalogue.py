#!/usr/bin/env python3
"""Gate the reviewed app catalogue.

Owner: uCore Engineering. Runs in CI and from ``scripts/validate_all.sh``.

``config/app-catalogue.json`` is the only place uCore learns that an application
exists, so it is checked with the same validator the API uses, plus the rules that
only make sense across files:

- every entry passes :func:`app.services.app_catalogue.manifest.validate_catalogue`;
- a ``reviewed`` entry carries an owner and a review date;
- a ``discovered-unqualified`` entry never stages bytes of its own;
- every ``depot:`` release resolves in the Depot manifest *when the Depot is
  present* — an absent Depot is a skip, matching ``depot_coverage.py``;
- a tool whose ``config/host-tools.json`` provider is ``os`` or ``depot:`` is
  never offered for installation; it is reported as provided by the host;
- a ``type: skill`` entry's ``skill.skill_id`` exists in the skills registry,
  and its release version / provenance agree with the registry projection
  (the A06 drift check): publishing is two files that must not disagree.

    python3 scripts/check_app_catalogue.py
    python3 scripts/check_app_catalogue.py --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (str(ROOT / "backend"), str(ROOT / "scripts")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from app.services.app_catalogue.manifest import (  # noqa: E402
    AppCatalogueError,
    validate_catalogue,
)

CATALOGUE = ROOT / "config" / "app-catalogue.json"
HOST_TOOLS = ROOT / "config" / "host-tools.json"
DEFAULT_DEPOT = Path(os.environ.get("SONIC_DEPOT_ROOT", "~/Code/Depot")).expanduser()
HOST_PROVIDER_PREFIXES = ("os", "depot:")


def load_host_tools(path: str | Path = HOST_TOOLS) -> dict[str, dict[str, Any]]:
    """Return the declared provider for every external program uDOS invokes."""
    candidate = Path(path).expanduser()
    if not candidate.is_file():
        return {}
    data = json.loads(candidate.read_text(encoding="utf-8"))
    tools = data.get("tools") if isinstance(data, dict) else None
    return dict(tools or {})


def load_depot_artifacts(root: str | Path | None = None) -> dict[str, dict[str, Any]] | None:
    """Return the Depot manifest, or ``None`` when the Depot is not on this host."""
    manifest = Path(DEFAULT_DEPOT if root is None else root).expanduser() / "depot_manifest.json"
    if not manifest.is_file():
        return None
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "artifacts" in data:
        data = data["artifacts"]
    if not isinstance(data, dict):
        return {}
    return {key: dict(value, id=value.get("id", key)) for key, value in data.items()}


def _named_tools(entry: dict[str, Any]) -> list[str]:
    """Every host tool one entry names, from its release and its requirements."""
    names = list(entry.get("requirements", {}).get("host_tools") or [])
    release_tool = entry.get("release", {}).get("host_tool")
    if isinstance(release_tool, str) and release_tool and release_tool not in names:
        names.append(release_tool)
    return names
def _skills_projection() -> dict[str, dict[str, Any]]:
    """The skills registry as the drift check sees it (A06)."""
    from app.skills.registry import list_skills

    return {skill["id"]: skill for skill in list_skills()}


def check(
    catalogue_path: str | Path = CATALOGUE,
    *,
    host_tools: dict[str, dict[str, Any]] | None = None,
    depot_artifacts: dict[str, dict[str, Any]] | None = None,
    skills: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """Return every problem in the catalogue; an empty list means it is honest."""
    problems: list[str] = []
    try:
        raw = json.loads(Path(catalogue_path).expanduser().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [f"catalogue: not found: {catalogue_path}"]
    except (OSError, json.JSONDecodeError) as exc:
        return [f"catalogue: unreadable JSON: {exc}"]

    try:
        catalogue = validate_catalogue(raw)
    except AppCatalogueError as exc:
        return [f"catalogue: {exc}"]

    tools = load_host_tools() if host_tools is None else host_tools
    depot = load_depot_artifacts() if depot_artifacts is None else depot_artifacts
    skill_projection = _skills_projection() if skills is None else skills
    catalogue_ids = {entry["id"] for entry in catalogue["entries"]}

    for entry in catalogue["entries"]:
        app_id = entry["id"]
        release = entry["release"]

        if entry["review_status"] == "reviewed":
            if not str(entry.get("owner") or "").strip():
                problems.append(f"{app_id}: a reviewed entry must name its owner")
            if not entry.get("reviewed_at"):
                problems.append(f"{app_id}: a reviewed entry must record its review date")

        if entry["review_status"] == "discovered-unqualified" and release["source"] != "host-tool":
            problems.append(
                f"{app_id}: a discovered-unqualified entry may not stage its own bytes; "
                "review the release before it becomes installable"
            )

        if release["source"] == "depot" and depot is not None:
            artifact = release.get("artifact")
            if artifact not in depot:
                problems.append(
                    f"{app_id}: release.artifact '{artifact}' is not in the Depot manifest"
                )

        for tool in _named_tools(entry):
            declared = tools.get(tool)
            if declared is None:
                problems.append(
                    f"{app_id}: host tool '{tool}' is not declared in config/host-tools.json"
                )
                continue
            provider = str(declared.get("provider") or "")
            if not provider.startswith(HOST_PROVIDER_PREFIXES):
                continue
            if release["source"] != "host-tool":
                problems.append(
                    f"{app_id}: '{tool}' is provided by the host ({provider}); declare "
                    "release.source 'host-tool' instead of installing a second copy"
                )

        if entry["type"] == "skill":
            skill_block = entry.get("skill") or {}
            skill_id = skill_block.get("skill_id")
            projected = skill_projection.get(str(skill_id))
            if projected is None:
                problems.append(
                    f"{app_id}: skill.skill_id '{skill_id}' is not in the skills registry"
                )
            else:
                if release.get("version") != projected.get("version"):
                    problems.append(
                        f"{app_id}: release.version '{release.get('version')}' "
                        f"disagrees with the skills registry version "
                        f"'{projected.get('version')}'"
                    )
                if projected.get("provenance") != "builtin":
                    problems.append(
                        f"{app_id}: skill '{skill_id}' registry provenance is "
                        f"'{projected.get('provenance')}', not 'builtin'"
                    )
                if skill_block.get("uninstall_effects") != projected.get(
                    "uninstall_effects"
                ):
                    problems.append(
                        f"{app_id}: skill.uninstall_effects disagrees with the "
                        "skills registry manifest"
                    )
            for dependency in (skill_block.get("requires") or {}).get("apps") or []:
                if dependency not in catalogue_ids:
                    problems.append(
                        f"{app_id}: skill.requires.apps '{dependency}' is not a "
                        "catalogue entry id"
                    )

    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", default=str(CATALOGUE))
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)

    problems = check(args.catalogue)
    if args.json:
        print(json.dumps({"ok": not problems, "problems": problems}, indent=2))
    elif problems:
        print("App catalogue: refused")
        for problem in problems:
            print(f"- {problem}")
    else:
        print(f"App catalogue: {args.catalogue} is reviewed and consistent")
    return 1 if problems else 0


if __name__ == "__main__":  # pragma: no cover - exercised as a script
    raise SystemExit(main())

