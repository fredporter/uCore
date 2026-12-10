"""Snackbar Extensions module — REST API for managing extensions.

Provides:
  GET  /api/extensions/catalogue   — full extension catalogue with status
  POST /api/extensions/{id}/toggle — enable/disable an extension
  POST /api/extensions/{id}/install — refused; installation lives in the catalogue
  POST /api/extensions/{id}/repair  — refused; repair needs a reviewed release

Discovery and the enable/disable preference live here. Installation does not: it
requires a reviewed release from ``config/app-catalogue.json`` and runs through
``POST /api/catalogue/{id}/install``. The install and repair routes stay registered
so an older client gets an explanation rather than a 404, and neither of them
spawns ``git``, ``pip``, ``npm`` or ``rm`` any more.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from aiohttp import web

from app.core.settings import settings

log = logging.getLogger("ucore.snackbar.extensions")

STATE_FILE = settings.data_dir / "extension_state.json"

INSTALL_REFUSAL = (
    "Installation requires a reviewed catalogue release: use "
    "POST /api/catalogue/{id}/install. No repository was cloned and no package "
    "manager ran."
)
REPAIR_REFUSAL = (
    "Repair requires a reviewed catalogue release: verify or reinstall through "
    "POST /api/catalogue/{id}. No files were removed and no package manager ran."
)

# ── Known external extensions we expect in ~/Code/ ───────────────────

KNOWN_EXTERNAL: list[dict] = [
    {
        "id": "ucode",
        "name": "uCode Studio",
        "kind": "application",
        "icon": "terminal",
        "description": "GridCore 2D BASIC runtime & Amiga NetHack pod",
        "repo": "uCode",
        "manifest_path": None,
        "deps": [],
    },
    {
        "id": "ucore-publish",
        "name": "uCore Publish",
        "kind": "compiler",
        "icon": "publish",
        "description": "Clean edition static compiler and publication pipeline",
        "repo": "uCorePub",
        "manifest_path": "ucore-extension.json",
        "deps": [],
    },
    {
        "id": "homenook",
        "name": "HomeNook",
        "kind": "application",
        "icon": "tv",
        "description": "Standalone media player and Steam living-room console",
        "repo": "HomeNook",
        "manifest_path": "ucore-extension.json",
        "deps": [],
    },
    {
        "id": "ucode_plus",
        "name": "uCode+ Studio",
        "kind": "tool",
        "icon": "draw",
        "description": "Spatial computing, vector illustration & image intelligence engine",
        "repo": "uCodePlus",
        "manifest_path": "ucore-extension.json",
        "deps": [],
    },
    {
        "id": "groovebox",
        "name": "Groovebox",
        "kind": "tool",
        "icon": "music_note",
        "description": "Standalone pattern music synthesis suite",
        "repo": "Groovebox",
        "manifest_path": None,
        "deps": [],
    },
    {
        "id": "sonicscrewdriver",
        "name": "Sonic Screwdriver",
        "kind": "tool",
        "icon": "build",
        "description": "Hardware diagnostics, explicit state intake and offline library lookup",
        "repo": "SonicScrewdriver",
        "manifest_path": "ucore-extension.json",
        "deps": [],
    },
    {
        "id": "ucore-google",
        "name": "uCoreGoo Bridge",
        "kind": "plugin",
        "icon": "cloud",
        "description": "Google Workspace OAuth and Gemini Studio bridge with DreamBeans morning briefing",
        "repo": "uCoreGoo",
        "manifest_path": "ucore-extension.json",
        "deps": [],
    },
    {
        "id": "snackmachine",
        "name": "SnackMachine",
        "kind": "tool",
        "icon": "fastfood",
        "description": "Standalone action runner and Apple activity capture",
        "repo": "SnackMachine",
        "manifest_path": None,
        "deps": [],
    },
]


# ── State persistence ────────────────────────────────────────────────


def _load_state() -> dict[str, dict]:
    """Load persisted extension state from disk."""
    if not STATE_FILE.exists():
        return {}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(state: dict[str, dict]) -> None:
    """Persist extension state to disk."""
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps(state, indent=2, default=str),
        encoding="utf-8",
    )


# ── Filesystem probes ────────────────────────────────────────────────


def _repo_exists(repo_name: str) -> bool:
    """Check if a repo directory exists under ~/Code/."""
    return (settings.udos_root / repo_name).is_dir()


def _check_manifest(repo_name: str, manifest_path: str | None) -> bool:
    """Check if the extension manifest file exists in the repo.

    A ``None`` path records a package that ships no manifest; the absence is
    reported rather than assumed to be present.
    """
    if not manifest_path:
        return False
    return (settings.udos_root / repo_name / manifest_path).is_file()


def _get_pyproject(repo_name: str) -> dict | None:
    """Read pyproject.toml from a repo (best-effort version extraction)."""
    pp = settings.udos_root / repo_name / "pyproject.toml"
    if not pp.is_file():
        return None
    try:
        text = pp.read_text(encoding="utf-8")
        # Quick regex-free parse for version
        version = None
        name = None
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("version"):
                version = (
                    stripped.split("=", 1)[1]
                    .strip()
                    .strip('"')
                    .strip("'")
                )
            if stripped.startswith("name"):
                name = stripped.split("=", 1)[1].strip().strip('"').strip("'")
        return {"name": name, "version": version}
    except Exception:
        return None


def _probe_extension(ext: dict) -> dict:
    """Probe filesystem for extension presence and status."""
    result = dict(ext)
    repo = ext.get("repo", ext["id"])
    result["repo_exists"] = _repo_exists(repo)
    manifest_file = ext.get("manifest_path")
    result["manifest_exists"] = _check_manifest(repo, manifest_file)
    result["is_installed"] = (
        result["repo_exists"] and result["manifest_exists"]
    )

    # Try to get version from pyproject.toml
    pp = _get_pyproject(repo)
    if pp and pp.get("version"):
        result["version"] = pp["version"]

    return result


# ── Action helpers ───────────────────────────────────────────────────


def _toggle_extension(ext_id: str, enabled: bool) -> tuple[bool, str]:
    """Toggle an extension on or off in persisted state."""
    state = _load_state()
    entry = state.get(ext_id, {})
    entry["enabled"] = enabled
    state[ext_id] = entry
    _save_state(state)
    return True, f"Extension '{ext_id}' {'enabled' if enabled else 'disabled'}"


def _install_extension(ext: dict) -> tuple[bool, str]:
    """Refuse: installation needs a reviewed catalogue release, not a clone."""
    log.info("Refused extension install for %s: %s", ext.get("id"), INSTALL_REFUSAL)
    return False, INSTALL_REFUSAL


def _run_install_commands(repo_dir: Path, ext: dict) -> tuple[bool, str]:
    """Refuse: no package manager is run on behalf of an extension."""
    log.info("Refused install commands for %s at %s", ext.get("id"), repo_dir)
    return False, INSTALL_REFUSAL


def _repair_extension(ext: dict) -> tuple[bool, str]:
    """Refuse: repair would have to remove and re-clone files it cannot verify."""
    log.info("Refused extension repair for %s: %s", ext.get("id"), REPAIR_REFUSAL)
    return False, REPAIR_REFUSAL


# ── Route handlers ───────────────────────────────────────────────────


async def handle_extensions_catalogue(request: web.Request) -> web.Response:
    """GET /api/extensions/catalogue — full extension catalogue with filesystem status."""
    state = _load_state()
    catalogue = []
    hide_absent = request.query.get("hide_absent", "true").lower() in ("true", "1")
    for ext in KNOWN_EXTERNAL:
        entry = _probe_extension(ext)
        ext_state = state.get(entry["id"], {})
        entry["enabled"] = ext_state.get("enabled", entry["is_installed"])
        entry["status"] = _derive_status(entry)
        if hide_absent and not entry["is_installed"]:
            continue
        catalogue.append(entry)

    return web.json_response({
        "extensions": catalogue,
        "total": len(catalogue),
        "absent_hidden": hide_absent,
    })


def _derive_status(entry: dict) -> str:
    """Derive a status from what was actually probed on disk.

    Presence is not liveness: this probe can see a checkout and a manifest, so the
    best it can honestly report is ``installed``. It no longer upgrades a persisted
    ``enabled`` flag into ``running`` — only an extension announcing itself at runtime
    (the SSE path) may say it is running.
    """
    if entry.get("status"):
        return entry["status"]
    if entry.get("is_installed"):
        return "installed"
    return "available"


async def handle_extension_toggle(request: web.Request) -> web.Response:
    """POST /api/extensions/{id}/toggle — toggle extension on/off."""
    ext_id = request.match_info.get("id", "").strip()
    if not ext_id:
        return web.json_response({"error": "Extension id required"}, status=400)

    try:
        body = await request.json()
    except Exception:
        body = {}
    enabled = bool(body.get("enabled", body.get("enable", True)))

    success, message = _toggle_extension(ext_id, enabled)
    payload = {
        "id": ext_id,
        "enabled": enabled,
        "success": success,
        "message": message,
    }
    return web.json_response(payload)


async def handle_extension_install(request: web.Request) -> web.Response:
    """POST /api/extensions/{id}/install — install an extension."""
    ext_id = request.match_info.get("id", "").strip()
    if not ext_id:
        return web.json_response({"error": "Extension id required"}, status=400)

    ext = next((e for e in KNOWN_EXTERNAL if e["id"] == ext_id), None)
    if not ext:
        return web.json_response({"error": f"Unknown extension: {ext_id}"}, status=404)

    success, message = _install_extension(ext)
    payload = {
        "id": ext_id,
        "installed": success,
        "success": success,
        "message": message,
    }
    return web.json_response(payload)


async def handle_extension_repair(request: web.Request) -> web.Response:
    """POST /api/extensions/{id}/repair — repair an extension."""
    ext_id = request.match_info.get("id", "").strip()
    if not ext_id:
        return web.json_response({"error": "Extension id required"}, status=400)

    ext = next((e for e in KNOWN_EXTERNAL if e["id"] == ext_id), None)
    if not ext:
        return web.json_response({"error": f"Unknown extension: {ext_id}"}, status=404)

    success, message = _repair_extension(ext)
    payload = {
        "id": ext_id,
        "repaired": success,
        "success": success,
        "message": message,
    }
    return web.json_response(payload)


def register(app: web.Application) -> None:
    """Register extension management routes on the snackbar app."""
    app.router.add_get("/api/extensions/catalogue", handle_extensions_catalogue)
    app.router.add_post("/api/extensions/{id}/toggle", handle_extension_toggle)
    app.router.add_post("/api/extensions/{id}/install", handle_extension_install)
    app.router.add_post("/api/extensions/{id}/repair", handle_extension_repair)
    log.info("Snackbar extensions module registered (4 routes)")
