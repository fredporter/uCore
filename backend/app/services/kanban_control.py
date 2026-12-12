"""One host-owned lifecycle contract for the local Cline Kanban board.

Owner: uCore Engineering tooling. The board process itself stays
Cline-owned (``~/.cline/kanban``); uCore only starts or attaches to the
single loopback instance through the reviewed launcher script
``scripts/dev_kanban.py`` and refreshes the ``kanban.json`` export.

Lifecycle: ``ensure`` is a bounded one-shot — attach when a healthy
board already answers, otherwise start exactly one instance and wait
for it — never a resident supervisor and never a second daemon.
Repeated calls reuse the healthy instance. Removal: delete this module
and ``scripts/dev_kanban.py``; Cline board data is untouched.

No generic command execution lives here: the only subprocesses are the
fixed launcher invocation and, on macOS, ``/usr/bin/open -a Safari``.
"""
from __future__ import annotations

import json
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
ENG_BOARD_ORIGIN = "http://127.0.0.1:3486"
REPO = settings.udos_root / "uCore"
SCRIPT = REPO / "scripts" / "dev_kanban.py"
EXPORT = settings.udos_root / "kanban.json"
# Boards the Engineering panel may open; both are routes of the one
# Cline instance, except uEngineering which is its own loopback board.
BOARDS = ("ucore", "ucode")


def runtime_running(timeout: float = 3.0) -> bool | None:
    """True/False when the board answers, None when the answer is unknown.

    A refused loopback connection means "not listening". Any other
    transport failure is genuinely unknown and callers must not treat it
    as stopped (in particular: must not start a second instance).
    """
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


def engineering_running(timeout: float = 2.0) -> bool:
    """uEngineering dashboard (port 3486) answers on loopback."""
    try:
        with urlopen(f"{ENG_BOARD_ORIGIN}/", timeout=timeout) as response:
            return response.status == 200
    except (OSError, URLError, HTTPError, ValueError):
        return False



def status() -> dict:
    """Report board availability without changing anything."""
    modified = None
    age_seconds = None
    if EXPORT.is_file():
        timestamp = EXPORT.stat().st_mtime
        modified = datetime.fromtimestamp(timestamp, tz=UTC).astimezone().isoformat()
        age_seconds = max(0, int(datetime.now(tz=UTC).timestamp() - timestamp))
    running = runtime_running()
    return {
        "running": running,
        "url": BOARD_URL,
        "engineering_url": f"{ENG_BOARD_ORIGIN}/?board=ucore",
        "engineering_running": engineering_running(),
        "export": str(EXPORT),
        "export_modified": modified,
        "export_age_seconds": age_seconds,
        "boards": {
            board: f"{BOARD_ORIGIN}/{board}" for board in BOARDS
        },
    }


def ensure(timeout: float = 30.0) -> dict:
    """Start or attach to the one loopback board, then refresh the export.

    Idempotent: a healthy running board is reused as-is; an unknown
    health answer is reported, never raced with a second process.
    """
    current = status()
    if current["running"] is True:
        return {**current, "success": True, "started": False, "message": "Kanban is already running."}
    if current["running"] is None:
        return {
            **current,
            "success": False,
            "started": False,
            "message": (
                "Kanban health is unknown (the loopback probe timed out). "
                "Check the board in a browser, then try again; no second board was started."
            ),
        }
    if not SCRIPT.is_file():
        return {
            **current,
            "success": False,
            "started": False,
            "error": f"Kanban launcher is missing: {SCRIPT}",
            "message": "The Kanban launcher script is missing from this checkout.",
        }
    try:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--ensure"],
            cwd=REPO,
            capture_output=True,
            text=True,
            timeout=timeout + 10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {**status(), "success": False, "started": False, "message": "Kanban did not become ready in time."}
    current = status()
    if result.returncode == 0 and current["running"] is True:
        return {**current, "success": True, "started": True, "message": "Kanban is ready."}
    detail = (result.stderr or result.stdout or "").strip()
    message = (
        f"Kanban could not be started. {detail}"
        if detail
        else "Kanban could not be started. Check that port 3484 is free and the Cline Kanban CLI is installed."
    )
    return {**current, "success": False, "started": False, "exit_code": result.returncode, "message": message}


def open_in_safari(board: str = "ucore") -> dict:
    """Bring the board to the foreground, starting it first when needed.

    On macOS this uses ``/usr/bin/open -a Safari``. When the health
    answer is unknown the board is opened without a restart attempt, so
    a slow-but-alive instance is never doubled.
    """
    if board not in BOARDS:
        return {"success": False, "message": f"Unknown Kanban board: {board}"}
    if sys.platform != "darwin":
        return {"success": False, "message": "Opening Kanban in Safari requires macOS."}
    url = f"{BOARD_ORIGIN}/{board}"
    try:
        running = runtime_running(timeout=0.5)
        if running is False:
            current = ensure()
            if not current["success"]:
                return current
        else:
            current = {"success": True, "running": running}
        subprocess.run(
            ["/usr/bin/open", "-a", "Safari", url],
            capture_output=True,
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return {"success": False, "message": "Could not open Kanban in Safari."}
    return {**current, "url": url, "message": "Kanban opened in Safari."}
