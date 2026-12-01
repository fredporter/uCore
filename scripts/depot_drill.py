"""Restore every Depot artifact offline and prove each one still works.

Owner: uCore Engineering. This is the acceptance test the Depot exists for: if the
machine had to be rebuilt with no network, what actually comes back?

The drill never touches the network. Every byte is copied from the Depot root on
disk, hashed against the manifest, and then used according to its kind — a tarball
is unpacked and its binary is run, an archive is opened far enough to prove it,
an image is hashed in full. Checksums prove the *content*; running the binary proves
the content is usable.

It also reports what a Depot-only restore genuinely cannot supply: host tools whose
provider is an owner-managed lane with no archived bytes (Node, pnpm), so the
limitation is visible in the same report instead of being discovered later.

    python3 scripts/depot_drill.py
    python3 scripts/depot_drill.py --json --keep
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from depot_adopt import bundle_digest

SCHEMA = "ucore.depot.drill/1"
DEFAULT_DEPOT = Path(os.environ.get("SONIC_DEPOT_ROOT", "~/Code/Depot")).expanduser()
DEFAULT_TOOLS = Path(__file__).resolve().parents[1] / "config" / "host-tools.json"

#: kind -> the command that proves the artifact is usable after extraction.
SMOKE = {
    "cronova-v0.5.0-darwin-arm64": [["cronova", "version"]],
    "node-22.23.1-darwin-arm64": [["bin/node", "--version"], ["bin/npm", "--version"]],
}

#: Artifacts whose content must be proven, not just unpacked. A zip of BBC BASIC that
#: unpacked to an empty directory would otherwise pass as "content readable".
REQUIRED_MEMBERS = {
    "bbcbasic-sdl-linux": ["examples/keywords.txt", "examples/general/bbcbasic.txt"],
}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(root: Path) -> dict[str, dict]:
    data = json.loads((root / "depot_manifest.json").read_text(encoding="utf-8"))
    if isinstance(data, dict) and "artifacts" in data:
        data = data["artifacts"]
    return {key: dict(value, id=value.get("id", key)) for key, value in data.items()}


def restore(entry: dict, source: Path, workdir: Path) -> dict[str, Any]:
    """Copy from the Depot, verify the digest, and exercise the artifact."""
    result: dict[str, Any] = {
        "id": entry["id"],
        "kind": entry.get("kind", ""),
        "version": entry.get("version", ""),
        "bytes": entry.get("size_bytes", 0),
        "source": "filesystem (depot)",
        "verified": False,
        "usable": False,
        "detail": "",
    }
    if entry.get("kind") == "bundle":
        source_dir = source  # the caller hands in the resolved path; bundles are directories
        if not source_dir.is_dir():
            result["detail"] = "bundle directory missing from the Depot"
            return result
        digest, count = bundle_digest(source_dir)
        if digest != entry.get("sha256"):
            result["detail"] = (
                f"bundle digest mismatch: manifest {str(entry.get('sha256', ''))[:12]} "
                f"directory {digest[:12]}"
            )
            return result
        result["verified"] = True
        result["usable"] = True
        result["detail"] = f"bundle digest verified over {count} file(s)"
        return result

    if not source.is_file():
        result["detail"] = "missing from the Depot"
        return result

    copy = workdir / source.name
    shutil.copy2(source, copy)
    actual = sha256_of(copy)
    if actual != entry.get("sha256"):
        result["detail"] = f"digest mismatch: manifest {entry.get('sha256', '')[:12]} file {actual[:12]}"
        return result
    result["verified"] = True

    size = copy.stat().st_size
    if size > 512 * 1024 * 1024:
        result["detail"] = "digest verified; not unpacked (oversized media)"
        result["usable"] = True
        return result

    if source.name.endswith(".zip"):
        target = workdir / (source.name + ".d")
        target.mkdir()
        with zipfile.ZipFile(copy) as archive:
            archive.extractall(target)
        result["unpacked_files"] = sum(1 for _ in target.rglob("*") if _.is_file())
        required = REQUIRED_MEMBERS.get(entry["id"], [])
        missing = [member for member in required if not (target / member).is_file()]
        if missing:
            result["detail"] = f"unpacked, but missing {', '.join(missing)}"
            return result
        result["detail"] = (
            f"unpacked {result['unpacked_files']} file(s); "
            f"{len(required)} expected member(s) present"
        )
        result["usable"] = True
        return result

    if source.name.endswith((".tar.gz", ".tgz", ".tar")):
        target = workdir / (source.name + ".d")
        target.mkdir()
        # The system tar handles bottle symlinks and long paths that Python's strict
        # ``filter="data"`` refuses, and it is the same extractor brew itself uses.
        unpack = subprocess.run(["tar", "xf", str(copy), "-C", str(target)], capture_output=True,
                                text=True, timeout=600, check=False)
        if unpack.returncode != 0:
            result["detail"] = f"unpack failed: {(unpack.stderr or '').strip()[:120]}"
            return result
        result["unpacked_files"] = sum(1 for _ in target.rglob("*") if _.is_file())
        for command in SMOKE.get(entry["id"], []):
            spec = command[0]
            binary = next(
                (path for path in sorted(target.rglob("*"))
                 if path.is_file() and (path.as_posix().endswith("/" + spec) or path.name == spec)),
                None,
            )
            if binary is None:
                result["detail"] = f"unpacked, but {spec} is not present"
                return result
            binary.chmod(0o755)
            launcher = [str(binary), *command[1:]]
            if binary.suffix == ".cjs":
                launcher = ["node", *launcher]
                node = next(
                    (path for path in sorted(target.rglob("*"))
                     if path.is_file() and path.as_posix().endswith("/bin/node")),
                    None,
                )
                if node is None:
                    result["detail"] = f"unpacked, but no node runtime next to {spec}"
                    return result
                node.chmod(0o755)
                launcher[0] = str(node)
            run = subprocess.run(launcher, capture_output=True, text=True, timeout=60, check=False)
            output = (run.stdout or run.stderr or "").strip().splitlines()
            if run.returncode != 0:
                result["detail"] = f"unpacked, but {command[0]} exited {run.returncode}"
                return result
            result["detail"] = f"unpacked; `{' '.join(command)}` -> {output[0] if output else 'no output'}"
            result["usable"] = True
        if not result["usable"]:
            result["detail"] = f"unpacked {result['unpacked_files']} file(s); content readable"
            result["usable"] = True
        return result

    result["detail"] = "digest verified; no unpack step for this kind"
    result["usable"] = True
    return result


def network_costs(depot_ids: set[str], tools_path: Path) -> list[dict]:
    """Host tools a Depot-only rebuild cannot supply because their bytes are not archived."""
    if not tools_path.is_file():
        return []
    tools = json.loads(tools_path.read_text(encoding="utf-8")).get("tools", {})
    gaps = []
    for name, spec in sorted(tools.items()):
        provider = str(spec.get("provider", ""))
        if provider.startswith("depot:") and provider.split(":", 1)[1] in depot_ids:
            continue
        if provider.startswith("depot:"):
            gaps.append({"tool": name, "expects": provider, "reason": "declared artifact is not registered"})
            continue
        if provider.startswith("lane:"):
            gaps.append({"tool": name, "expects": provider,
                         "reason": "owner-managed lane: digests recorded, bytes not archived"})
    return gaps


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depot", type=Path, default=DEFAULT_DEPOT)
    parser.add_argument("--tools", type=Path, default=DEFAULT_TOOLS)
    parser.add_argument("--keep", action="store_true", help="Keep the scratch restore directory.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    manifest = load_manifest(args.depot)
    workdir = Path(tempfile.mkdtemp(prefix="depot-drill-"))
    results = []
    try:
        for artifact_id, entry in sorted(manifest.items()):
            source = args.depot / entry.get("relative_path", "")
            results.append(restore(entry, source, workdir))
    finally:
        if not args.keep:
            shutil.rmtree(workdir, ignore_errors=True)

    gaps = network_costs(set(manifest), args.tools)
    restored = [r for r in results if r["verified"] and r["usable"]]
    report = {
        "schema": SCHEMA,
        "depot": str(args.depot),
        "artifacts": len(results),
        "restored": len(restored),
        "failed": [r for r in results if not (r["verified"] and r["usable"])],
        "results": results,
        "needs_network": gaps,
        "ok": len(restored) == len(results),
    }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{report['restored']}/{report['artifacts']} artifacts restored from disk with no network")
        for item in results:
            mark = "ok  " if item["verified"] and item["usable"] else "FAIL"
            detail = item["detail"] or f"{item['kind']} {item['version']}"
            print(f"  {mark} {item['id']:44} {item['bytes']:>10,} B  {detail[:70]}")
        if gaps:
            print("  needs network for:")
            for gap in gaps:
                print(f"       {gap['tool']:10} {gap['expects']:32} {gap['reason']}")
        print("  drill OK" if report["ok"] else f"  drill FAILED: {len(report['failed'])} artifact(s)")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

