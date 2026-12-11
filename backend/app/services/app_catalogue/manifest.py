"""The reviewed app catalogue contract.

uCore offers an application for installation only when a reviewed catalogue entry
says where its bytes come from, who owns it, what it conflicts with and what the
host must already provide. This module is the only reader and validator of that
file; :mod:`app.services.app_catalogue.resolver` decides what the host actually
has, and :mod:`app.services.app_catalogue.installer` is the only writer of an
installed payload.

Integrity policy is fail-closed. ``release.signature: null`` records a digest-only
release and is accepted; a *declared* signature cannot be verified yet, so it is
refused until a trust root exists (operator decision D4).

Entries whose bytes come from the host (``release.source: host-tool``) are never
installable: the resolver reports them as provided by the host instead. Nothing in
this module writes to disk.

A reviewed ``type: application`` entry may also carry an optional ``execution``
block (A02/C05): the contract the server-owned container executor runs under —
a digest-pinned image, an argv entrypoint, named mounts, a network mode,
secret *names* and resource limits. Validation here is structural only; the
executor (``runner``/``runs``) owns preflight and lifecycle, and it never
pulls an image the catalogue did not pin.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

CATALOGUE_SCHEMA = "ucore-app-catalogue/1"
CATALOGUE_FILE_NAME = "app-catalogue.json"
_REPO_ROOT = Path(__file__).resolve().parents[4]
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ArtifactType(str, Enum):
    """What the catalogue entry installs."""

    APPLICATION = "application"
    MODEL = "model"
    SKILL = "skill"


class AppState(str, Enum):
    """The state one catalogue entry is in on this host."""

    PROVIDED_BY_HOST = "provided-by-host"
    MISSING_RUNTIME = "missing-runtime"
    UNAVAILABLE = "unavailable"
    AVAILABLE = "available"
    DOWNLOADING = "downloading"
    VERIFYING = "verifying"
    READY = "ready"
    UPDATING = "updating"
    FAILED = "failed"


RELEASE_SOURCES = frozenset({"host-tool", "depot", "ollama"})
PLATFORM_OS = frozenset({"macos", "linux"})
PLATFORM_CPU = frozenset({"arm64", "x86_64"})
RUNTIMES = frozenset({"native-binary", "python-package", "node-package", "undeclared"})
REVIEW_STATUSES = frozenset({"reviewed", "discovered-unqualified"})
REVIEWED_LICENCES = frozenset(
    {"MIT", "Apache-2.0", "BSD-3-Clause", "ISC", "CC0-1.0", "public-domain"}
)

# --- A02/C05 execution contract (first pass) ---------------------------------
# ``kind: container`` is the only first-pass kind. The image must be pinned by
# digest (``name@sha256:<64hex>``); a tag-only or floating reference is refused.
# Mounts are named and unique; inputs are always read-only, only outputs may be
# read-write. Networking is ``none`` or ``loopback`` only. Credentials are secret
# *names* in the SecretStore's vocabulary — never values. Limits are bounded by
# in-code ceilings so a catalogue typo cannot mint an unbounded run.
EXECUTION_KINDS = frozenset({"container"})
EXECUTION_NETWORKS = frozenset({"none", "loopback"})
EXECUTION_MOUNT_ACCESS = frozenset({"ro", "rw"})
_MOUNT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_SECRET_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_IMAGE_RE = re.compile(r"^.+@sha256:[0-9a-f]{64}$")
# Ceilings mirror the ROUNDTABLE_LIMITS style: a reviewed entry declares its
# needs, but never beyond what one bounded manual run may consume.
EXECUTION_LIMIT_CEILINGS = {
    "cpus": 8,
    "memory_bytes": 8 * 1024**3,
    "pids": 512,
    "timeout_seconds": 3600,
    "output_bytes": 2 * 1024**3,
    "log_bytes": 16 * 1024**2,
}
EXECUTION_LIMIT_DEFAULTS = {
    "cpus": 2,
    "memory_bytes": 2 * 1024**3,
    "pids": 128,
    "timeout_seconds": 600,
    "output_bytes": 256 * 1024**2,
    "log_bytes": 4 * 1024**2,
}
EXECUTION_BLOCK_KEYS = frozenset(
    {"kind", "image", "entrypoint", "mounts", "network", "credentials", "limits"}
)
EXECUTION_MOUNT_KEYS = frozenset({"name", "kind", "target", "access"})
EXECUTION_LIMIT_KEYS = frozenset(EXECUTION_LIMIT_CEILINGS)


class AppCatalogueError(ValueError):
    """Raised when a catalogue entry is missing, unreadable or invalid.

    The message always begins with the offending field path, for example
    ``entries[0].release.sha256: must be 64 hexadecimal characters``.
    """


def _fail(field: str, message: str) -> None:
    raise AppCatalogueError(f"{field}: {message}")


def _require_mapping(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(field, "must be an object")
    return value


def _require_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        _fail(field, "must be a list")
    return value


def _require_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(field, "must be a non-empty string")
    return value.strip()


def _optional_text(value: Any, field: str) -> str | None:
    if value is None:
        return None
    return _require_text(value, field)


def _require_int(value: Any, field: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(field, "must be an integer")
    if minimum is not None and value < minimum:
        _fail(field, f"must be at least {minimum}")
    return value


def _require_slug(value: Any, field: str) -> str:
    text = _require_text(value, field)
    if not _SLUG_RE.match(text):
        _fail(field, "must be a lowercase identifier of letters, digits, dot, dash or underscore")
    return text


def _require_date(value: Any, field: str) -> str:
    text = _require_text(value, field)
    try:
        date.fromisoformat(text)
    except ValueError:
        _fail(field, "must be a calendar date, for example 2026-12-10")
    return text


def _require_timestamp(value: Any, field: str) -> str:
    text = _require_text(value, field)
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        _fail(field, "must be an ISO-8601 timestamp")
    return text
def _validate_provenance(raw: Any, field: str) -> dict[str, Any]:
    provenance = _require_mapping(raw, field)
    normalized: dict[str, Any] = {
        "source": _require_text(provenance.get("source"), f"{field}.source"),
        "attribution": _require_text(provenance.get("attribution"), f"{field}.attribution"),
    }
    if provenance.get("retrieved_at") is not None:
        normalized["retrieved_at"] = _require_timestamp(
            provenance["retrieved_at"], f"{field}.retrieved_at"
        )
    return normalized


def _validate_release(raw: Any, field: str) -> dict[str, Any]:
    """Validate where the bytes come from, and refuse anything unverifiable."""
    release = _require_mapping(raw, field)
    source = _require_text(release.get("source"), f"{field}.source")
    if source not in RELEASE_SOURCES:
        _fail(f"{field}.source", f"must be one of {', '.join(sorted(RELEASE_SOURCES))}")

    if release.get("signature") is not None:
        _fail(
            f"{field}.signature",
            "a declared signature cannot be verified until a trust root is configured; "
            "record null for a digest-only release",
        )

    normalized: dict[str, Any] = {
        "source": source,
        "version": _optional_text(release.get("version"), f"{field}.version"),
        "signature": None,
    }
    digest = release.get("sha256")
    size = release.get("bytes")

    if source == "ollama":
        # Reviewed offline pack: Ollama owns the bytes. install() refuses these
        # and points at the durable download job (S1); resolver checks the
        # post-pull digest. Signature stays null (digest-only, D4 inherited).
        model_ref = _require_text(release.get("model_ref"), f"{field}.model_ref")
        try:
            from app.services.local_assistant import validate_model_reference

            validate_model_reference(model_ref)
        except ValueError as exc:
            _fail(f"{field}.model_ref", str(exc))
        expected = release.get("expected_digest")
        if expected is not None:
            expected = _require_text(expected, f"{field}.expected_digest").lower()
            if not _SHA256_RE.match(expected):
                _fail(f"{field}.expected_digest", "must be 64 hexadecimal characters")
        if digest is not None or size is not None:
            _fail(
                f"{field}.sha256",
                "an ollama release is pulled by Ollama, so it carries no staged digest",
            )
        normalized.update(
            {
                "host_tool": None,
                "host_path": None,
                "artifact": None,
                "sha256": None,
                "bytes": None,
                "model_ref": model_ref,
                "expected_digest": expected,
            }
        )
        return normalized

    if source == "host-tool":
        host_tool = _optional_text(release.get("host_tool"), f"{field}.host_tool")
        host_path = _optional_text(release.get("host_path"), f"{field}.host_path")
        if host_tool is None and host_path is None:
            _fail(
                f"{field}.host_tool",
                "a host-tool release must name the host tool or the owner-managed path "
                "its bytes come from",
            )
        if host_tool is not None:
            host_tool = _require_slug(host_tool, f"{field}.host_tool")
        if digest is not None or size is not None:
            _fail(
                f"{field}.sha256",
                "a host-tool release is not staged by uCore, so it carries no digest",
            )
        normalized.update(
            {
                "host_tool": host_tool,
                "host_path": host_path,
                "artifact": None,
                "sha256": None,
                "bytes": None,
            }
        )
        return normalized

    # depot: uCore stages these bytes, so the digest and size are mandatory.
    artifact = _require_slug(release.get("artifact"), f"{field}.artifact")
    if digest is None:
        _fail(f"{field}.sha256", "a depot release must declare the artifact digest")
    digest = _require_text(digest, f"{field}.sha256").lower()
    if not _SHA256_RE.match(digest):
        _fail(f"{field}.sha256", "must be 64 hexadecimal characters")
    if size is None:
        _fail(f"{field}.bytes", "a depot release must declare the artifact size")
    normalized.update(
        {
            "host_tool": None,
            "host_path": None,
            "artifact": artifact,
            "sha256": digest,
            "bytes": _require_int(size, f"{field}.bytes", minimum=0),
        }
    )
    return normalized


def _validate_platform(raw: Any, field: str) -> dict[str, list[str]]:
    platform = _require_mapping(raw, field)
    normalized: dict[str, list[str]] = {}
    for key, allowed in (("os", PLATFORM_OS), ("cpu", PLATFORM_CPU)):
        values = _require_list(platform.get(key), f"{field}.{key}")
        if not values:
            _fail(f"{field}.{key}", f"must list at least one of {', '.join(sorted(allowed))}")
        seen: list[str] = []
        for index, value in enumerate(values):
            text = _require_text(value, f"{field}.{key}[{index}]")
            if text not in allowed:
                _fail(
                    f"{field}.{key}[{index}]",
                    f"'{text}' is not one of {', '.join(sorted(allowed))}",
                )
            if text in seen:
                _fail(f"{field}.{key}[{index}]", f"duplicate value '{text}'")
            seen.append(text)
        normalized[key] = seen
    return normalized


def _validate_skill_block(raw: Any, field: str) -> dict[str, Any]:
    """Validate the optional ``skill`` block of a ``type: skill`` entry (A06/D1/D6/D7).

    Publishing a reviewed skill manifest is not executing it: the block names
    the registry skill, its declared dependencies and what disabling does.
    External Python/shell bundles may be catalogued here; this installer never
    stages them, and the A02 executor runs reviewed *applications* only —
    packaged skill-bundle execution stays refused.
    """
    block = _require_mapping(raw, field)
    requires_raw = _require_mapping(block.get("requires"), f"{field}.requires")

    def _names(key: str) -> list[str]:
        values = _require_list(requires_raw.get(key), f"{field}.requires.{key}")
        seen: list[str] = []
        for index, value in enumerate(values):
            name = _require_slug(value, f"{field}.requires.{key}[{index}]")
            if name in seen:
                _fail(f"{field}.requires.{key}[{index}]", f"duplicate value '{name}'")
            seen.append(name)
        return seen

    return {
        "skill_id": _require_slug(block.get("skill_id"), f"{field}.skill_id"),
        "requires": {
            "extensions": _names("extensions"),
            "apps": _names("apps"),
            "capabilities": _names("capabilities"),
        },
        "uninstall_effects": _require_text(
            block.get("uninstall_effects"), f"{field}.uninstall_effects"
        ),
    }


def _validate_execution_target(target: Any, field: str) -> str:
    """One in-container mount target: absolute POSIX path, no escape tricks."""
    text = _require_text(target, field)
    if not text.startswith("/") or text == "/":
        _fail(field, "must be an absolute in-container path other than '/'")
    if any(part in ("..", ".", "") for part in text.split("/")[1:]):
        _fail(field, "must not contain '.' or '..' segments")
    return text


def _validate_execution_limits(raw: Any, field: str) -> dict[str, Any]:
    limits: dict[str, Any] = dict(EXECUTION_LIMIT_DEFAULTS)
    if raw is None:
        return limits
    raw_limits = _require_mapping(raw, field)
    for key in sorted(raw_limits):
        if key not in EXECUTION_LIMIT_KEYS:
            _fail(f"{field}.{key}", "unknown limit key; refused rather than ignored")
    for key, ceiling in EXECUTION_LIMIT_CEILINGS.items():
        if key not in raw_limits:
            continue
        lfield = f"{field}.{key}"
        value = raw_limits[key]
        if key == "cpus":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                _fail(lfield, "must be a number")
            if value <= 0:
                _fail(lfield, "must be greater than 0")
            if value > ceiling:
                _fail(lfield, f"must not exceed the ceiling of {ceiling}")
            limits[key] = value
        else:
            ivalue = _require_int(value, lfield, minimum=1)
            if ivalue > ceiling:
                _fail(lfield, f"must not exceed the ceiling of {ceiling}")
            limits[key] = ivalue
    return limits


def _validate_execution_mounts(raw: Any, field: str) -> list[dict[str, Any]]:
    if raw is None:
        return []
    raw_mounts = _require_list(raw, field)
    mounts: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    seen_targets: set[str] = set()
    for index, value in enumerate(raw_mounts):
        mfield = f"{field}.mounts[{index}]"
        mount = _require_mapping(value, mfield)
        for key in sorted(mount):
            if key not in EXECUTION_MOUNT_KEYS:
                _fail(f"{mfield}.{key}", "unknown mount key; refused rather than ignored")
        name = _require_text(mount.get("name"), f"{mfield}.name")
        if not _MOUNT_NAME_RE.match(name):
            _fail(f"{mfield}.name", "must be a lowercase identifier of letters, digits, dash or underscore")
        if name in seen_names:
            _fail(f"{mfield}.name", f"duplicate mount name '{name}'")
        seen_names.add(name)
        mkind = _require_text(mount.get("kind"), f"{mfield}.kind")
        if mkind not in ("input", "output"):
            _fail(f"{mfield}.kind", "must be 'input' or 'output'")
        target = _validate_execution_target(mount.get("target"), f"{mfield}.target")
        if target in seen_targets:
            _fail(f"{mfield}.target", f"duplicate mount target '{target}'")
        seen_targets.add(target)
        access = _require_text(mount.get("access"), f"{mfield}.access")
        if access not in EXECUTION_MOUNT_ACCESS:
            _fail(f"{mfield}.access", "must be 'ro' or 'rw'")
        if mkind == "input" and access != "ro":
            _fail(f"{mfield}.access", "an input mount must be read-only ('ro'); only outputs may be 'rw'")
        if mkind == "output" and access != "rw":
            _fail(f"{mfield}.access", "an output mount must be read-write ('rw') so the run can write results")
        mounts.append({"name": name, "kind": mkind, "target": target, "access": access})
    return mounts


def _validate_execution_block(raw: Any, field: str) -> dict[str, Any]:
    """Validate the optional ``execution`` block of a reviewed application (A02).

    Structural only: digest-pinned image, argv entrypoint (never a shell
    string), named mounts (inputs ``ro``, outputs ``rw``), ``none``/``loopback``
    networking, secret *names* and ceiling-bounded limits. Unknown keys are
    refused so a typo cannot silently widen the executor's authority.
    """
    block = _require_mapping(raw, field)
    for key in sorted(block):
        if key not in EXECUTION_BLOCK_KEYS:
            _fail(f"{field}.{key}", "unknown execution key; refused rather than ignored")
    kind = _require_text(block.get("kind"), f"{field}.kind")
    if kind not in EXECUTION_KINDS:
        _fail(f"{field}.kind", f"must be one of {', '.join(sorted(EXECUTION_KINDS))}")
    image = _require_text(block.get("image"), f"{field}.image")
    if not _IMAGE_RE.match(image):
        _fail(
            f"{field}.image",
            "must be pinned by digest as '<image>@sha256:<64 hexadecimal characters>'; "
            "tag-only and floating references are refused, and the executor never pulls",
        )
    if isinstance(block.get("entrypoint"), str):
        _fail(
            f"{field}.entrypoint",
            "must be an argv list, never a shell string",
        )
    argv_raw = _require_list(block.get("entrypoint"), f"{field}.entrypoint")
    if not argv_raw:
        _fail(f"{field}.entrypoint", "must be a non-empty argv list, never a shell string")
    entrypoint: list[str] = []
    for index, value in enumerate(argv_raw):
        entrypoint.append(_require_text(value, f"{field}.entrypoint[{index}]"))
    if not entrypoint[0].startswith("/"):
        _fail(
            f"{field}.entrypoint[0]",
            "must be an absolute in-container executable path; PATH lookup is refused",
        )
    credentials: list[str] = []
    if block.get("credentials") is not None:
        raw_credentials = _require_list(block["credentials"], f"{field}.credentials")
        for index, value in enumerate(raw_credentials):
            name = _require_text(value, f"{field}.credentials[{index}]")
            if not _SECRET_NAME_RE.match(name):
                _fail(
                    f"{field}.credentials[{index}]",
                    "must be a secret name, never a value",
                )
            if name in credentials:
                _fail(f"{field}.credentials[{index}]", f"duplicate credential '{name}'")
            credentials.append(name)
    network = block.get("network")
    if network is None:
        network = "none"
    else:
        network = _require_text(network, f"{field}.network")
        if network not in EXECUTION_NETWORKS:
            _fail(f"{field}.network", f"must be one of {', '.join(sorted(EXECUTION_NETWORKS))}")
    return {
        "kind": kind,
        "image": image,
        "entrypoint": entrypoint,
        "mounts": _validate_execution_mounts(block.get("mounts"), field),
        "network": network,
        "credentials": credentials,
        "limits": _validate_execution_limits(block.get("limits"), f"{field}.limits"),
    }


def _validate_requirements(raw: Any, field: str, *, review_status: str) -> dict[str, Any]:
    requirements = _require_mapping(raw, field)
    tools = _require_list(requirements.get("host_tools"), f"{field}.host_tools")
    host_tools: list[str] = []
    for index, value in enumerate(tools):
        tool = _require_slug(value, f"{field}.host_tools[{index}]")
        if tool in host_tools:
            _fail(f"{field}.host_tools[{index}]", f"duplicate host tool '{tool}'")
        host_tools.append(tool)

    runtime = _require_text(requirements.get("runtime"), f"{field}.runtime")
    if runtime not in RUNTIMES:
        _fail(f"{field}.runtime", f"must be one of {', '.join(sorted(RUNTIMES))}")
    if review_status == "reviewed" and runtime == "undeclared":
        _fail(
            f"{field}.runtime",
            "a reviewed entry must declare its runtime; 'undeclared' is for "
            "discovered-unqualified rows only",
        )
    normalized: dict[str, Any] = {
        "host_tools": host_tools,
        "runtime": runtime,
        "disk_bytes": _require_int(
            requirements.get("disk_bytes"), f"{field}.disk_bytes", minimum=0
        ),
    }
    if requirements.get("memory_bytes") is not None:
        normalized["memory_bytes"] = _require_int(
            requirements.get("memory_bytes"), f"{field}.memory_bytes", minimum=0
        )
    return normalized


def validate_entry(entry: Any, *, field: str = "entry") -> dict[str, Any]:
    """Validate one catalogue entry and return it normalized."""
    entry = _require_mapping(entry, field)
    app_id = _require_slug(entry.get("id"), f"{field}.id")

    app_type = _require_text(entry.get("type"), f"{field}.type")
    if app_type not in {item.value for item in ArtifactType}:
        _fail(
            f"{field}.type",
            f"must be one of {', '.join(sorted(item.value for item in ArtifactType))}",
        )

    review_status = _require_text(entry.get("review_status"), f"{field}.review_status")
    if review_status not in REVIEW_STATUSES:
        _fail(
            f"{field}.review_status",
            f"must be one of {', '.join(sorted(REVIEW_STATUSES))}",
        )

    licence = _require_text(entry.get("licence"), f"{field}.licence")
    if review_status == "reviewed" and licence not in REVIEWED_LICENCES:
        _fail(
            f"{field}.licence",
            f"'{licence}' is not on the reviewed licence allow-list "
            f"({', '.join(sorted(REVIEWED_LICENCES))})",
        )

    normalized: dict[str, Any] = {
        "id": app_id,
        "name": _require_text(entry.get("name"), f"{field}.name"),
        "type": app_type,
        "owner": _require_text(entry.get("owner"), f"{field}.owner"),
        "review_status": review_status,
        "licence": licence,
        "provenance": _validate_provenance(entry.get("provenance"), f"{field}.provenance"),
        "release": _validate_release(entry.get("release"), f"{field}.release"),
        "platform": _validate_platform(entry.get("platform"), f"{field}.platform"),
        "requirements": _validate_requirements(
            entry.get("requirements"), f"{field}.requirements", review_status=review_status
        ),
    }

    if review_status == "reviewed":
        normalized["reviewed_at"] = _require_date(
            entry.get("reviewed_at"), f"{field}.reviewed_at"
        )
    else:
        normalized["reviewed_at"] = _optional_text(
            entry.get("reviewed_at"), f"{field}.reviewed_at"
        )

    if app_type == "model" and normalized["release"].get("source") != "ollama":
        _fail(f"{field}.release.source", "a model entry must use release.source 'ollama'")
    if normalized["release"].get("source") == "ollama" and app_type != "model":
        _fail(f"{field}.type", "release.source 'ollama' is only for type 'model' entries")

    if app_type == "skill":
        # Handled below, after conflicts, so the field order stays readable;
        # a skill entry without the block would name nothing to publish.
        pass
    elif entry.get("skill") is not None:
        _fail(f"{field}.skill", "a 'skill' block is only valid on a type 'skill' entry")

    if entry.get("execution") is not None:
        if app_type != "application":
            _fail(
                f"{field}.execution",
                "an 'execution' block is only valid on a type 'application' entry; "
                "skill and model execution stay refused until their own cards land",
            )
        if review_status != "reviewed":
            _fail(
                f"{field}.execution",
                "an 'execution' block requires a reviewed entry; discovered-unqualified "
                "rows never declare a runnable contract",
            )
        normalized["execution"] = _validate_execution_block(
            entry.get("execution"), f"{field}.execution"
        )

    for key in ("description", "homepage", "note"):
        if entry.get(key) is not None:
            normalized[key] = _require_text(entry[key], f"{field}.{key}")

    conflicts: list[str] = []
    raw_conflicts = _require_list(entry.get("conflicts_with", []), f"{field}.conflicts_with")
    for index, value in enumerate(raw_conflicts):
        target = _require_text(value, f"{field}.conflicts_with[{index}]")
        if target.startswith("host-tool:"):
            _require_slug(target.split(":", 1)[1], f"{field}.conflicts_with[{index}]")
        else:
            if target.startswith("app:"):
                target = target.split(":", 1)[1]
            _require_slug(target, f"{field}.conflicts_with[{index}]")
        if target in (app_id, f"app:{app_id}"):
            _fail(
                f"{field}.conflicts_with[{index}]",
                "an entry cannot conflict with itself",
            )
        if target in conflicts:
            _fail(f"{field}.conflicts_with[{index}]", f"duplicate conflict '{target}'")
        conflicts.append(target)
    normalized["conflicts_with"] = conflicts

    if app_type == "skill":
        normalized["skill"] = _validate_skill_block(
            entry.get("skill"), f"{field}.skill"
        )
    return normalized
def validate_catalogue(catalogue: Any) -> dict[str, Any]:
    """Validate a whole catalogue file and return it normalized."""
    catalogue = _require_mapping(catalogue, "catalogue")
    if _require_text(catalogue.get("schema"), "schema") != CATALOGUE_SCHEMA:
        _fail("schema", f"must be '{CATALOGUE_SCHEMA}'")

    schema_version = _require_int(catalogue.get("schema_version"), "schema_version", minimum=1)
    reviewed = _require_date(catalogue.get("reviewed"), "reviewed")
    owner = _require_text(catalogue.get("owner"), "owner")

    raw_entries = _require_list(catalogue.get("entries"), "entries")
    if not raw_entries:
        _fail("entries", "must list at least one catalogue entry")

    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_entries):
        entry = validate_entry(raw, field=f"entries[{index}]")
        if entry["id"] in seen:
            _fail(f"entries[{index}].id", f"duplicate catalogue id '{entry['id']}'")
        seen.add(entry["id"])
        entries.append(entry)

    for index, entry in enumerate(entries):
        for position, conflict in enumerate(entry["conflicts_with"]):
            if conflict.startswith("host-tool:"):
                continue
            if conflict not in seen:
                _fail(
                    f"entries[{index}].conflicts_with[{position}]",
                    f"'{conflict}' is neither a catalogue entry nor a host tool",
                )

    normalized: dict[str, Any] = {
        "schema": CATALOGUE_SCHEMA,
        "schema_version": schema_version,
        "reviewed": reviewed,
        "owner": owner,
        "entries": entries,
    }
    if catalogue.get("description") is not None:
        normalized["description"] = _require_text(catalogue["description"], "description")
    return normalized


def catalogue_path() -> Path:
    """Return the committed catalogue path inside this checkout."""
    return _REPO_ROOT / "config" / CATALOGUE_FILE_NAME


def load_catalogue(path: str | Path | None = None) -> dict[str, Any]:
    """Read and validate the catalogue file from disk."""
    resolved = Path(path).expanduser() if path is not None else catalogue_path()
    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise AppCatalogueError(f"catalogue: not found: {resolved}") from None
    except (OSError, json.JSONDecodeError) as exc:
        raise AppCatalogueError(f"catalogue: unreadable JSON: {exc}") from exc
    return validate_catalogue(raw)


def find_entry(catalogue: dict[str, Any], app_id: str) -> dict[str, Any] | None:
    """Return one entry from a validated catalogue, or ``None``."""
    for entry in catalogue.get("entries", []):
        if entry.get("id") == app_id:
            return entry
    return None

