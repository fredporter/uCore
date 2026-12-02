"""One host-owned lifecycle contract for the local Engineering Kanban."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.settings import settings

BOARD_URL = "http://127.0.0.1:3484/ucore"
STATE_URL = (
    "http://127.0.0.1:3484/api/trpc/workspace.getState?"
    "input=%7B%22json%22%3Anull%7D"
)
LABEL = "com.udos.kanban-supervisor"
REPO = settings.udos_root / "uCore"
SCRIPT = REPO / "scripts" / "kanban_supervisor.py"
EXPORT = settings.udos_root / "kanban.json"


def board_running(timeout: float = 1.5) -> bool:
    try:
        request = Request(STATE_URL, headers={"x-kanban-workspace-id": "ucore"})
        with urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read() or b"{}")
        data = (body.get("result") or {}).get("data")
        return response.status == 200 and isinstance(data, dict) and isinstance(data.get("board"), dict)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        return False


def launchd_status() -> dict:
    if sys.platform != "darwin":
        return {"installed": False, "loaded": False, "label": LABEL}
    uid = os.getuid()
    result = subprocess.run(
        ["launchctl", "print", f"gui/{uid}/{LABEL}"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    output = result.stdout if result.returncode == 0 else result.stderr
    return {
        "installed": (Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist").is_file(),
        "loaded": result.returncode == 0,
        "label": LABEL,
        "last_exit_ok": "last exit code = 0" in output,
    }


def status() -> dict:
    modified = None
    age_seconds = None
    if EXPORT.is_file():
        timestamp = EXPORT.stat().st_mtime
        modified = datetime.fromtimestamp(timestamp, tz=UTC).astimezone().isoformat()
        age_seconds = max(0, int(datetime.now(tz=UTC).timestamp() - timestamp))
    return {
        "running": board_running(),
        "url": BOARD_URL,
        "export": str(EXPORT),
        "export_modified": modified,
        "export_age_seconds": age_seconds,
        "launchd": launchd_status(),
    }


def ensure(timeout: float = 30.0) -> dict:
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
        "success": result.returncode == 0 and current["running"],
        "exit_code": result.returncode,
        "message": "Kanban is ready" if current["running"] else "Kanban did not become ready",
        **current,
    }
