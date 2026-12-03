"""Claim an allowlisted Kanban card and run its Plan with Cline Credits."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

from dev_kanban import export_boards
from kanban_toolchain import PAUSED_MESSAGE, SELECTION, kanban_paused, tool_command

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.core.settings import settings
from app.services.round_accept import (
    _board_state,
    _find_column,
    _save_board,
)
from app.services.round_advance import load_config, open_chain, read_result

PROVIDER = "cline"
MODEL = "deepseek/deepseek-v4.1-flash-1017"
PLAN_TIMEOUT = 180
MANUAL_DISPATCH = {"ac963", "b8c39", "f919b"}


def chain_for_card(config: dict, card_id: str) -> dict | None:
    """The uCore chain that owns a card, open chains included."""
    fallback = None
    for item in config["chains"]:
        if item.get("repository", REPO.name) != REPO.name:
            continue
        if open_chain(item):
            fallback = fallback or item
        elif card_id in item["cards"]:
            return item
    return fallback


def eligible(state: dict, config: dict) -> list[dict]:
    board = state["board"]
    columns = {column["id"]: column["cards"] for column in board["columns"]}
    done = {card["id"] for card in columns.get("trash", []) + columns.get("done", [])}
    backlog = {card["id"]: card for card in columns["backlog"]}
    sessions = state.get("sessions") or {}
    available = []
    for card_id, card in backlog.items():
        if card_id in MANUAL_DISPATCH or chain_for_card(config, card_id) is None:
            continue
        if not card.get("startInPlanMode") or not card.get("autoReviewEnabled"):
            continue
        if "Historical reference." in card.get("prompt", ""):
            continue
        if card.get("agentId") != "cline" or sessions.get(card_id, {}).get("state") == "running":
            continue
        if (card.get("clineSettings") or {}).get("providerId") != PROVIDER:
            continue
        waiting = {
            edge["toTaskId"] for edge in board.get("dependencies", [])
            if edge["fromTaskId"] == card_id
        } - done
        if not waiting:
            available.append(card)
    return available


def plan(card: dict, state: dict) -> int:
    command = tool_command("cline")
    board = state["board"]
    revision = state.get("revision")
    if not isinstance(revision, int):
        raise TypeError("Kanban did not return a revision.")
    base = subprocess.check_output(
        ["git", "-C", str(REPO), "rev-parse", "--verify", "--end-of-options",
         f"{card.get('baseRef') or 'main'}^{{commit}}"],
        text=True,
    ).strip()
    branch = subprocess.check_output(
        ["git", "-C", str(REPO), "branch", "--show-current"], text=True,
    ).strip()
    dirty = subprocess.check_output(
        ["git", "-C", str(REPO), "status", "--porcelain"], text=True,
    ).strip()
    if branch != "main" or dirty:
        raise RuntimeError("Automated Plan requires the clean primary main checkout.")
    round_dir = settings.udos_home / "runtime" / "rounds" / "cli" / uuid.uuid4().hex
    round_dir.mkdir(parents=True)
    receipt = {
        "card": card["id"],
        "base": base,
        "worktree": "",
        "checkout": str(REPO),
        "command": command,
        "provider": PROVIDER,
        "model": (card.get("clineSettings") or {}).get("modelId") or MODEL,
        "status": "prepared",
    }

    def record() -> None:
        pending = round_dir / "receipt.tmp"
        pending.write_text(json.dumps(receipt, indent=2) + "\n")
        pending.replace(round_dir / "receipt.json")

    record()
    print(round_dir / "receipt.json", flush=True)
    columns = {column["id"]: column["cards"] for column in board["columns"]}
    columns["backlog"].remove(card)
    card["updatedAt"] = int(time.time() * 1000)
    columns["in_progress"].append(card)
    receipt["board_revision"] = _save_board(board, state.get("sessions") or {}, revision).get("revision")
    receipt["status"] = "plan_running"
    record()
    export_boards()
    prompt = (
        f"Plan Kanban card {card['id']} in the primary checkout {REPO} on main. "
        "Do not create a branch or worktree. Read the workspace "
        f"instructions in {REPO.parent} and the owning repository instructions. "
        "Treat newer operator-approved acceptance notes as superseding stale gates in "
        "the historical card narrative. Inspect only, and stop at the Plan review "
        "checkpoint.\n\n"
        f"{card['title']}\n\n{card['prompt']}"
    )
    trace = round_dir / "plan.jsonl"
    receipt["log"] = str(trace)
    result = {}
    try:
        with trace.open("w") as output:
            run = subprocess.run(
                command + ["--plan", "--json", "--timeout", str(PLAN_TIMEOUT),
                 "--model", receipt["model"], "--cwd", str(REPO), prompt],
                stdout=output, stderr=subprocess.STDOUT, timeout=PLAN_TIMEOUT + 15,
                check=False,
            )
        with trace.open() as output:
            for line in output:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict) and event.get("type") == "run_result":
                    result = event
        model = result.get("model") or {}
        complete = (run.returncode == 0 and result.get("finishReason") == "completed"
                    and model.get("provider") == PROVIDER and model.get("id") == receipt["model"]
                    and bool((result.get("text") or "").strip()))
        receipt["status"] = "plan_ready_for_review" if complete else "plan_failed"
        receipt["exit_code"] = run.returncode
        receipt["finish_reason"] = result.get("finishReason")
        return 0 if complete else 1
    except (OSError, subprocess.TimeoutExpired, KeyboardInterrupt):
        receipt["status"] = "plan_interrupted"
        raise
    finally:
        record()


def submit(card_id: str, state: dict, config: dict) -> None:
    chain = chain_for_card(config, card_id)
    if chain is None:
        raise RuntimeError(f"{card_id} is not covered by a configured uCore chain.")
    board = state["board"]
    sessions = state.get("sessions") or {}
    column, card = _find_column(board, card_id)
    if column["id"] != "in_progress" or sessions.get(card_id, {}).get("state") == "running":
        raise RuntimeError("Submit an In Progress card after its execution session ends.")
    revision = state.get("revision")
    if not isinstance(revision, int):
        raise TypeError("Kanban did not return a revision.")
    evidence, reason = read_result(chain, card_id)
    if evidence is None or evidence.get("chain") != chain["id"]:
        raise RuntimeError(f"Valid phase result required: {reason or 'wrong chain'}.")
    if evidence.get("status") == "complete":
        sha = evidence.get("sha", "")
        paths = evidence.get("evidence")
        if (not isinstance(sha, str) or len(sha) not in (40, 64)
                or any(char not in "0123456789abcdef" for char in sha)
                or not isinstance(paths, list) or not paths
                or not all(isinstance(path, str) and path and not Path(path).is_absolute()
                           and ".." not in Path(path).parts for path in paths)):
            raise RuntimeError("Complete results require a commit SHA and repository evidence paths.")
        subprocess.run(
            ["git", "-C", str(REPO), "cat-file", "-e", f"{sha}^{{commit}}"],
            check=True,
        )
        for path in paths:
            subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{sha}:{path}"], check=True)
    elif evidence.get("status") != "blocked" or not str(evidence.get("reason") or "").strip():
        raise RuntimeError("Provide a complete result or a blocked result with its reason.")
    review = next(item for item in board["columns"] if item["id"] == "review")
    column["cards"].remove(card)
    card["updatedAt"] = int(time.time() * 1000)
    review["cards"].append(card)
    saved = _save_board(board, sessions, revision)
    export_boards()
    print(f"{card_id} moved to Review at board revision {saved.get('revision')}.")


def run_selected(args: argparse.Namespace) -> int:
    runtime = settings.udos_home / "runtime" / "rounds" / "cli"
    runtime.mkdir(parents=True, exist_ok=True)
    request = runtime / "scheduled-plan.json"
    with (runtime / "executor.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if args.tick:
                return 0
            raise RuntimeError("Another standalone Plan executor holds the lock.") from None

        if kanban_paused(settings.udos_home):
            if args.tick:
                return 0
            raise RuntimeError(PAUSED_MESSAGE)

        if args.tick and not request.exists():
            return 0
        if args.arm and request.exists():
            raise RuntimeError("A Plan is already selected for a scheduled tick.")
        if args.plan and request.exists():
            raise RuntimeError("A scheduled Plan already holds the selection.")

        card_id = args.arm or args.plan
        if args.tick:
            card_id = json.loads(request.read_text())["card"]
        if (args.tick or args.arm) and not os.environ.get(SELECTION):
            raise RuntimeError(f"Scheduled Plans require a verified {SELECTION} prefix.")

        state = _board_state()
        card = next((item for item in eligible(state, load_config()) if item["id"] == card_id), None)
        if args.tick:
            # Consume the selection before attempting execution. A new selection
            # requires an operator after a failure or change in eligibility.
            request.unlink()
        if card is None:
            raise RuntimeError(f"{card_id} is not eligible. Check dependencies and current column.")
        if args.arm:
            tool_command("cline")
            pending = request.with_suffix(".tmp")
            pending.write_text(json.dumps({"card": card_id}) + "\n")
            pending.replace(request)
            print(f"Selected {card_id} for one scheduled Plan.")
            return 0
        return plan(card, state)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--next", action="store_true", help="List eligible cards without changing the board.")
    actions.add_argument("--plan", metavar="CARD", help="Claim and plan an eligible card.")
    actions.add_argument("--submit", metavar="CARD", help="Submit an In Progress card with phase evidence.")
    actions.add_argument("--arm", metavar="CARD", help="Select one eligible card for the next tick.")
    actions.add_argument("--tick", action="store_true", help="Run one selected Plan, or exit when idle.")
    args = parser.parse_args()
    try:
        if args.plan or args.arm or args.tick:
            return run_selected(args)
        state = _board_state()
        config = load_config()
        if args.submit:
            submit(args.submit, state, config)
            return 0
        cards = eligible(state, config)
        print(json.dumps([{"id": card["id"], "title": card["title"]} for card in cards], indent=2))
        return 0
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
