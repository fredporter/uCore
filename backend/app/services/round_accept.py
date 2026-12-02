"""Round acceptance — settle a card against git reality, with a receipt.

Owner: uCore Engineering tooling. Two effects only:

* move the card through the board runtime's canonical ``workspace.saveState``
  mutation (the path the board UI uses for drag and drop, with its revision
  check), and
* write ``ucore.round.receipt/1`` under
  ``$UDOS_HOME/runtime/approvals/<card>/rounds/``.

It never deletes a branch or a worktree, never touches a live session, and never
changes a card that git cannot vouch for.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import time
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.services.round_state import list_approval_items

log = logging.getLogger("ucore.round_accept")

SCHEMA = "ucore.round.receipt/1"
INTENTS = ("approve", "reconcile", "park")
TARGET_COLUMN = {"approve": "trash", "reconcile": "trash", "park": "backlog"}
MIN_PARK_REASON = 8
BOARD_STATE_URL = (
    "http://127.0.0.1:3484/api/trpc/workspace.getState?input=%7B%22json%22%3Anull%7D"
)
BOARD_SAVE_URL = "http://127.0.0.1:3484/api/trpc/workspace.saveState"
BOARD_HEADERS = {"content-type": "application/json", "x-kanban-workspace-id": "ucore"}


class RoundError(RuntimeError):
    """The round cannot be settled as asked."""


def _board_state(workspace: str = "ucore") -> dict[str, Any]:
    request = urllib.request.Request(BOARD_STATE_URL, headers={**BOARD_HEADERS, "x-kanban-workspace-id": workspace})
    with urllib.request.urlopen(request, timeout=10) as response:
        body = json.loads(response.read() or b"{}")
    data = (body.get("result") or {}).get("data")
    if not isinstance(data, dict) or "board" not in data:
        raise RoundError("board runtime did not return a board")
    return data


def _save_board(board: dict[str, Any], sessions: dict[str, Any], revision: int | None, *, workspace: str = "ucore") -> dict:
    payload: dict[str, Any] = {"board": board, "sessions": sessions}
    if isinstance(revision, int):
        payload["expectedRevision"] = revision
    request = urllib.request.Request(
        BOARD_SAVE_URL,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={**BOARD_HEADERS, "x-kanban-workspace-id": workspace},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        body = json.loads(response.read() or b"{}")
    data = (body.get("result") or {}).get("data") or {}
    if not data.get("board"):
        raise RoundError(
            f"board did not accept the move: {data.get('error', 'no board returned')}"
        )
    return data


def _find_column(board: dict[str, Any], card: str) -> tuple[dict[str, Any], dict[str, Any]]:
    for column in board.get("columns", []):
        for entry in column.get("cards", []):
            if entry.get("id") == card:
                return column, entry
    raise RoundError(f"{card} is not on the requested board")


def _facts(card: str) -> dict[str, Any]:
    listing = list_approval_items(columns=("review", "in_progress", "backlog"))
    for item in listing["items"]:
        if item["card"] == card:
            return item
    raise RoundError(f"{card} has no live board row to reconcile")


def _primary_checkout_result(card: str, repository: str) -> dict[str, Any] | None:
    """Return a commit-backed complete result for a no-worktree round.

    New governed rounds operate directly on the primary ``main`` checkout. The
    phase result is their attribution boundary: its commit must be an ancestor
    of main and every evidence path must exist in that commit.
    """
    repo = Path(repository).expanduser().resolve()
    root = settings.udos_home / "runtime" / "rounds"
    for path in sorted(root.glob(f"*/{card}.json"), reverse=True):
        try:
            result = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        sha = result.get("sha")
        evidence = result.get("evidence")
        if (result.get("status") != "complete" or not isinstance(sha, str)
                or not isinstance(evidence, list) or not evidence):
            continue
        if subprocess.run(
            ["git", "-C", str(repo), "merge-base", "--is-ancestor", sha, "main"],
            capture_output=True, timeout=5, check=False,
        ).returncode != 0:
            continue
        valid = all(
            isinstance(item, str) and item and not Path(item).is_absolute()
            and ".." not in Path(item).parts
            and subprocess.run(
                ["git", "-C", str(repo), "cat-file", "-e", f"{sha}:{item}"],
                capture_output=True, timeout=5, check=False,
            ).returncode == 0
            for item in evidence
        )
        if valid:
            return {"sha": sha, "evidence": evidence, "result": str(path)}
    return None


def _write_receipt(card: str, receipt: dict[str, Any]) -> str:
    directory = settings.udos_home / "runtime" / "approvals" / card / "rounds"
    directory.mkdir(parents=True, exist_ok=True)
    path: Path = directory / f"{receipt['id']}.json"
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory, delete=False)
    try:
        json.dump(receipt, handle, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    finally:
        handle.close()
    os.replace(handle.name, path)
    return str(path)


def settle(card: str, intent: str, actor: str, reason: str = "", *, workspace: str = "ucore") -> dict[str, Any]:
    """Settle one card: approve, reconcile or park, with a receipt."""
    if intent not in INTENTS:
        raise RoundError(f"intent must be one of {', '.join(INTENTS)}")
    reason = (reason or "").strip()
    if intent == "park" and len(reason) < MIN_PARK_REASON:
        raise RoundError("parking needs a reason of at least 8 characters")

    facts = _facts(card)
    if facts["board"] != workspace:
        raise RoundError(f"{card} belongs to the {facts['board']} board, not {workspace}")

    primary_result = None
    if facts["state"] == "no_worktree":
        primary_result = _primary_checkout_result(card, facts["repository"])
        if primary_result:
            facts["state"] = "landed"
            facts["head"] = primary_result["sha"][:12]
            facts["main_head"] = primary_result["sha"][:12]
            facts["flags"] = [
                flag for flag in facts["flags"] if flag.get("code") != "no_worktree"
            ]

    state = _board_state() if workspace == "ucore" else _board_state(workspace)
    board = state["board"]
    sessions = state.get("sessions") or {}
    column, entry = _find_column(board, card)
    column_id = column.get("id", "")

    session = sessions.get(card) or {}
    if session.get("state") == "running":
        raise RoundError("the card has a live session; stop it before settling the round")

    if intent in ("approve", "reconcile"):
        if facts["state"] != "landed":
            raise RoundError(
                f"{card} is {facts['state']}: {facts['pending']} commit(s) still unapplied"
            )
        if column_id != "review":
            raise RoundError(f"{card} is in {column_id}; settle from review")
        flagged = any(flag.get("code") == "landed_while_in_review" for flag in facts["flags"])
        if intent == "reconcile" and not flagged:
            raise RoundError(f"{card} has no landed_while_in_review contradiction; use approve")

    target = TARGET_COLUMN[intent]
    if column_id == target:
        raise RoundError(f"{card} is already in {target}")

    column["cards"] = [item for item in column["cards"] if item.get("id") != card]
    moved = dict(entry)
    moved["updatedAt"] = int(time.time() * 1000)
    for candidate in board.get("columns", []):
        if candidate.get("id") == target:
            candidate.setdefault("cards", []).append(moved)
            break
    else:
        raise RoundError(f"board has no {target} column")

    board_options = {} if workspace == "ucore" else {"workspace": workspace}
    saved = _save_board(board, sessions, state.get("revision"), **board_options)

    receipt: dict[str, Any] = {
        "schema": SCHEMA,
        "id": f"{datetime.now(tz=UTC).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}",
        "card": card,
        "intent": intent,
        "workspace": workspace,
        "actor": actor,
        "at": datetime.now(tz=UTC).isoformat(),
        "reason": reason,
        "before": {
            "column": column_id,
            "state": facts["state"],
            "branch": facts.get("branch", ""),
            "commits": facts.get("commits", 0),
            "applied": facts.get("applied", 0),
            "pending": facts.get("pending", 0),
            "main_ref": facts.get("main_ref", ""),
            "main_head": facts.get("main_head", ""),
            "flags": [flag.get("code") for flag in facts["flags"]],
        },
        "after": {"column": target},
        "board_revision": saved.get("revision"),
        "kept": {"branch": facts.get("branch", ""), "worktree": facts.get("worktree")},
    }
    if primary_result:
        receipt["primary_checkout_result"] = primary_result
    receipt["receipt"] = _write_receipt(card, receipt)
    return receipt
