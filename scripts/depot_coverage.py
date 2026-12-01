"""Compare what uDOS installs, what the Depot holds, and what the catalogue claims.

Owner: uCore Engineering. Run by the Wizard and in CI before a release.

Three sources have to agree before a third-party product can be trusted offline:

* **installed pins** — ``EXPECTED_SHA256`` constants in ``scripts/install_*.sh``;
* **the Depot** — the artifacts that can actually be restored offline;
* **the catalogue** — ``global-knowledge/datasets/distribution_catalogue.json``,
  the Wizard-owned provenance record of every title, edition and capsule.

Drift in any direction is a finding: an artifact nobody declared, a declared
capsule that does not exist, an installer pin with nothing behind it, and a
managed lane whose contents nobody can verify. Exits non-zero on any error so a
release can gate on it; warnings stay visible without blocking.

    python3 scripts/depot_coverage.py
    python3 scripts/depot_coverage.py --json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_DEPOT = Path(os.environ.get("SONIC_DEPOT_ROOT", "~/Code/Depot")).expanduser()
DEFAULT_CATALOGUE = Path("~/Code/global-knowledge/datasets/distribution_catalogue.json").expanduser()
DEFAULT_SCRIPTS = Path(__file__).resolve().parent
DEFAULT_TOOLS = Path(__file__).resolve().parents[1] / "config" / "host-tools.json"

PIN_PATTERN = re.compile(r'EXPECTED_SHA256\s*=\s*"([0-9a-f]{64})"')
RESEARCH = {"research"}


def load_manifest(root: Path) -> dict[str, dict]:
    manifest = root / "depot_manifest.json"
    if not manifest.is_file():
        raise SystemExit(f"no Depot manifest at {manifest}")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "artifacts" in data:
        data = data["artifacts"]
    return {key: dict(value, id=value.get("id", key)) for key, value in data.items()}


def load_catalogue(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SystemExit(f"no distribution catalogue at {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def capsule_index(catalogue: dict[str, Any]) -> dict[str, dict]:
    """Every declared capsule, keyed by capsule id."""
    index: dict[str, dict] = {}
    for title in catalogue.get("titles", []):
        for edition in title.get("editions", []):
            for capsule in edition.get("capsules", []):
                index[capsule.get("id", "")] = {
                    "title": title.get("id", ""),
                    "edition": edition.get("id", ""),
                    "status": edition.get("status", ""),
                    "sha256": capsule.get("sha256", ""),
                }
    return index


def installer_pins(scripts: Path) -> dict[str, str]:
    pins: dict[str, str] = {}
    for path in sorted(scripts.glob("install_*.sh")):
        for match in PIN_PATTERN.finditer(path.read_text(encoding="utf-8", errors="replace")):
            pins.setdefault(match.group(1), path.name)
    return pins


def load_host_tools(path: Path) -> dict[str, dict]:
    """The declared provider for every external program uDOS invokes."""
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("tools", {})


def tool_findings(
    tools: dict[str, dict],
    manifest: dict[str, dict],
    catalogue: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Rule five: every invoked tool resolves to a provider that really exists."""
    errors: list[str] = []
    warnings: list[str] = []
    lanes = {lane.get("id") for lane in catalogue.get("managed_lanes", [])}

    for name, spec in sorted(tools.items()):
        provider = str(spec.get("provider", "")).strip()
        lane_ref = str(spec.get("lane", "")).strip()
        if lane_ref and lane_ref not in lanes:
            errors.append(f"host tool {name!r} reads managed lane {lane_ref!r}, which the catalogue does not declare")
        # A declared pin and a declared installed version that disagree mean a rebuild
        # changes behaviour. That is a decision, not a fault, so it warns rather than
        # failing — but it has to be visible, because it is easy to record the wrong one.
        pinned = str(spec.get("version", "")).strip()
        installed = str(spec.get("installed_version", "")).strip()
        if pinned and installed and pinned != installed:
            warnings.append(
                f"host tool {name!r} runs {installed} but is pinned at {pinned}: "
                "a rebuild would restore different behaviour"
            )
        if not provider or provider == "unclassified":
            warnings.append(f"host tool {name!r} has no provider: nobody knows where its bytes come from")
            continue
        if provider == "os" or provider == "optional":
            continue
        if provider.startswith("depot:"):
            artifact = provider.split(":", 1)[1]
            if artifact not in manifest:
                errors.append(f"host tool {name!r} expects depot artifact {artifact!r}, which is not registered")
            continue
        if provider.startswith("lane:"):
            lane = provider.split(":", 1)[1]
            if lane not in lanes:
                errors.append(f"host tool {name!r} expects managed lane {lane!r}, which the catalogue does not declare")
            continue
        warnings.append(f"host tool {name!r} has an unknown provider {provider!r}")

    return errors, warnings


