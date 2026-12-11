"""Distribution-ready seed user vault (K11, ``fb070``) -- pure core.

K11 turns the 2-file user-vault plate into a reviewed, digest-pinned seed
package and a conflict-safe installer:

- **Package (S1).** :func:`build_package` extracts the plate's seed files,
  stages them to a temp tree and runs the shipped K10 curation pipeline
  over them as ``shared``-root refs (``roots=`` injection, the same seam
  the K10 tests use). The build is refused unless every item is
  ``label == "seed"`` (licence-allowed shared item), ``status == "ok"``
  and not a duplicate. The manifest digest covers only the canonical
  ``{schema, seed_id, version, licence, files}`` core -- timestamps live
  outside it, mirroring K10's content-digest discipline.

- **Installer (S2).** :func:`plan_install` / :func:`apply_install` are
  create-only on fresh files and may overwrite only the upgrade case
  (installed sha == receipt sha != seed sha). Anything differing from
  the receipt is a ``conflict`` and is never overwritten. A missing or
  tampered receipt fails safe (every differing file is a conflict).
  Downgrades are refused. Ownership is recorded atomically in
  ``$UDOS_HOME/data/seed_install.json`` keyed by the resolved vault path
  (D3, mirroring ``vault_paths.json``).

Seed files carry YAML frontmatter with the declared licence, because the
K10 classify stage reads the licence from frontmatter; the staged bytes
are exactly the installed bytes, so an installed README is self-declaring.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from app.core.settings import settings
from app.services import curation_pipeline
from app.services.markdown_import_pipeline import RELEASE_LICENCE_IDS

log = logging.getLogger("ucore.seed_vault")

PACKAGE_SCHEMA = "ucore-seed-vault/1"
MANIFEST_NAME = "user_vault_seed.manifest.json"
RECEIPT_SCHEMA = "ucore-seed-install/1"

REPO_ROOT = Path(__file__).resolve().parents[3]
PLATE_PATH = REPO_ROOT / "plates" / "vault" / "user_vault_seed.yaml"
MANIFEST_PATH = PLATE_PATH.with_name(MANIFEST_NAME)

_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse_version(value: str) -> tuple[int, int, int]:
    parts = value.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"Invalid seed version: {value!r}")
    return int(parts[0]), int(parts[1]), int(parts[2])


def _compare_versions(left: str, right: str) -> int:
    """Return -1/0/1 for left <, ==, > right under semver ordering."""
    a, b = _parse_version(left), _parse_version(right)
    return (a > b) - (a < b)


class SeedPackageError(ValueError):
    """The plate cannot be built into a seed package, or a manifest is invalid."""


class SeedRefused(ValueError):
    """An install plan was refused (downgrade, unsafe path, ...)."""


def _remove_tree(root: Path) -> None:
    """Remove a builder staging tree without following symlinks."""
    if not root.exists() and not root.is_symlink():
        return
    if root.is_symlink() or root.is_file():
        root.unlink(missing_ok=True)
        return
    for child in sorted(root.iterdir(), reverse=True):
        _remove_tree(child)
    root.rmdir()


# ---------------------------------------------------------------------------
# S1 -- package manifest builder
# ---------------------------------------------------------------------------

def load_plate_document(plate_path: Path | None = None) -> dict[str, Any]:
    """Load the seed plate YAML (``plate:`` + K11's ``seed_package:`` sibling)."""
    path = Path(plate_path) if plate_path is not None else PLATE_PATH
    with path.open(encoding="utf-8") as stream:
        document = yaml.safe_load(stream)
    if not isinstance(document, dict):
        raise SeedPackageError(f"Seed plate {path} is not a YAML mapping.")
    if not isinstance(document.get("plate"), dict):
        raise SeedPackageError(f"Seed plate {path} has no 'plate' block.")
    if not isinstance(document.get("seed_package"), dict):
        raise SeedPackageError(
            f"Seed plate {path} has no 'seed_package' block (K11 distribution contract)."
        )
    return document


def _seed_files(document: dict[str, Any]) -> list[dict[str, str]]:
    entries = (document.get("plate") or {}).get("seed_files")
    if not isinstance(entries, list) or not entries:
        raise SeedPackageError("Seed plate lists no seed_files.")
    files: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise SeedPackageError("Each seed_files entry must be a mapping {path, content}.")
        raw_path = str(entry.get("path") or "").strip()
        content = entry.get("content")
        if not raw_path or not isinstance(content, str):
            raise SeedPackageError("Each seed_files entry needs a path and text content.")
        parts = [part for part in raw_path.replace("\\", "/").split("/") if part not in ("", ".")]
        if not parts or any(part == ".." for part in parts):
            raise SeedPackageError(f"Unsafe seed file path: {raw_path!r}")
        rel_path = "/".join(parts)
        if rel_path in seen:
            raise SeedPackageError(f"Duplicate seed file path: {rel_path!r}")
        seen.add(rel_path)
        files.append({"path": rel_path, "content": content})
    files.sort(key=lambda item: item["path"])
    return files


def _package_declaration(document: dict[str, Any]) -> dict[str, Any]:
    """Validate the top-level ``seed_package:`` block; zero renderer risk."""
    declaration = document.get("seed_package")
    if not isinstance(declaration, dict):
        raise SeedPackageError(
            "Seed plate has no 'seed_package' block (K11 distribution contract)."
        )
    schema = str(declaration.get("schema") or "").strip()
    if schema != PACKAGE_SCHEMA:
        raise SeedPackageError(
            f"seed_package.schema must be {PACKAGE_SCHEMA!r} (got {schema!r})."
        )
    seed_id = str(declaration.get("seed_id") or "").strip()
    if not seed_id:
        raise SeedPackageError("seed_package.seed_id is required.")
    licence = str(declaration.get("licence") or "").strip()
    if licence not in RELEASE_LICENCE_IDS:
        raise SeedPackageError(
            f"seed_package.licence {licence!r} is not in the K10 release allow-list "
            f"{sorted(RELEASE_LICENCE_IDS)}."
        )
    provenance = declaration.get("provenance")
    if not isinstance(provenance, dict) or not str(provenance.get("source") or "").strip():
        raise SeedPackageError("seed_package.provenance.source is required.")
    version = str((document.get("plate") or {}).get("version") or "").strip()
    if not _VERSION_RE.match(version):
        raise SeedPackageError(f"plate.version {version!r} is not semver.")
    return {
        "schema": schema,
        "seed_id": seed_id,
        "version": version,
        "licence": licence,
        "provenance": provenance,
    }


def _frontmatter(licence: str, title: str) -> str:
    # yaml.safe_dump appends a document-end marker ("...\n") that is invalid
    # inside a Markdown frontmatter block; build the two scalar lines directly
    # (both values are plain scalars here, licence already allow-listed).
    if not re.fullmatch(r"[A-Za-z0-9 _-]+", title):
        title = yaml.safe_dump(title).strip().removesuffix("...").strip()
    return f"---\ntitle: {title}\nlicence: {licence}\n---\n\n"


def build_package(
    plate_path: Path | None = None,
    *,
    staging_root: Path | None = None,
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Build the digest-pinned seed package from the plate.

    Returns ``(manifest, files)`` where ``files`` maps each relative path to
    its exact install bytes (frontmatter + plate content). The K10 pipeline
    runs over a staged copy as shared-root refs; the build is refused unless
    every item classifies ``seed`` with status ``ok`` and no duplicates.
    """
    document = load_plate_document(plate_path)
    declaration = _package_declaration(document)
    licence = declaration["licence"]

    contents: dict[str, bytes] = {}
    for entry in _seed_files(document):
        title = Path(entry["path"]).parent.name or entry["path"]
        text = _frontmatter(licence, title) + entry["content"]
        contents[entry["path"]] = text.encode("utf-8")

    owns_temp = staging_root is None
    staging = Path(staging_root) if staging_root is not None else Path(
        tempfile.mkdtemp(prefix="ucore-seed-stage-")
    )
    report: dict[str, Any]
    try:
        staging.mkdir(parents=True, exist_ok=True)
        for rel_path, data in contents.items():
            target = staging / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        refs = [{"root": "shared", "path": rel_path} for rel_path in sorted(contents)]
        roots = {"shared": staging, "user": staging, "public": staging}
        try:
            report = curation_pipeline.run_pipeline(refs, roots=roots)
        except curation_pipeline.CurationRefused as exc:
            raise SeedPackageError(f"K10 staging refused the seed batch: {exc}") from exc
    finally:
        if owns_temp:
            _remove_tree(staging)

    problems: list[str] = []
    for item in report["items"]:
        rel_path = item["rel_path"]
        if item.get("label") != "seed":
            problems.append(
                f"{rel_path}: classify label {item.get('label')!r} is not 'seed' "
                f"(reasons: {item.get('reasons')})"
            )
        if item.get("status") != "ok":
            problems.append(
                f"{rel_path}: validate status {item.get('status')!r} is not 'ok' "
                f"(errors: {item.get('errors')})"
            )
        if item.get("duplicate"):
            problems.append(
                f"{rel_path}: duplicate of {item.get('content_duplicate_of')}"
            )
    if problems:
        raise SeedPackageError(
            "Seed package refused by the K10 content contract:\n"
            + "\n".join(f"- {problem}" for problem in problems)
        )

    files = [
        {
            "path": rel_path,
            "sha256": _sha256_bytes(contents[rel_path]),
            "size": len(contents[rel_path]),
            "label": "seed",
        }
        for rel_path in sorted(contents)
    ]
    core = {
        "schema": PACKAGE_SCHEMA,
        "seed_id": declaration["seed_id"],
        "version": declaration["version"],
        "licence": licence,
        "files": files,
    }
    manifest = {
        **core,
        "provenance": declaration["provenance"],
        "digest": _sha256_bytes(_canonical(core).encode("utf-8")),
        "built_at": _now(),
    }
    return manifest, contents


def manifest_digest(core: dict[str, Any]) -> str:
    """Recompute the manifest digest over its canonical core."""
    payload = {
        "schema": core.get("schema"),
        "seed_id": core.get("seed_id"),
        "version": core.get("version"),
        "licence": core.get("licence"),
        "files": core.get("files"),
    }
    return _sha256_bytes(_canonical(payload).encode("utf-8"))


def validate_manifest(manifest: Any) -> dict[str, Any]:
    """Structural validation of a committed manifest; returns it unchanged."""
    if not isinstance(manifest, dict):
        raise SeedPackageError("Seed manifest must be a JSON object.")
    if manifest.get("schema") != PACKAGE_SCHEMA:
        raise SeedPackageError(f"Seed manifest schema must be {PACKAGE_SCHEMA!r}.")
    if not str(manifest.get("seed_id") or "").strip():
        raise SeedPackageError("Seed manifest seed_id is required.")
    version = str(manifest.get("version") or "")
    if not _VERSION_RE.match(version):
        raise SeedPackageError(f"Seed manifest version {version!r} is not semver.")
    licence = str(manifest.get("licence") or "")
    if licence not in RELEASE_LICENCE_IDS:
        raise SeedPackageError(
            f"Seed manifest licence {licence!r} is not in the K10 release allow-list."
        )
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise SeedPackageError("Seed manifest lists no files.")
    seen: set[str] = set()
    for entry in files:
        if not isinstance(entry, dict):
            raise SeedPackageError("Each manifest file entry must be an object.")
        rel_path = str(entry.get("path") or "")
        if not rel_path or rel_path.startswith(("/", "\\")) or ".." in Path(rel_path).parts:
            raise SeedPackageError(f"Unsafe manifest file path: {rel_path!r}")
        if rel_path in seen:
            raise SeedPackageError(f"Duplicate manifest file path: {rel_path!r}")
        seen.add(rel_path)
        if not _SHA256_RE.match(str(entry.get("sha256") or "")):
            raise SeedPackageError(f"{rel_path}: manifest sha256 is not a SHA-256 digest.")
        if not isinstance(entry.get("size"), int) or entry["size"] < 0:
            raise SeedPackageError(f"{rel_path}: manifest size must be a non-negative integer.")
    digest = str(manifest.get("digest") or "")
    if not _SHA256_RE.match(digest):
        raise SeedPackageError("Seed manifest digest is not a SHA-256 digest.")
    if manifest_digest(manifest) != digest:
        raise SeedPackageError("Seed manifest digest does not cover its core (tampered?).")
    return manifest


def load_manifest(path: Path | None = None) -> dict[str, Any]:
    """Load and validate the committed manifest beside the plate."""
    manifest_path = Path(path) if path is not None else MANIFEST_PATH
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SeedPackageError(
            f"Seed manifest not found: {manifest_path} "
            "(regenerate with `python3 scripts/check_seed_vault.py --write`)."
        ) from None
    except (OSError, json.JSONDecodeError) as exc:
        raise SeedPackageError(f"Seed manifest unreadable: {exc}") from exc
    return validate_manifest(raw)


def load_package(plate_path: Path | None = None) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Load the committed manifest and rebuild the exact install bytes.

    The manifest is the distribution identity; the plate is the content
    source. Both must agree, or the package is refused.
    """
    manifest = load_manifest()
    rebuilt, contents = build_package(plate_path)
    if rebuilt["digest"] != manifest["digest"]:
        raise SeedPackageError(
            "Committed seed manifest digest does not match the plate; "
            "regenerate with `python3 scripts/check_seed_vault.py --write`."
        )
    if rebuilt["seed_id"] != manifest["seed_id"] or rebuilt["version"] != manifest["version"]:
        raise SeedPackageError("Committed seed manifest identity disagrees with the plate.")
    return manifest, contents


# ---------------------------------------------------------------------------
# Receipt store ($UDOS_HOME/data/seed_install.json, D3)
# ---------------------------------------------------------------------------

def receipt_path(data_dir: Path | None = None) -> Path:
    if data_dir is not None:
        return Path(data_dir) / "seed_install.json"
    return settings.data_dir / "seed_install.json"


def _read_receipts(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _receipt_for(receipts: dict[str, Any], vault_key: str) -> dict[str, Any] | None:
    entry = receipts.get(vault_key)
    return entry if isinstance(entry, dict) else None


def _write_receipts(path: Path, receipts: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(receipts, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def load_receipt(vault: Path, receipt_file: Path | None = None) -> dict[str, Any] | None:
    """Return the recorded install receipt for ``vault`` (None if absent)."""
    path = receipt_file or receipt_path()
    key = str(Path(vault).resolve())
    return _receipt_for(_read_receipts(path), key)
