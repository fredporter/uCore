"""Launch Cline Kanban and export its development boards.

Owner: uCore Engineering tooling. Lifecycle: one bounded start/attach,
then it keeps refreshing ``kanban.json`` while the board is reachable and
exits when the board stops (or, with ``--ensure``, right after the board
answers and the export is fresh). This script is not a daemon and does
not own board data: Cline owns ``~/.cline/kanban/workspaces`` state.
Removal: delete this file and ``backend/app/services/kanban_control.py``;
the Cline-owned board data stays where it is.

Usage:
    python3 scripts/dev_kanban.py               # start/attach, watch, export
    python3 scripts/dev_kanban.py --ensure      # heal once, refresh export, exit
    python3 scripts/dev_kanban.py --status      # report, change nothing
    python3 scripts/dev_kanban.py --export      # refresh kanban.json and exit
    python3 scripts/dev_kanban.py --no-open     # keep the browser closed

Boards are served on the loopback port below; the uCore and uCode boards
are addressed as ``/<board>`` routes of the same healthy instance.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from kanban_toolchain import tool_command

WORKSPACE = Path(__file__).resolve().parents[1]
# scripts/ lives in the uCore checkout; the workspace root is its parent.
UDOS_ROOT = WORKSPACE.parent
BOARDS = Path.home() / ".cline" / "kanban" / "workspaces"
EXPORT = UDOS_ROOT / "kanban.json"
BOARD_HOST = "127.0.0.1"
BOARD_PORT = 3484
BOARD_ORIGIN = f"http://{BOARD_HOST}:{BOARD_PORT}"
BOARD_URL = f"{BOARD_ORIGIN}/ucore"
# This route answers before Kanban loads a workspace or serializes a board,
# so it is the cheap health probe (the retired supervisor did the same).
RUNTIME_STATUS_URL = f"{BOARD_ORIGIN}/api/passcode/status"
BOARD_STATE_URL = (
    f"{BOARD_ORIGIN}/api/trpc/workspace.getState?"
    "input=%7B%22json%22%3Anull%7D"
)
BOARD_ARGS = [
    "--host", BOARD_HOST,
    "--port", str(BOARD_PORT),
    "--no-open",
    "--skip-shutdown-cleanup",
]


class KanbanUnavailable(RuntimeError):
    """The board cannot be started or reached; the message is user-facing."""


def runtime_running(timeout: float = 3.0) -> bool | None:
    """True/False when the board answers, None when the answer is unknown.

    A refused connection on loopback means the board is simply not
    listening. Other transport errors leave the state genuinely unknown,
    and callers must not claim "stopped" (or start a second instance)
    on that basis.
    """
    try:
        with urlopen(RUNTIME_STATUS_URL, timeout=timeout) as response:
            body = json.loads(response.read() or b"{}")
        return (
            response.status == 200
            and isinstance(body.get("required"), bool)
            and isinstance(body.get("authenticated"), bool)
        )
    except (ConnectionRefusedError, HTTPError, ValueError, AttributeError):
        return False
    except URLError as exc:
        return False if isinstance(exc.reason, ConnectionRefusedError) else None
    except OSError:
        return None


def board_is_running(timeout: float = 1.0) -> bool:
    """Require the workspace state API, not merely a cached HTML shell."""
    try:
        request = Request(BOARD_STATE_URL, headers={"x-kanban-workspace-id": "ucore"})
        with urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read() or b"{}")
        data = (body.get("result") or {}).get("data")
        return response.status == 200 and isinstance(data, dict) and isinstance(data.get("board"), dict)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        return False


def export_boards() -> None:
    """Refresh kanban.json from the Cline-owned boards under this workspace."""
    index = json.loads((BOARDS / "index.json").read_text())["entries"]
    boards = {}
    for name, entry in sorted(index.items()):
        repo = Path(entry["repoPath"]).resolve()
        board = BOARDS / name / "board.json"
        if repo.is_relative_to(WORKSPACE) and board.is_file():
            boards[name] = {
                "repository": str(repo.relative_to(WORKSPACE)),
                **json.loads(board.read_text()),
            }

    content = json.dumps({"version": 1, "boards": boards}, indent=2, ensure_ascii=False) + "\n"
    if EXPORT.exists() and EXPORT.read_text() == content:
        return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=EXPORT.parent, delete=False) as output:
        output.write(content)
    try:
        os.replace(output.name, EXPORT)
    finally:
        Path(output.name).unlink(missing_ok=True)


def _start_board() -> subprocess.Popen:
    """Start the one loopback board through the reviewed toolchain pin."""
    try:
        command = tool_command("kanban")
    except RuntimeError as exc:
        raise KanbanUnavailable(
            f"Cline Kanban CLI is unavailable: {exc} "
            "Install the reviewed toolchain (scripts/kanban_toolchain.py) and try again."
        ) from exc
    try:
        return subprocess.Popen(
            command + BOARD_ARGS,
            cwd=WORKSPACE,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        raise KanbanUnavailable(f"Could not start Cline Kanban: {exc}") from exc




def ensure_board(timeout: float = 30.0) -> dict:
    """Attach to the running board, or start the single loopback instance.

    Repeated calls reuse one healthy instance: an already-running board is
    never restarted, and a board whose health answer is unknown is left
    alone rather than raced with a second process on the same port.
    Always refreshes the kanban.json export before returning.
    """
    running = runtime_running()
    started = False
    server: subprocess.Popen | None = None
    if running is True:
        pass  # attach: reuse the healthy instance
    elif running is None:
        raise KanbanUnavailable(
            "Cline Kanban health is unknown (the loopback probe timed out). "
            "Check http://127.0.0.1:3484/ucore in a browser, then try again; "
            "no second board was started."
        )
    else:
        server = _start_board()
        started = True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if runtime_running(timeout=1.0) is True:
                break
            if server.poll() is not None:
                raise KanbanUnavailable(
                    f"Cline Kanban exited during startup (exit {server.returncode}). "
                    f"Port {BOARD_PORT} may be held by another process, or the CLI may be broken."
                )
            time.sleep(0.25)
        else:
            server.terminate()
            raise KanbanUnavailable(
                f"Cline Kanban did not become ready on port {BOARD_PORT} within {timeout:g}s."
            )
    try:
        export_boards()
    except (OSError, KeyError, ValueError) as exc:
        raise KanbanUnavailable(f"Kanban is running but the kanban.json export failed: {exc}") from exc
    return {"running": True, "started": started, "url": BOARD_URL, "export": str(EXPORT)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", action="store_true", help="Refresh kanban.json and exit.")
    parser.add_argument("--ensure", action="store_true", help="Start/attach once, refresh the export, exit.")
    parser.add_argument("--status", action="store_true", help="Report board state and exit.")
    parser.add_argument("--no-open", action="store_true", help="Keep the browser closed.")
    args = parser.parse_args()
    if args.export:
        try:
            export_boards()
        except (OSError, KeyError, ValueError) as exc:
            parser.exit(1, f"Could not refresh {EXPORT}: {exc}\n")
        return 0
    if args.status:
        print(json.dumps({
            "running": runtime_running(),
            "url": BOARD_URL,
            "export": str(EXPORT),
            "export_exists": EXPORT.is_file(),
        }, indent=2))
        return 0
    try:
        result = ensure_board()
    except KanbanUnavailable as exc:
        parser.exit(1, f"{exc}\n")
    if args.ensure:
        print(f"Cline Kanban ready at {result['url']} ({'started' if result['started'] else 'already running'}); export refreshed: {EXPORT}")
        return 0
    if not args.no_open:
        try:
            subprocess.run(["/usr/bin/open", "-a", "Safari", BOARD_URL], check=True)
        except (OSError, subprocess.SubprocessError):
            pass  # opening a browser is a courtesy, never the success criterion
    print(f"Watching Cline boards at {BOARD_URL} and updating {EXPORT.name}", flush=True)
    try:
        while board_is_running():
            time.sleep(2)
            export_boards()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