def coverage(
    manifest: dict[str, dict],
    catalogue: dict[str, Any],
    pins: dict[str, str],
    tools: dict[str, dict] | None = None,
) -> dict[str, Any]:
    """The four rules. ``errors`` block a release; ``warnings`` do not."""
    capsules = capsule_index(catalogue)
    errors: list[str] = []
    warnings: list[str] = []

    for artifact_id, entry in sorted(manifest.items()):
        if artifact_id not in capsules:
            errors.append(
                f"depot artifact {artifact_id!r} ({entry.get('kind')} {entry.get('version')}) "
                "has no catalogue capsule: nothing records where it came from"
            )

    depot_sha = {entry.get("sha256", "") for entry in manifest.values()}
    for capsule_id, record in sorted(capsules.items()):
        if capsule_id in manifest:
            continue
        if record["status"] in RESEARCH:
            warnings.append(
                f"capsule {capsule_id!r} ({record['title']}) is {record['status']} and not in the Depot"
            )
            continue
        errors.append(
            f"catalogue capsule {capsule_id!r} ({record['title']}, {record['status']}) "
            "has no depot artifact: it cannot be restored offline"
        )

    for sha, script in sorted(pins.items(), key=lambda item: item[1]):
        if sha in depot_sha:
            continue
        errors.append(
            f"installer pin {sha[:12]}… in {script} matches no depot artifact: "
            "the installer would need the network"
        )

    for lane in catalogue.get("managed_lanes", []):
        recorded = lane.get("digests") or lane.get("models") or lane.get("verification")
        if recorded:
            continue
        message = f"managed lane {lane.get('id')!r} records no digests: contents cannot be verified"
        if lane.get("digest_required"):
            errors.append(message)
        else:
            warnings.append(message)

    if tools:
        tool_errors, tool_warnings = tool_findings(tools, manifest, catalogue)
        errors.extend(tool_errors)
        warnings.extend(tool_warnings)

    return {
        "schema": "ucore.depot.coverage/1",
        "artifacts": len(manifest),
        "capsules": len(capsules),
        "installer_pins": len(pins),
        "host_tools": len(tools or {}),
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depot", type=Path, default=DEFAULT_DEPOT)
    parser.add_argument("--catalogue", type=Path, default=DEFAULT_CATALOGUE)
    parser.add_argument("--scripts", type=Path, default=DEFAULT_SCRIPTS)
    parser.add_argument("--tools", type=Path, default=DEFAULT_TOOLS)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report = coverage(
        load_manifest(args.depot),
        load_catalogue(args.catalogue),
        installer_pins(args.scripts),
        load_host_tools(args.tools),
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"{report['artifacts']} depot artifact(s) · {report['capsules']} catalogue capsule(s) · "
            f"{report['installer_pins']} installer pin(s) · {report['host_tools']} host tool(s)"
        )
        for message in report["errors"]:
            print(f"  error   {message}")
        for message in report["warnings"]:
            print(f"  warning {message}")
        print("  coverage OK" if report["ok"] else f"  FAILED with {len(report['errors'])} error(s)")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

