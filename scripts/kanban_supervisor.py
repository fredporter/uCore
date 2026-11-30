"""Keep the Cline Kanban board available and refresh the workspace export.

Owner: uCore Engineering tooling.
Lifecycle: one-shot ``--ensure`` from a launcher or a launchd ``StartInterval``
agent. This script is not a resident service and does not own the board data.
Writes: a log under ``UDOS_HOME/logs`` and the generated ``kanban.json`` export.
Removal: unload ``com.udos.kanban-supervisor``, delete this script and its
``engineering-commands.json`` entry. Board data in ``~/.cline/kanban`` stays.

Usage:
    python3 scripts/kanban_supervisor.py --ensure      # heal, refresh, exit
    python3 scripts/kanban_supervisor.py --status      # report, change nothing
    python3 scripts/kanban_supervisor.py --readiness   # report round readiness
    python3 scripts/kanban_supervisor.py --open        # heal, then open the board
    python3 scripts/kanban_supervisor.py --advance     # advance completed phases
    python3 scripts/kanban_supervisor.py --tick        # heal, refresh, then advance
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
BOARD_URL = "http://127.0.0.1:3484/ucore"
BOARD_ARGS = [
    "kanban",
    "--host",
    "127.0.0.1",
    "--port",
    "3484",
    "--no-open",
    "--skip-shutdown-cleanup",
]


def udos_home() -> Path:
    explicit = os.environ.get("UDOS_HOME")
    if explicit:
        return Path(explicit).expanduser()
    return Path(os.environ.get("UDOS_ROOT", str(Path.home() / "Code"))).expanduser() / ".udos"


def log_path() -> Path:
    directory = udos_home() / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "kanban-supervisor.log"


def log(message: str) -> None:
    stamp = datetime.now(tz=UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {message}\n"
    try:
        with log_path().open("a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError:
        pass


def board_is_running(timeout: float = 1.5) -> bool:
    try:
        with urlopen(BOARD_URL, timeout=timeout) as response:
            return response.status == 200 and b"kanban" in response.read().lower()
    except (URLError, TimeoutError, OSError):
        return False


def export_boards() -> bool:
    """Refresh kanban.json using the existing exporter; never fail the heal."""
    sys.path.insert(0, str(HERE))
    try:
        from dev_kanban import export_boards as exporter
    except ImportError as exc:  # pragma: no cover - exporter import is local
        log(f"export unavailable: {exc}")
        return False
    try:
        exporter()
        return True
    except (OSError, KeyError, ValueError) as exc:  # pragma: no cover
        log(f"export failed: {exc}")
        return False


def find_binary() -> str | None:
    """Locate `kanban`, including nvm installs that launchd's PATH omits."""
    found = shutil.which("kanban")
    if found:
        return found
    candidates = sorted(
        (Path.home() / ".nvm" / "versions" / "node").glob("*/bin/kanban"),
        reverse=True,
    )
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    for prefix in (Path("/opt/homebrew/bin"), Path("/usr/local/bin")):
        candidate = prefix / "kanban"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def start_board() -> subprocess.Popen | None:
    binary = find_binary()
    if binary is None:
        log("kanban binary not found on PATH; cannot heal")
        return None
    argv = [binary] + BOARD_ARGS[1:]
    log(f"starting board: {' '.join(argv)}")
    handle = log_path().open("a", encoding="utf-8")
    try:
        return subprocess.Popen(
            argv,
            cwd=WORKSPACE / "uCore",
            stdout=handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        log(f"failed to start board: {exc}")
        return None
    finally:
        # The child holds its own descriptor; do not leak the parent's copy.
        handle.close()


def wait_for_board(process: subprocess.Popen | None, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if board_is_running():
            return True
        if process is not None and process.poll() is not None:
            log(f"board exited early with status {process.returncode}")
            return False
        time.sleep(0.5)
    return board_is_running()


def ensure(timeout: float = 30.0) -> int:
    if board_is_running():
        log("board already running")
        export_boards()
        return 0
    process = start_board()
    if process is None:
        return 2
    if not wait_for_board(process, timeout):
        log(f"board did not become ready within {timeout:.0f}s")
        return 1
    log(f"board ready at {BOARD_URL}")
    export_boards()
    return 0


def advance() -> int:
    """Advance completed phase cards through the governed service.

    The service only moves an allowlisted card from review to done when the
    phase recorded a complete result, its commit is in HEAD, the tree is clean
    and no session is live. Every move writes a receipt.
    """
    sys.path.insert(0, str(HERE.parent / "backend"))
    try:
        from app.services.round_advance import AdvanceError, apply
    except ImportError as exc:  # pragma: no cover - backend layout is local
        log(f"advance unavailable: {exc}")
        return 2
    try:
        report = apply()
    except AdvanceError as exc:
        log(f"advance refused: {exc}")
        return 1
    for receipt in report["moved"]:
        log(
            f"advanced {receipt['card']} review -> {receipt['after']['column']} "
            f"({receipt['reason']}); receipt {receipt['receipt']}"
        )
    for failure in report["errors"]:
        log(f"advance error {failure['card']}: {failure['error']}")
    if report["moved"]:
        export_boards()
    return 0


def status() -> int:
    running = board_is_running()
    export = WORKSPACE / "kanban.json"
    print(
        json.dumps(
            {
                "running": running,
                "url": BOARD_URL,
                "export": str(export),
                "export_exists": export.exists(),
                "export_modified": (
                    datetime.fromtimestamp(
                        export.stat().st_mtime, tz=UTC
                    ).astimezone().isoformat()
                    if export.exists()
                    else None
                ),
            },
            indent=2,
        )
    )
    return 0 if running else 1


def readiness(board_name: str = "ucore") -> int:
    """Report whether the board can run autonomous/background rounds.

    A card is ready when the board is running, the export is in sync, every
    dependency is already done, and the card carries the reviewed round
    settings (Plan mode start, Auto Review, agent). Nothing is changed.
    """
    sys.path.insert(0, str(HERE))
    from dev_kanban import BOARDS, verify_boards

    running = board_is_running()
    issues = verify_boards()
    report: dict = {
        "board_running": running,
        "url": BOARD_URL,
        "export_in_sync": not issues,
        "export_issues": issues,
        "board": board_name,
    }

    board_file = BOARDS / board_name / "board.json"
    if not board_file.is_file():
        report["error"] = f"Cline board not found: {board_file}"
        print(json.dumps(report, indent=2))
        return 1

    board = json.loads(board_file.read_text())
    columns = {column["id"]: column.get("cards", []) for column in board.get("columns", [])}
    # The board has no "done" column: the CLI's done command moves a card to
    # "trash" and only then releases its dependants, so both count as settled.
    settled = {
        card["id"] for column in ("done", "trash") for card in columns.get(column, [])
    }
    blockers: dict[str, list[str]] = {}
    for link in board.get("dependencies", []):
        blockers.setdefault(link["fromTaskId"], []).append(link["toTaskId"])

    ready, unconfigured, blocked = [], [], []
    for card in columns.get("backlog", []):
        waiting = sorted(set(blockers.get(card["id"], [])) - settled)
        entry = {
            "id": card["id"],
            "title": card.get("title", ""),
            "plan_mode": bool(card.get("startInPlanMode")),
            "auto_review": card.get("autoReviewEnabled"),
            "auto_review_mode": card.get("autoReviewMode"),
            "agent": card.get("agentId"),
            "base_ref": card.get("baseRef"),
        }
        if waiting:
            blocked.append({**entry, "waiting_on": waiting})
            continue
        missing = [
            field
            for field, ok in (
                ("startInPlanMode", entry["plan_mode"]),
                ("autoReviewEnabled", bool(entry["auto_review"])),
                ("agentId", bool(entry["agent"])),
            )
            if not ok
        ]
        if missing:
            unconfigured.append({**entry, "missing_round_settings": missing})
        else:
            ready.append(entry)

    report["backlog"] = len(columns.get("backlog", []))
    report["in_progress"] = [card["id"] for card in columns.get("in_progress", [])]
    report["ready"] = ready
    report["blocked"] = blocked
    report["needs_round_settings"] = unconfigured
    report["summary"] = {
        "ready": len(ready),
        "blocked": len(blocked),
        "needs_round_settings": len(unconfigured),
    }
    print(json.dumps(report, indent=2))
    return 0 if running and not issues else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ensure", action="store_true", help="Heal the board and refresh the export (default).")
    parser.add_argument("--status", action="store_true", help="Report board state without changing anything.")
    parser.add_argument(
        "--readiness",
        action="store_true",
        help="Report whether a board can run autonomous/background rounds; changes nothing.",
    )
    parser.add_argument("--board", default="ucore", help="Board for --readiness (default: ucore).")
    parser.add_argument("--open", action="store_true", help="Heal the board, then open it in the browser.")
    parser.add_argument(
        "--advance",
        action="store_true",
        help="Advance completed phase cards and exit; changes the board, with receipts.",
    )
    parser.add_argument(
        "--tick",
        action="store_true",
        help="Heal, refresh the export, then advance completed phase cards (launchd tick).",
    )
    parser.add_argument("--timeout", type=float, default=30.0, help="Seconds to wait for readiness.")
    args = parser.parse_args()

    if args.advance:
        return advance()
    if args.tick:
        result = ensure(args.timeout)
        if result != 0:
            return result
        return advance()
    if args.readiness:
        return readiness(args.board)
    if args.status:
        return status()
    result = ensure(args.timeout)
    if result == 0 and args.open:
        subprocess.run(["open", BOARD_URL], check=False)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
