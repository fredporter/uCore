"""Auto-advance settled phase cards, with evidence and a receipt.

Owner: uCore Engineering tooling. Lifecycle: called by
``scripts/kanban_advance.py`` (check or apply) and by
``scripts/kanban_supervisor.py --tick`` once a minute.

It moves a card from ``review`` to ``trash`` (the board's done column) only when
the phase recorded a complete result for that card, the result's commit is an
ancestor of the repository ``HEAD``, the evidence paths carry no uncommitted
tracked changes and no session is live. A chain may narrow itself to a fixed
``cards`` list; with ``cards`` absent, ``null`` or ``"*"`` every review card that
has a marker in that chain's results directory may advance, so a new card needs
no configuration edit. The write path is the board runtime's ``workspace.saveState``
with ``expectedRevision``, and every move writes a ``ucore.round.receipt/1``
receipt. It never approves a commit, never deletes a branch or worktree, and
never advances a card that belongs to no configured chain.
"""
from __future__ import annotations

import json
import subprocess
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.services.round_accept import _board_state, _save_board, _write_receipt

RESULT_SCHEMA = "ucore.phase.result/1"
CONFIG_SCHEMA = "ucore.kanban.advance/1"
RECEIPT_SCHEMA = "ucore.round.receipt/1"
ACTOR = "kanban-advance"
REVIEW_COLUMN = "review"
TARGET_COLUMN = "trash"
MAX_MOVES_PER_RUN = 5
GIT_TIMEOUT_SECONDS = 10
DEFAULT_REPOSITORY = "uCore"
DEFAULT_RESULTS = "runtime/rounds"
OPEN_ALLOWLIST = "*"


class AdvanceError(RuntimeError):
    """The advance cannot run as configured or as asked."""


def open_chain(chain: dict[str, Any]) -> bool:
    """True when the chain advances any review card with a marker.

    A chain that names its cards keeps the old behaviour. ``cards`` may be
    omitted, ``null`` or ``"*"`` to drop the allowlist for that chain.
    """
    cards = chain.get("cards")
    if cards is None or cards == OPEN_ALLOWLIST:
        return True
    return isinstance(cards, list) and not cards


def review_cards(board: dict[str, Any]) -> list[str]:
    """Card ids in the review column, in board order."""
    for column in board.get("columns", []):
        if column.get("id") == REVIEW_COLUMN:
            return [str(entry.get("id")) for entry in column.get("cards", [])]
    return []


def evidence_paths(evidence: Any) -> list[str]:
    """Repository-relative paths from a marker's evidence list.

    Entries may carry a ``#anchor``, a ``:line`` suffix or a foreign repository
    prefix such as ``uCoreMac:b74af8c udos_mac/...``. Only paths that git can
    scope inside the advancing repository survive, so the cleanliness check
    never silently degrades to the whole tree.
    """
    paths: list[str] = []
    for raw in evidence or []:
        if not isinstance(raw, str):
            continue
        text = raw.strip().split("#", 1)[0].strip()
        if not text or text.startswith("/") or text.startswith("~") or "://" in text:
            continue
        head = text.split("/", 1)[0]
        if ":" in head:
            continue
        if ":" in text:
            stem, _, tail = text.rpartition(":")
            if tail.isdigit() and stem:
                text = stem
        parts = Path(text).parts
        if not parts or ".." in parts:
            continue
        paths.append(text)
    return paths


def config_path() -> Path:
    """The repository-owned allowlist of cards that may advance themselves."""
    return Path(__file__).resolve().parents[3] / "config" / "kanban-advance.json"


def load_config() -> dict[str, Any]:
    path = config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise AdvanceError(f"advance configuration missing: {path}") from exc
    except json.JSONDecodeError as exc:
        raise AdvanceError("advance configuration is not JSON") from exc
    if not isinstance(data, dict) or data.get("schema") != CONFIG_SCHEMA:
        raise AdvanceError(f"advance configuration schema must be {CONFIG_SCHEMA}")
    chains = data.get("chains")
    if not isinstance(chains, list) or not chains:
        raise AdvanceError("advance configuration needs at least one chain")
    return data


