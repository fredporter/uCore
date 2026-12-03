"""Launch Cline Kanban and export its development boards."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from kanban_toolchain import PAUSED_MESSAGE, kanban_paused, tool_command

WORKSPACE = Path(__file__).resolve().parents[2]
BOARDS = Path.home() / ".cline" / "kanban" / "workspaces"
EXPORT = WORKSPACE / "kanban.json"
BOARD_URL = "http://127.0.0.1:3484/ucore"


def export_boards() -> None:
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
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=WORKSPACE, delete=False) as output:
        output.write(content)
    try:
        os.replace(output.name, EXPORT)
    finally:
        Path(output.name).unlink(missing_ok=True)


def board_cards(board: dict) -> dict[str, dict]:
    """Card id -> card for one native or exported board."""
    return {
        card["id"]: card
        for column in board.get("columns", [])
        for card in column.get("cards", [])
    }


def verify_boards() -> list[str]:
    """Compare the exported kanban.json with the Cline-owned boards.

    Returns one readable line per discrepancy. An empty list means the export
    is a complete, current view of every board under this workspace.
    """
    issues: list[str] = []
    if not (BOARDS / "index.json").is_file():
        return [f"Cline board index missing: {BOARDS / 'index.json'}"]
    index = json.loads((BOARDS / "index.json").read_text())["entries"]
    if not EXPORT.is_file():
        return [f"Export missing: {EXPORT} (run dev_kanban.py --export)"]

    exported = json.loads(EXPORT.read_text()).get("boards", {})
    expected: set[str] = set()
    for name, entry in sorted(index.items()):
        repo = Path(entry["repoPath"]).resolve()
        if not repo.is_relative_to(WORKSPACE):
            continue
        expected.add(name)
        board_path = BOARDS / name / "board.json"
        if not board_path.is_file():
            issues.append(f"{name}: Cline board.json is missing")
            continue
        native = json.loads(board_path.read_text())
        if name not in exported:
            issues.append(f"{name}: board is not in kanban.json (re-export)")
            continue
        native_cards = board_cards(native)
        exported_cards = board_cards(exported[name])
        for card_id in sorted(set(native_cards) - set(exported_cards)):
            issues.append(f"{name}/{card_id}: native card missing from kanban.json")
        for card_id in sorted(set(exported_cards) - set(native_cards)):
            issues.append(f"{name}/{card_id}: exported card no longer on the board")
        for card_id in sorted(set(native_cards) & set(exported_cards)):
            native_column = next(
                column["id"]
                for column in native["columns"]
                if any(card["id"] == card_id for card in column["cards"])
            )
            exported_column = next(
                column["id"]
                for column in exported[name]["columns"]
                if any(card["id"] == card_id for card in column["cards"])
            )
            if native_column != exported_column:
                issues.append(
                    f"{name}/{card_id}: column drift ({exported_column} -> {native_column})"
                )
        native_links = {
            (link["fromTaskId"], link["toTaskId"]) for link in native.get("dependencies", [])
        }
        exported_links = {
            (link["fromTaskId"], link["toTaskId"]) for link in exported[name].get("dependencies", [])
        }
        for pair in sorted(native_links - exported_links):
            issues.append(f"{name}: dependency {pair[0]} -> {pair[1]} missing from export")
        for pair in sorted(exported_links - native_links):
            issues.append(f"{name}: dependency {pair[0]} -> {pair[1]} no longer on the board")

    for name in sorted(set(exported) - expected):
        issues.append(f"{name}: exported board no longer resolves inside {WORKSPACE}")
    return issues


def board_is_running() -> bool:
    try:
        with urlopen(BOARD_URL, timeout=1) as response:
            return response.status == 200 and b"kanban" in response.read().lower()
    except (URLError, TimeoutError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", action="store_true", help="Refresh kanban.json and exit.")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Compare kanban.json with the Cline boards; exit 1 on any drift.",
    )
    parser.add_argument("--no-open", action="store_true", help="Keep the browser closed.")
    args = parser.parse_args()
    if args.export:
        export_boards()
        return 0
    if args.verify:
        issues = verify_boards()
        if issues:
            print("kanban.json is out of sync with the Cline boards:")
            for issue in issues:
                print(f"  - {issue}")
            print("Refresh with: python3 scripts/dev_kanban.py --export")
            return 1
        boards = json.loads(EXPORT.read_text())["boards"]
        cards = sum(len(board_cards(board)) for board in boards.values())
        print(f"kanban.json is in sync: {len(boards)} board(s), {cards} card(s)")
        return 0

    if kanban_paused():
        parser.exit(1, f"{PAUSED_MESSAGE}\n")

    server = None
    if not board_is_running():
        try:
            command = tool_command("kanban")
        except RuntimeError as exc:
            parser.exit(1, f"{exc}\n")
        server = subprocess.Popen(
            command + ["--host", "127.0.0.1", "--port", "3484",
                       "--no-open", "--skip-shutdown-cleanup"],
            cwd=WORKSPACE / "uCore",
        )

    try:
        for _ in range(30):
            if board_is_running():
                break
            if server is not None and server.poll() is not None:
                return server.returncode
            time.sleep(0.25)
        else:
            raise RuntimeError("Cline Kanban did not become ready on port 3484")

        export_boards()
        if not args.no_open:
            subprocess.run(["/usr/bin/open", "-a", "Safari", BOARD_URL], check=True)
        print(f"Watching Cline boards at {BOARD_URL} and updating {EXPORT.name}", flush=True)
        while board_is_running():
            time.sleep(2)
            export_boards()
        if server is not None and server.poll() is not None:
            return server.returncode
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        if server is not None and server.poll() is None:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
