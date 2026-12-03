"""One host-owned lifecycle contract for the local Engineering Kanban."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from app.core.settings import settings

BOARD_ORIGIN = "http://127.0.0.1:3484"
BOARD_URL = f"{BOARD_ORIGIN}/ucore"
# This route is handled before Kanban loads a workspace or serializes its board.
RUNTIME_STATUS_URL = f"{BOARD_ORIGIN}/api/passcode/status"
LABEL = "com.udos.kanban-supervisor"
REPO = settings.udos_root / "uCore"
SCRIPT = REPO / "scripts" / "kanban_supervisor.py"
EXPORT = settings.udos_root / "kanban.json"


def runtime_running(timeout: float = 3.0) -> bool | None:
    try:
        with urlopen(RUNTIME_STATUS_URL, timeout=timeout) as response:
            body = json.load(response)
        return response.status == 200 and isinstance(body.get("required"), bool) and isinstance(
            body.get("authenticated"), bool
        )
    except (ConnectionRefusedError, HTTPError, ValueError, AttributeError):
        return False
    except URLError as exc:
        return False if isinstance(exc.reason, ConnectionRefusedError) else None
    except OSError:
        return None


def launchd_status() -> dict:
    if sys.platform != "darwin":
        return {"installed": False, "loaded": False, "label": LABEL}
    installed = (Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist").is_file()
    try:
        result = subprocess.run(
            ["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"],
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"installed": installed, "loaded": None, "label": LABEL}
    output = result.stdout if result.returncode == 0 else result.stderr
    return {
        "installed": installed,
        "loaded": result.returncode == 0,
        "label": LABEL,
        "last_exit_ok": "last exit code = 0" in output,
    }


def paused() -> bool:
    return (settings.udos_home / "runtime" / "kanban-paused").exists()


def status() -> dict:
    modified = None
    age_seconds = None
    if EXPORT.is_file():
        timestamp = EXPORT.stat().st_mtime
        modified = datetime.fromtimestamp(timestamp, tz=UTC).astimezone().isoformat()
        age_seconds = max(0, int(datetime.now(tz=UTC).timestamp() - timestamp))
    return {
        "running": runtime_running(),
        "paused": paused(),
        "url": BOARD_URL,
        "export": str(EXPORT),
        "export_modified": modified,
        "export_age_seconds": age_seconds,
        "launchd": launchd_status(),
    }


def ensure(timeout: float = 30.0) -> dict:
    if paused():
        return {**status(), "success": False, "message": "Legacy Kanban is paused. Use the board export."}
    if sys.platform == "darwin":
        if runtime_running():
            return {**status(), "success": True, "message": "Kanban is ready"}
        try:
            # The launch agent owns startup and uses the pinned development toolchain.
            # A kickstart without -k leaves an in-progress supervisor tick alone.
            subprocess.run(
                ["/bin/launchctl", "kickstart", f"gui/{os.getuid()}/{LABEL}"],
                capture_output=True,
                check=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return {**status(), "success": False, "message": "Could not start the Kanban launch agent."}
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if runtime_running():
                return {**status(), "success": True, "message": "Kanban is ready"}
            time.sleep(0.5)
        return {**status(), "success": False, "message": "Kanban did not become ready."}
    if not SCRIPT.is_file():
        return {"success": False, "error": f"Kanban supervisor is missing: {SCRIPT}", **status()}
    environment = {**os.environ, "UDOS_HOME": str(settings.udos_home)}
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--ensure", "--timeout", str(timeout)],
        cwd=REPO,
        env=environment,
        capture_output=True,
        text=True,
        timeout=timeout + 5,
    )
    current = status()
    return {
        "success": result.returncode == 0 and current["running"] is True,
        "exit_code": result.returncode,
        "message": "Kanban is ready" if current["running"] else "Kanban did not become ready",
        **current,
    }


def open_in_safari(board: str = "ucore") -> dict:
    if paused():
        return ensure()
    if sys.platform != "darwin":
        return {"success": False, "message": "Opening Kanban in Safari requires macOS."}
    try:
        running = runtime_running(timeout=0.5)
        current = ensure() if running is False else {"success": True, "running": running}
        if not current["success"]:
            return current
        subprocess.run(
            ["/usr/bin/open", "-a", "Safari", f"{BOARD_ORIGIN}/{board}"],
            capture_output=True,
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return {"success": False, "message": "Could not open Kanban in Safari."}
    return {**current, "message": "Kanban opened in Safari."}