def chain_by_id(config: dict[str, Any], chain_id: str) -> dict[str, Any]:
    for chain in config["chains"]:
        if chain.get("id") == chain_id:
            return chain
    raise AdvanceError(f"unknown chain: {chain_id}")


def repository(chain: dict[str, Any]) -> Path:
    code_root = Path(__file__).resolve().parents[3].parent
    return code_root / str(chain.get("repository") or DEFAULT_REPOSITORY)


def results_dir(chain: dict[str, Any]) -> Path:
    return settings.udos_home / str(chain.get("results") or DEFAULT_RESULTS)


def marker_path(chain: dict[str, Any], card: str) -> Path:
    return results_dir(chain) / f"{card}.json"


def _git(repo: Path, *args: str) -> tuple[bool, str]:
    """One bounded read-only git command; (ok, output)."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    output = result.stdout if result.returncode == 0 else result.stderr
    return result.returncode == 0, (output or "").strip()


def read_result(chain: dict[str, Any], card: str) -> tuple[dict[str, Any] | None, str]:
    """Load the phase's own completion record, or explain why it is unusable."""
    try:
        data = json.loads(marker_path(chain, card).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, "no result recorded"
    except (OSError, json.JSONDecodeError):
        return None, "result unreadable"
    if not isinstance(data, dict):
        return None, "result is not an object"
    if data.get("schema") != RESULT_SCHEMA:
        return None, f"result schema must be {RESULT_SCHEMA}"
    if data.get("card") != card:
        return None, "result belongs to another card"
    return data, ""


def column_of(board: dict[str, Any], card: str) -> tuple[str, dict[str, Any] | None]:
    for column in board.get("columns", []):
        for entry in column.get("cards", []):
            if entry.get("id") == card:
                return column.get("id", ""), entry
    return "", None


def _status_args(scope: list[str]) -> tuple[str, ...]:
    """One ``git status`` invocation, untracked ignored and scoped when possible."""
    args = ("status", "--porcelain", "--untracked-files=no")
    if scope:
        args += ("--", *scope)
    return args


def evaluate(
    board: dict[str, Any],
    chain: dict[str, Any],
    card: str,
    sessions: dict[str, Any] | None,
) -> dict[str, Any]:
    """Decide advance or hold for one card, with the reason either way."""
    column, entry = column_of(board, card)
    base: dict[str, Any] = {"chain": chain.get("id"), "card": card, "column": column}
    if entry is None:
        return {**base, "decision": "hold", "reason": "card is not on the board"}
    if not open_chain(chain) and card not in [str(item) for item in chain.get("cards", [])]:
        return {**base, "decision": "hold", "reason": "card is not in the allowlist"}
    if column != REVIEW_COLUMN:
        return {**base, "decision": "hold", "reason": f"card is in {column or 'nowhere'}"}
    if ((sessions or {}).get(card) or {}).get("state") == "running":
        return {**base, "decision": "hold", "reason": "a live session is attached"}
    result, problem = read_result(chain, card)
    if result is None:
        return {**base, "decision": "hold", "reason": problem}
    if result.get("status") != "complete":
        status = str(result.get("status") or "missing")
        return {**base, "decision": "hold", "reason": f"phase status is {status}"}
    evidence = result.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return {**base, "decision": "hold", "reason": "no evidence recorded"}
    scope = evidence_paths(evidence)
    sha = str(result.get("sha") or "").strip()
    if not sha:
        return {**base, "decision": "hold", "reason": "no commit recorded"}
    repo = repository(chain)
    ok, _ = _git(repo, "cat-file", "-e", f"{sha}^{{commit}}")
    if not ok:
        return {**base, "decision": "hold", "reason": f"commit {sha} is not in the repository"}
    ok, _ = _git(repo, "merge-base", "--is-ancestor", sha, "HEAD")
    if not ok:
        return {**base, "decision": "hold", "reason": f"commit {sha} is not an ancestor of HEAD"}
    ok, dirty = _git(repo, *_status_args(scope))
    if not ok:
        return {**base, "decision": "hold", "reason": "repository status unavailable"}
    if dirty:
        return {**base, "decision": "hold", "reason": "working tree is not clean"}
    return {
        **base,
        "decision": "advance",
        "reason": f"phase complete at {sha}",
        "sha": sha,
        "evidence": evidence,
        "scope": scope,
        "result": str(marker_path(chain, card)),
    }


def check(chain_id: str | None = None) -> dict[str, Any]:
    """Report every candidate card without changing the board."""
    config = load_config()
    chains = [chain_by_id(config, chain_id)] if chain_id else config["chains"]
    state = _board_state()
    board = state.get("board") or {}
    sessions = state.get("sessions") or {}
    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for chain in chains:
        chain_key = str(chain.get("id"))
        cards = review_cards(board) if open_chain(chain) else list(chain.get("cards") or [])
        for card in cards:
            key = (chain_key, str(card))
            if key in seen:
                continue
            seen.add(key)
            results.append(evaluate(board, chain, str(card), sessions))
    return {
        "schema": CONFIG_SCHEMA,
        "board_revision": state.get("revision"),
        "results": results,
    }


def _advance_card(chain: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Re-check one candidate against a fresh board read, then move it."""
    card = candidate["card"]
    state = _board_state()
    board = state.get("board") or {}
    sessions = state.get("sessions") or {}
    fresh = evaluate(board, chain, card, sessions)
    if fresh["decision"] != "advance":
        raise AdvanceError(fresh["reason"])

    column_id, entry = column_of(board, card)
    source = next(
        (column for column in board.get("columns", []) if column.get("id") == column_id), None
    )
    target = next(
        (column for column in board.get("columns", []) if column.get("id") == TARGET_COLUMN), None
    )
    if source is None or target is None:
        raise AdvanceError("board has no review or trash column")
    source["cards"] = [item for item in source.get("cards", []) if item.get("id") != card]
    moved = dict(entry or {})
    moved["updatedAt"] = int(time.time() * 1000)
    target.setdefault("cards", []).append(moved)

    saved = _save_board(board, sessions, state.get("revision"))
    now = datetime.now(tz=UTC)
    receipt: dict[str, Any] = {
        "schema": RECEIPT_SCHEMA,
        "id": f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}",
        "card": card,
        "intent": "advance",
        "actor": ACTOR,
        "at": now.isoformat(),
        "reason": fresh["reason"],
        "before": {
            "column": column_id,
            "state": "complete",
            "commit": fresh["sha"],
            "evidence": fresh["evidence"],
            "scope": fresh.get("scope", []),
            "marker": fresh["result"],
        },
        "after": {"column": TARGET_COLUMN},
        "board_revision": saved.get("revision"),
        "kept": {"branch": "", "worktree": ""},
    }
    receipt["receipt"] = _write_receipt(card, receipt)
    return receipt


def apply(chain_id: str | None = None, limit: int = MAX_MOVES_PER_RUN) -> dict[str, Any]:
    """Advance the cards that pass every check; report the rest unchanged."""
    report = check(chain_id)
    config = load_config()
    candidates = [item for item in report["results"] if item["decision"] == "advance"]
    moved: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for candidate in candidates[:limit]:
        chain = chain_by_id(config, str(candidate.get("chain")))
        try:
            moved.append(_advance_card(chain, candidate))
        except (AdvanceError, OSError) as exc:
            errors.append({"card": str(candidate.get("card")), "error": str(exc)})
    held = [item for item in report["results"] if item["decision"] != "advance"]
    held += [
        {**candidate, "decision": "hold", "reason": "deferred by the per-run limit"}
        for candidate in candidates[limit:]
    ]
    return {
        "schema": CONFIG_SCHEMA,
        "moved": moved,
        "held": held,
        "errors": errors,
        "board_revision": report.get("board_revision"),
    }

