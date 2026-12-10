"""Resolve what this host can offer, before anything is installed.

The catalogue says what an application needs; this module says what the host has.
It never writes, never fetches and never installs: it answers one question — is this
entry provided by the host already, missing something, unavailable here, or
installable — and it names every blocking reason so the panel can show it.

A host-provided tool is never ``installable``: uCore reports it as
``provided-by-host`` rather than offering a second copy (Ollama is the first case).
"""

from __future__ import annotations

import json
import platform
import shutil
from pathlib import Path
from typing import Any, Callable

from app.services.app_catalogue.manifest import AppState, validate_entry

HOST_TOOLS_PATH = Path(__file__).resolve().parents[4] / "config" / "host-tools.json"
_OS_NAMES = {"darwin": "macos", "linux": "linux"}
_CPU_NAMES = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x86_64", "amd64": "x86_64"}


def host_platform() -> tuple[str, str]:
    """Return ``(os, cpu)`` for this host in the catalogue's own vocabulary."""
    system = platform.system().lower()
    os_name = _OS_NAMES.get(system, system)
    machine = platform.machine().lower()
    return os_name, _CPU_NAMES.get(machine, machine)


def host_tools_config(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """Return the declared provider for every external program uDOS invokes."""
    candidate = Path(HOST_TOOLS_PATH if path is None else path).expanduser()
    if not candidate.is_file():
        return {}
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    tools = data.get("tools") if isinstance(data, dict) else None
    return dict(tools or {})


def _required_tools(record: dict[str, Any]) -> list[str]:
    return list(record["requirements"]["host_tools"])


def _installed(record: dict[str, Any]) -> dict[str, Any] | None:
    """Read the active pointer without importing the installer at module load."""
    from app.services.app_catalogue import installer

    root = installer.install_root(record)
    active = installer.read_active(root)
    if not active:
        return None
    return {
        "install_root": str(root),
        "version": active.get("version"),
        "state": active.get("state"),
        "payload": active.get("payload"),
    }


def _disk_blocking(
    record: dict[str, Any],
    admission: Any,
    *,
    target: Path,
) -> str | None:
    """Ask storage admission for the space one install needs."""
    need = record["requirements"]["disk_bytes"]
    if need <= 0:
        return None
    from app.services.app_catalogue import installer
    from app.services.storage_admission import StorageAdmission

    checker = admission if admission is not None else StorageAdmission()
    snapshot = checker.snapshot(
        target=installer.measurement_path(target), projected_peak_bytes=need
    )
    if snapshot.status != "blocked":
        return None
    return str(snapshot.binding_constraint or "capacity")
def _ollama_model_state(record: dict[str, Any], installed_models: Any) -> tuple[str, str | None]:
    """``(state, blocking_detail)`` for an ollama-source model entry."""
    models = installed_models() if callable(installed_models) else installed_models
    if models is None:
        return AppState.MISSING_RUNTIME.value, "Ollama is unavailable on this host"
    ref = str(record["release"].get("model_ref") or "")
    expected = record["release"].get("expected_digest")
    for item in models or []:
        if isinstance(item, dict) and item.get("name") == ref:
            if expected and item.get("digest") != expected:
                return AppState.AVAILABLE.value, (
                    f"{ref} is installed with a different digest than the reviewed pack"
                )
            return AppState.READY.value, None
    return AppState.AVAILABLE.value, None


def evaluate(
    entry: dict[str, Any],
    *,
    which: Callable[[str], str | None] = shutil.which,
    platform_prefix: tuple[str, str] | None = None,
    admission: Any = None,
    installed_models: Any = None,
) -> dict[str, Any]:
    """Return ``{state, blocking, installable, detection}`` for one catalogue entry."""
    from app.services.app_catalogue import installer

    record = validate_entry(entry)
    release = record["release"]
    declared = record["platform"]
    os_name, cpu_name = platform_prefix or host_platform()
    tools = host_tools_config()

    blocking: list[dict[str, str]] = []
    detection: dict[str, Any] = {
        "platform": {"os": os_name, "cpu": cpu_name, "declared": declared},
        "host_tools": {},
        "conflicts": [],
        "installed": None,
    }

    platform_blocked = os_name not in declared["os"] or cpu_name not in declared["cpu"]
    if platform_blocked:
        blocking.append(
            {
                "kind": "platform",
                "detail": (
                    f"declared for {', '.join(declared['os'])}/{', '.join(declared['cpu'])}; "
                    f"this host is {os_name}/{cpu_name}"
                ),
            }
        )

    runtime_missing = False
    for tool in _required_tools(record):
        declared_tool = tools.get(tool, {})
        present = which(tool) is not None
        detection["host_tools"][tool] = {
            "present": present,
            "provider": declared_tool.get("provider"),
            "version": declared_tool.get("installed_version") or declared_tool.get("version"),
        }
        if not present:
            runtime_missing = True
            blocking.append({"kind": "runtime", "detail": f"host tool '{tool}' is not installed"})

    conflict_present = False
    for conflict in record["conflicts_with"]:
        if not conflict.startswith("host-tool:"):
            continue
        tool = conflict.split(":", 1)[1]
        known = detection["host_tools"].get(tool, {}).get("present")
        present = bool(known) or which(tool) is not None
        detection["conflicts"].append({"target": conflict, "present": present})
        if present and release["source"] != "host-tool":
            conflict_present = True
            blocking.append(
                {"kind": "conflict", "detail": f"'{tool}' is already installed on this host"}
            )

    disk = _disk_blocking(record, admission, target=installer.install_root(record))
    if disk is not None:
        blocking.append(
            {
                "kind": "disk",
                "detail": (
                    f"needs {record['requirements']['disk_bytes']} bytes; admission refused "
                    f"({disk})"
                ),
            }
        )

    installed = _installed(record)
    detection["installed"] = installed

    if record["type"] == "model" and release["source"] == "ollama":
        # Bytes stay Ollama-owned: ready iff installed with the reviewed digest.
        model_state, model_detail = _ollama_model_state(record, installed_models)
        detection["model_ref"] = release.get("model_ref")
        detection["expected_digest"] = release.get("expected_digest")
        if platform_blocked:
            model_state = AppState.UNAVAILABLE.value
        if model_detail and model_state == AppState.AVAILABLE.value:
            blocking.append({"kind": "digest", "detail": model_detail})
        if model_state == AppState.MISSING_RUNTIME.value and "ollama" not in detection["host_tools"]:
            detection["host_tools"]["ollama"] = {"present": False, "provider": None, "version": None}
        return {
            "state": model_state,
            "blocking": blocking,
            "installable": False,
            "detection": detection,
        }

    state = AppState.AVAILABLE
    if platform_blocked:
        state = AppState.UNAVAILABLE
    elif release["source"] == "host-tool":
        if release.get("host_tool"):
            tool = str(release["host_tool"])
            present = tool in detection["host_tools"] and bool(
                detection["host_tools"][tool]["present"]
            )
            present = present or which(tool) is not None
            state = AppState.PROVIDED_BY_HOST if present else AppState.MISSING_RUNTIME
            if not present and not any(item["kind"] == "runtime" for item in blocking):
                blocking.append(
                    {"kind": "runtime", "detail": f"host tool '{tool}' is not installed"}
                )
        else:
            host_path = Path(str(release.get("host_path") or "")).expanduser()
            detection["host_path"] = str(host_path)
            state = AppState.PROVIDED_BY_HOST if host_path.exists() else AppState.MISSING_RUNTIME
            if not host_path.exists():
                blocking.append(
                    {"kind": "runtime", "detail": f"{host_path} is not present on this host"}
                )
    elif runtime_missing:
        state = AppState.MISSING_RUNTIME
    elif conflict_present or disk is not None:
        state = AppState.UNAVAILABLE
    elif installed is not None:
        state = (
            AppState.READY
            if installed.get("version") == release.get("version")
            else AppState.UPDATING
        )
    else:
        state = AppState.AVAILABLE

    installable = (
        release["source"] == "depot"
        and not blocking
        and state in (AppState.AVAILABLE, AppState.UPDATING)
    )
    return {
        "state": state.value,
        "blocking": blocking,
        "installable": bool(installable),
        "detection": detection,
    }

