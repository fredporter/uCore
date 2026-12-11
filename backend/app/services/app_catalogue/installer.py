"""The one installer that stages, verifies and activates an application.

An installed application lives under ``UDOS_HOME/apps/<id>``:

    active.json                 which version is live, and what it replaced
    payload/<version>/          the verified artifact for one version
    previous/<version>/         the retained copy a rollback restores
    last-attempt.json           the failing step of the most recent attempt

Staging happens under ``UDOS_HOME/apps/staging/<id>`` and is scratch. Bytes are
hashed on copy, the install manifest records what was written, and the pointer is
replaced atomically only after a re-verification. A failure never touches
``active.json``: it writes ``last-attempt.json`` and raises.

This module installs a release artifact. It does not execute one (A02), download
one (A04) or remove one (A03); see ``refuse_removal``.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.artifact_store import (
    ArtifactRootRefused,
    ArtifactVerificationFailed,
    is_within,
    refuse_unsafe_root,
    restore_previous,
    retain_previous,
    sha256_file,
    write_json_atomic,
)
from app.core.canon_guard import canon_roots
from app.core.settings import settings
from app.services.app_catalogue.manifest import AppCatalogueError, validate_entry
from app.services.storage_admission import StorageAdmission

INSTALL_MANIFEST_NAME = "install-manifest.json"
ACTIVE_POINTER_NAME = "active.json"
LAST_ATTEMPT_NAME = "last-attempt.json"
INSTALL_SCHEMA = "ucore-app-install/1"
ACTIVE_SCHEMA = "ucore-app-active/1"
ATTEMPT_SCHEMA = "ucore-app-attempt/1"
DEFAULT_DEPOT_ROOT = Path(os.environ.get("SONIC_DEPOT_ROOT", "~/Code/Depot")).expanduser()

AppDestinationRefused = ArtifactRootRefused


class AppInstallError(RuntimeError):
    """Raised when an application cannot be installed; nothing was activated."""


class AppVerificationFailed(AppInstallError):
    """Raised when staged or installed bytes do not match their recorded digest."""


class AppRollbackUnavailable(AppInstallError):
    """Raised when there is no recorded previous version to restore."""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _app_id(entry: dict[str, Any]) -> str:
    app_id = str(entry.get("id") or "").strip()
    if not app_id:
        raise AppCatalogueError("entry.id: must be a non-empty string")
    return app_id


def apps_home() -> Path:
    """Mutable application state stays under UDOS_HOME, never in the checkout."""
    return Path(settings.udos_home).expanduser() / "apps"


def install_root(entry: dict[str, Any]) -> Path:
    """Return ``UDOS_HOME/apps/<id>`` for one entry."""
    return apps_home() / _app_id(entry)


def staging_root(entry: dict[str, Any]) -> Path:
    """Return the scratch staging root for one entry."""
    return apps_home() / "staging" / _app_id(entry)


def _guarded_roots() -> list[tuple[str, Path]]:
    guarded: list[tuple[str, Path]] = [
        ("the repository", Path(__file__).resolve().parents[4]),
        ("the Vault", Path(settings.vault_root).expanduser()),
        ("the Shared Vault", Path(settings.shared_vault_root).expanduser()),
    ]
    for index, root in enumerate(canon_roots()):
        guarded.append((f"Layer 0 canon #{index + 1}", Path(root).expanduser()))
    return guarded


def _guard(path: Path, *, kind: str) -> Path:
    return refuse_unsafe_root(path, _guarded_roots(), kind=kind)


def measurement_path(path: str | Path) -> Path:
    """Return the nearest existing directory, so capacity is measured on a real volume."""
    candidate = Path(path).expanduser()
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    return candidate


def read_active(root: str | Path) -> dict[str, Any] | None:
    """Return the recorded active version for an install root, if any."""
    pointer = Path(root).expanduser() / ACTIVE_POINTER_NAME
    if not pointer.is_file():
        return None
    try:
        data = json.loads(pointer.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def read_last_attempt(root: str | Path) -> dict[str, Any] | None:
    """Return the recorded failing attempt for an install root, if any."""
    record = Path(root).expanduser() / LAST_ATTEMPT_NAME
    if not record.is_file():
        return None
    try:
        data = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None

def _step(steps: list[dict[str, Any]], step: str, detail: str) -> None:
    steps.append({"step": step, "state": "completed", "detail": detail})


def _refuse_uninstallable(record: dict[str, Any]) -> None:
    """Refuse anything this card must not install, before a byte is written."""
    app_id = record["id"]
    release = record["release"]
    if record["type"] == "skill":
        # A06/D1: builtin skills publish as host-provided and externally
        # packaged Python/shell bundles may be catalogued, but neither is
        # staged here. The A02 executor runs reviewed applications in
        # containers only; packaged skill bundles stay refused.
        raise AppInstallError(
            f"{app_id}: a skill entry is published through the skills registry, "
            "not staged by the app installer; installing or executing externally "
            "packaged Python/shell bundles is refused — the A02 executor runs "
            "reviewed applications only (published, never staged or executed "
            "as a skill bundle)"
        )
    if release["source"] == "ollama":
        raise AppInstallError(
            f"{app_id}: model bytes stay Ollama-owned and are never staged through the "
            "app installer; use the durable download job "
            "(POST /api/assistant/models/pull) — the directions are opposite to a Depot "
            "install, deliberately"
        )
    if release["source"] != "depot":
        raise AppInstallError(
            f"{app_id}: provided by the host; installing a second copy beside "
            f"'{release.get('host_tool') or release.get('host_path')}' is not offered"
        )
    runtime = record["requirements"]["runtime"]
    if runtime != "native-binary":
        raise AppInstallError(
            f"{app_id}: runtime '{runtime}' would need a second managed environment; "
            "only a native-binary artifact is installed"
        )
    present = [
        conflict
        for conflict in record["conflicts_with"]
        if conflict.startswith("host-tool:")
        and shutil.which(conflict.split(":", 1)[1]) is not None
    ]
    if present:
        raise AppInstallError(
            f"{app_id}: conflicts with {present[0]}, which is present on this host; "
            "installing it would create a second copy"
        )


def _source_artifact(record: dict[str, Any], depot_root: str | Path | None) -> Path:
    """Locate the release artifact in the Depot. No network fetch happens here.

    A Depot artifact is stored under its id, optionally with the container suffix
    that says how it is packed (``demo-1.0.0.tar.gz``). The suffix is kept in the
    installed payload because it is part of what the bytes are.
    """
    artifact = str(record["release"]["artifact"])
    root = Path(DEFAULT_DEPOT_ROOT if depot_root is None else depot_root).expanduser()
    for base in (root / "artifacts", root):
        if not base.is_dir():
            continue
        exact = base / artifact
        if exact.is_file():
            return exact
        for candidate in sorted(base.glob(f"{artifact}.*")):
            if candidate.is_file():
                return candidate
    raise AppInstallError(
        f"{record['id']}: release artifact '{artifact}' is not present in {root}; "
        "uCore does not fetch release artifacts itself (A04 owns downloads)"
    )


def _copy_hashing(source: Path, target: Path) -> tuple[str, int]:
    """Copy ``source`` to ``target`` while hashing, so the digest describes the copy."""
    digest = hashlib.sha256()
    size = 0
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as reader, target.open("wb") as writer:
        for chunk in iter(lambda: reader.read(1 << 20), b""):
            digest.update(chunk)
            writer.write(chunk)
            size += len(chunk)
        writer.flush()
        os.fsync(writer.fileno())
    return digest.hexdigest(), size


def _verify_tree(directory: Path, files: list[dict[str, Any]], *, app_id: str) -> None:
    """Re-hash every recorded file under ``directory``."""
    for item in files:
        target = (directory / item["path"]).resolve()
        if not is_within(target, directory):
            raise AppVerificationFailed(f"{app_id}: {item['path']} escapes {directory}")
        if not target.is_file():
            raise AppVerificationFailed(f"{app_id}: {item['path']} is missing from {directory}")
        actual = sha256_file(target)
        if actual != item["sha256"]:
            raise AppVerificationFailed(
                f"{app_id}: {item['path']} hashes to {actual}, recorded {item['sha256']}"
            )
        if target.stat().st_size != item["bytes"]:
            raise AppVerificationFailed(
                f"{app_id}: {item['path']} is {target.stat().st_size} bytes, "
                f"recorded {item['bytes']}"
            )


def _record_attempt(
    root: Path,
    record: dict[str, Any],
    steps: list[dict[str, Any]],
    exc: BaseException,
    *,
    now: str,
    mission_id: str | None = None,
) -> None:
    """Record the failing step; the active pointer is left exactly as it was."""
    attempt = {
        "schema": ATTEMPT_SCHEMA,
        "id": record["id"],
        "attempted_at": now,
        "failed_step": steps[-1]["step"] if steps else "preflight",
        "error": str(exc),
        "steps": list(steps),
    }
    # Explicit Mission link on the attempt receipt only — never on
    # active.json, so historical installs stay mission-free.
    if mission_id:
        attempt["mission_id"] = mission_id
    try:
        write_json_atomic(root / LAST_ATTEMPT_NAME, attempt)
    except OSError:
        pass
def install(
    entry: dict[str, Any],
    *,
    depot_root: str | Path | None = None,
    now: str | None = None,
    mission_id: str | None = None,
) -> dict[str, Any]:
    """Stage, verify and activate one release artifact.

    Steps, in order: admit, download, verify, manifest, reverify, install, retain,
    activate, release. Any failure records the failing step in
    ``last-attempt.json``, leaves ``active.json`` untouched and raises.
    """
    record = validate_entry(entry)
    app_id = record["id"]
    release = record["release"]
    _refuse_uninstallable(record)

    version = release["version"] or str(release["sha256"])[:12]
    source = _source_artifact(record, depot_root)

    # The source digest is checked before anything is written: a bad artifact never
    # reaches staging, so a refusal cannot leave half a payload behind.
    source_digest = sha256_file(source)
    source_bytes = source.stat().st_size
    if source_digest != release["sha256"]:
        raise AppVerificationFailed(
            f"{app_id}: artifact digests to {source_digest}, the catalogue says "
            f"{release['sha256']}"
        )
    if source_bytes != release["bytes"]:
        raise AppVerificationFailed(
            f"{app_id}: artifact is {source_bytes} bytes, the catalogue says {release['bytes']}"
        )

    root = _guard(install_root(record), kind="install root")
    staging = _guard(staging_root(record), kind="staging root")
    moment = _utcnow() if now is None else now

    admission = StorageAdmission()
    decision = admission.admit(
        target=measurement_path(root),
        staging=measurement_path(staging),
        projected_peak_bytes=source_bytes,
        staging_bytes=source_bytes,
        purpose=f"install app {app_id}",
    )
    if not decision.allowed:
        raise AppInstallError(
            f"{app_id}: storage admission refused "
            f"({decision.binding_constraint or 'capacity'}); nothing was written"
        )

    steps: list[dict[str, Any]] = []
    _step(steps, "admit", f"reserved {source_bytes} bytes for {app_id} {version}")

    stage_dir = staging / version
    payload_dir = root / "payload" / version
    try:
        stage_dir.mkdir(parents=True, exist_ok=True)
        staged = stage_dir / source.name
        digest, size = _copy_hashing(source, staged)
        _step(steps, "download", f"{size} bytes staged from {source.name}")

        if digest != release["sha256"] or size != release["bytes"]:
            raise AppVerificationFailed(
                f"{app_id}: staged copy hashes to {digest} ({size} bytes), the catalogue "
                f"says {release['sha256']} ({release['bytes']} bytes)"
            )
        _step(steps, "verify", f"sha256 {digest}")

        files = [{"path": staged.name, "sha256": digest, "bytes": size}]
        install_manifest = {
            "schema": INSTALL_SCHEMA,
            "id": app_id,
            "version": version,
            "artifact": release["artifact"],
            "source_sha256": release["sha256"],
            "staged_at": moment,
            "licence": record["licence"],
            "files": files,
            "totals": {"files": len(files), "bytes": size},
        }
        write_json_atomic(stage_dir / INSTALL_MANIFEST_NAME, install_manifest)
        _step(steps, "manifest", f"recorded {INSTALL_MANIFEST_NAME}")

        _verify_tree(stage_dir, files, app_id=app_id)
        _step(steps, "reverify", "staged bytes match the manifest")

        payload_dir.mkdir(parents=True, exist_ok=True)
        for item in files:
            (payload_dir / item["path"]).write_bytes(stage_dir.joinpath(item["path"]).read_bytes())
        write_json_atomic(payload_dir / INSTALL_MANIFEST_NAME, install_manifest)
        _step(steps, "install", f"copied {len(files)} file(s) to {payload_dir}")

        prior = read_active(root)
        previous: dict[str, Any] | None = None
        if prior and prior.get("version"):
            retained_root = root / "previous" / str(prior["version"])
            retained = retain_previous(
                root / "payload" / str(prior["version"]),
                retained_root,
                prior.get("files") or [],
            )
            previous = {
                "version": prior.get("version"),
                "artifact": prior.get("artifact"),
                "sha256": prior.get("sha256"),
                "files": prior.get("files") or [],
                "totals": prior.get("totals") or {},
                "retained_at": str(retained_root),
                "retained_files": retained,
            }
            _step(steps, "retain", f"retained {previous['version']} at {retained_root}")

        state = "updating" if previous else "ready"
        active = {
            "schema": ACTIVE_SCHEMA,
            "id": app_id,
            "version": version,
            "artifact": release["artifact"],
            "sha256": release["sha256"],
            "licence": record["licence"],
            "installed_at": moment,
            "state": state,
            "payload": str(payload_dir),
            "files": files,
            "totals": {"files": len(files), "bytes": size},
            "previous": previous,
        }
        write_json_atomic(root / ACTIVE_POINTER_NAME, active)
        _step(steps, "activate", f"{app_id} {version} is {state}")
    except Exception as exc:
        _record_attempt(root, record, steps, exc, now=moment, mission_id=mission_id)
        raise
    finally:
        for reservation in decision.reservations:
            admission.release(reservation.id)
    _step(steps, "release", "storage reservation released")

    return {
        "success": True,
        "id": app_id,
        "version": version,
        "state": state,
        "steps": steps,
        "active": active,
        "stage_dir": str(stage_dir),
        **({"mission_id": mission_id} if mission_id else {}),
    }

def status(entry: dict[str, Any]) -> dict[str, Any]:
    """Report what is installed, whether its bytes still verify, and the last attempt."""
    record = validate_entry(entry)
    app_id = record["id"]
    root = install_root(record)
    attempt = read_last_attempt(root)
    active = read_active(root)
    if not active:
        return {
            "id": app_id,
            "install_root": str(root),
            "active": None,
            "state": "failed" if attempt else "missing",
            "verified": None,
            "unverified_files": [],
            "last_attempt": attempt,
        }

    payload_dir = root / "payload" / str(active.get("version"))
    unverified: list[str] = []
    for item in active.get("files") or []:
        if not isinstance(item, dict):
            continue
        rel_path = item.get("path")
        if not isinstance(rel_path, str) or not rel_path:
            unverified.append(str(rel_path))
            continue
        target = payload_dir / rel_path
        if not target.is_file() or sha256_file(target) != item.get("sha256"):
            unverified.append(rel_path)

    return {
        "id": app_id,
        "install_root": str(root),
        "active": active,
        "state": "unverified" if unverified else "ready",
        "verified": not unverified,
        "unverified_files": unverified,
        "last_attempt": attempt,
    }


def verify(entry: dict[str, Any]) -> dict[str, Any]:
    """Re-hash the active payload; raise when a byte no longer matches."""
    report = status(entry)
    if report["active"] is None:
        raise AppVerificationFailed(
            f"{report['id']}: nothing is installed at {report['install_root']}"
        )
    if report["unverified_files"]:
        raise AppVerificationFailed(
            f"{report['id']}: {len(report['unverified_files'])} file(s) no longer match the "
            f"install manifest: {', '.join(report['unverified_files'])}"
        )
    return report


def rollback(entry: dict[str, Any]) -> dict[str, Any]:
    """Restore the recorded previous version and keep both payload trees.

    The retained copy is verified before the pointer changes, so a refused rollback
    never half-applies. Nothing is deleted: the version rolled back from stays under
    ``payload/<version>`` and is recorded as the new ``previous``.
    """
    record = validate_entry(entry)
    app_id = record["id"]
    root = _guard(install_root(record), kind="install root")
    active = read_active(root)
    if not active:
        raise AppRollbackUnavailable(f"{app_id}: nothing is installed at {root}")
    previous = active.get("previous")
    if not isinstance(previous, dict) or not previous.get("version"):
        raise AppRollbackUnavailable(
            f"{app_id}: no previous version is recorded, so rollback cannot restore one"
        )

    previous_version = str(previous["version"])
    retained_root = Path(str(previous.get("retained_at") or root / "previous" / previous_version))
    try:
        restored = restore_previous(
            retained_root,
            root / "payload" / previous_version,
            previous.get("files") or [],
        )
    except ArtifactVerificationFailed as exc:
        raise AppVerificationFailed(f"{app_id}: rollback refused: {exc}") from exc

    rolled_back_from = {
        "version": active.get("version"),
        "artifact": active.get("artifact"),
        "sha256": active.get("sha256"),
        "files": active.get("files") or [],
        "totals": active.get("totals") or {},
        "retained_at": str(root / "payload" / str(active.get("version"))),
    }
    restored_doc = {
        "schema": ACTIVE_SCHEMA,
        "id": app_id,
        "version": previous_version,
        "artifact": previous.get("artifact"),
        "sha256": previous.get("sha256"),
        "licence": record["licence"],
        "installed_at": _utcnow(),
        "state": "ready",
        "payload": str(root / "payload" / previous_version),
        "files": previous.get("files") or [],
        "totals": previous.get("totals") or {},
        "previous": rolled_back_from,
    }
    write_json_atomic(root / ACTIVE_POINTER_NAME, restored_doc)
    return {
        "id": app_id,
        "rolled_back_from": active.get("version"),
        "rolled_back_to": previous_version,
        "restored_files": restored,
        "active": restored_doc,
    }


def refuse_removal(entry: dict[str, Any]) -> dict[str, Any]:
    """Refuse removal with a reason; data-preserving removal is a later card."""
    record = validate_entry(entry)
    return {
        "id": record["id"],
        "removable": False,
        "reason": (
            "Removing an installed application is not offered: data-preserving removal "
            "(uninstall that keeps the owner's data) is A03/C06. The payload, the active "
            "pointer and the retained previous version are left exactly as they are."
        ),
    }

