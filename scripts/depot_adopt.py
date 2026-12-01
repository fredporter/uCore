"""Adopt an untracked file into the Depot and declare it in the catalogue.

Owner: uCore Engineering tooling.

A file sitting under the Depot root that no manifest entry declares is invisible to
every check: ``depot_coverage`` compares manifest against catalogue, so a file in
neither agrees with nothing and reports clean. That is how ``bbclinux.zip`` — twenty-two
megabytes of BBC BASIC SDL — could sit in the Depot, restorable in principle and
untracked in fact.

Adoption is the fix, and it does both halves in one transaction:

1. hash the bytes and write a manifest entry, so ``depot_drill`` can verify and use it;
2. declare the title, edition and capsule in ``distribution_catalogue.json``, so
   ``depot_coverage`` can see the artifact as a deliberate choice with provenance.

    python3 scripts/depot_adopt.py --path artifacts/asset/bbclinux.zip \\
        --id bbcbasic-sdl-linux --kind runtime --version 6.15a \\
        --title "BBC BASIC for SDL 2.0" --licence "BBC BASIC licence"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_DEPOT = Path("~/Code/Depot").expanduser()
DEFAULT_CATALOGUE = Path(
    "~/Code/global-knowledge/datasets/distribution_catalogue.json"
).expanduser()
RECEIPTS = Path("~/Code/.udos/receipts").expanduser()


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bundle_digest(directory: Path) -> tuple[str, int]:
    """Content identity for a directory treated as one artifact.

    A font tree is not an archive, and tarring it just to hash it would duplicate the
    bytes. A digest over sorted (path, hash) pairs is the same proof with no copy: change
    any file inside and the bundle digest changes.
    """
    lines = []
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            lines.append(f"{sha256_of(path)}  {path.relative_to(directory).as_posix()}")
    return hashlib.sha256("\n".join(lines).encode()).hexdigest(), len(lines)


def adopt(
    depot: Path,
    catalogue: dict[str, Any],
    *,
    relative_path: str,
    artifact_id: str,
    kind: str,
    version: str,
    title: str,
    licence: str,
    provenance: str = "",
    bundle: bool = False,
) -> dict[str, Any]:
    """Write the manifest entry and the catalogue declaration. Returns a summary."""
    target = depot / relative_path
    if bundle and not target.is_dir():
        raise SystemExit(f"{target} is not a directory")
    if not bundle and not target.is_file():
        raise SystemExit(f"{target} does not exist")
    if not str(target.resolve()).startswith(str(depot.resolve())):
        raise SystemExit(f"{target} is outside the Depot")

    manifest_path = depot / "depot_manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    )
    if bundle:
        digest, file_count = bundle_digest(target)
        stats = {"sha256": digest, "files": file_count, "size_bytes": sum(
            path.stat().st_size for path in target.rglob("*") if path.is_file()
        )}
    else:
        digest = sha256_of(target)
        stats = {"sha256": digest, "size_bytes": target.stat().st_size}

    # An id that names two different things is worse than no id: refuse a silent repoint.
    existing = manifest.get(artifact_id)
    if existing and existing.get("sha256") != digest:
        raise SystemExit(
            f"{artifact_id} is already tracked with a different digest; adopt under a new id"
        )
    manifest[artifact_id] = {
        "id": artifact_id,
        "kind": "bundle" if bundle else kind,
        "version": version,
        "file_name": target.name,
        "relative_path": relative_path,
        **stats,
        "upstream_url": provenance,
        "added_at": datetime.now(UTC).isoformat(),
        "target_profiles": [],
        "description": (
            f"adopted as a directory bundle at {relative_path}" if bundle
            else f"adopted from an untracked file at {relative_path}"
        ),
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # The artifact id is the honest title id: trimming its last segment produced
    # titles called "retro" and "sonic-font" for two font collections.
    title_id = artifact_id
    entry = next((item for item in catalogue["titles"] if item["id"] == title_id), None)
    if entry is None:
        entry = {
            "id": title_id,
            "title": title,
            "summary": f"{title}, adopted into the Depot as an offline-restorable artifact",
            "provenance": "local-asset",
            "license": licence,
            "upstream_url": provenance,
            "editions": [],
        }
        catalogue["titles"].append(entry)
        catalogue["titles"].sort(key=lambda item: item["id"])

    edition = {
        "id": artifact_id,
        "treatment": "authentic",
        "status": "release",
        "media_policy": "bundled",
        "resolved_ref": version,
        "capsules": [{
            "id": artifact_id,
            "kind": kind,
            "version": version,
            "file_name": target.name if not bundle else relative_path,
            **stats,
        }],
    }
    entry["editions"] = [item for item in entry["editions"] if item["id"] != edition["id"]]
    entry["editions"].append(edition)
    entry["editions"].sort(key=lambda item: item["id"])

    return {"artifact": artifact_id, "title": title_id, "relative_path": relative_path, **stats}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depot", type=Path, default=DEFAULT_DEPOT)
    parser.add_argument("--catalogue", type=Path, default=DEFAULT_CATALOGUE)
    parser.add_argument("--path", required=True, help="Path relative to the Depot root.")
    parser.add_argument("--id", required=True, dest="artifact_id")
    parser.add_argument("--kind", required=True)
    parser.add_argument("--version", default="")
    parser.add_argument("--title", required=True)
    parser.add_argument("--licence", default="")
    parser.add_argument("--provenance", default="")
    parser.add_argument("--bundle", action="store_true", help="Adopt a directory as one artifact.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    catalogue = json.loads(args.catalogue.read_text(encoding="utf-8"))
    if args.dry_run:
        target = args.depot / args.path
        print(
            f"would adopt {args.path} as {args.artifact_id} "
            f"(sha256 {sha256_of(target)[:12]}…, {target.stat().st_size} bytes)"
        )
        return 0

    summary = adopt(
        args.depot,
        catalogue,
        relative_path=args.path,
        artifact_id=args.artifact_id,
        kind=args.kind,
        version=args.version,
        title=args.title,
        licence=args.licence,
        provenance=args.provenance,
        bundle=args.bundle,
    )
    args.catalogue.write_text(json.dumps(catalogue, indent=2) + "\n", encoding="utf-8")

    RECEIPTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    receipt = RECEIPTS / f"depot-adopt-{stamp}.json"
    receipt.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({**summary, "receipt": str(receipt)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

