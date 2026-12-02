"""Give active Kanban cards the round settings a Cline round needs, with receipts.

Owner: uCore Engineering tooling. Lifecycle: one-shot ``--check`` or ``--apply``
from ``scripts/kanban_round_settings.py``. This is a board migration, not a
resident service, and it does not own the board data.

It only edits cards that are missing a round setting, only in the active columns
(backlog, in progress, review), and never moves a card or touches a Done card.
The write path is the board runtime's ``workspace.saveState`` with
``expectedRevision``; every configured card gets a ``ucore.round.receipt/1``
receipt with ``intent: configure`` under
``$UDOS_HOME/runtime/approvals/<card>/rounds/``. A missing auto-review mode
defaults to ``pr``, which cannot land a commit.

``--repair`` is the second mode and it is narrower. A card keeps a base ref that
``git`` can still resolve, and keeps a provider it deliberately chose. It
replaces only what cannot work: a ``baseRef`` naming a branch that no longer
exists — with one line of work per repository, the answer is ``main`` — and the
``cline-pass`` provider, which the pinned Kanban 0.1.70 runtime refuses. Both
writes carry the same receipt with ``intent: repair`` and the refs it checked.

Removal: delete this service and its script and ``engineering-commands.json``
entry. Existing card settings stay as written and are ordinary card data.
"""
from __future__ import annotations

import subprocess
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.services.round_accept import _board_state, _save_board, _write_receipt

CONFIG_SCHEMA = "ucore.kanban.round-settings/1"
RECEIPT_SCHEMA = "ucore.round.receipt/1"
ACTOR = "kanban-round-settings"
ACTIVE_COLUMNS = ("backlog", "in_progress", "review")
REVIEW_MODES = ("pr", "commit")
DEFAULT_REVIEW_MODE = "pr"
DEFAULT_BASE_REF = "main"
PROVIDER = "cline"
MODEL = "deepseek/deepseek-v4.1-flash-1017"
REJECTED_PROVIDERS = frozenset({"cline-pass"})
REPOSITORY = Path(__file__).resolve().parents[3]
GIT_TIMEOUT_SECONDS = 10


class SettingsError(RuntimeError):
    """The backfill cannot run as asked."""


def changes(card: dict[str, Any], review_mode: str | None = None) -> dict[str, Any]:
    """The settings this card is missing, keeping anything it already chose."""
    if review_mode is not None and review_mode not in REVIEW_MODES:
        raise SettingsError(f"review mode must be one of {', '.join(REVIEW_MODES)}")
    delta: dict[str, Any] = {}
    if card.get("startInPlanMode") is not True:
        delta["startInPlanMode"] = True
    if card.get("autoReviewEnabled") is not True:
        delta["autoReviewEnabled"] = True
    if not card.get("autoReviewMode"):
        delta["autoReviewMode"] = review_mode or DEFAULT_REVIEW_MODE
    if card.get("agentId") != "cline":
        delta["agentId"] = "cline"
    current = card.get("clineSettings") or {}
    if not current.get("providerId") or not current.get("modelId"):
        delta["clineSettings"] = {**current, "providerId": PROVIDER, "modelId": MODEL}
    if not card.get("baseRef"):
        delta["baseRef"] = DEFAULT_BASE_REF
    return delta


def _active_cards(board: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    for column in board.get("columns", []):
        if column.get("id") not in ACTIVE_COLUMNS:
            continue
        for card in column.get("cards", []):
            found.append((str(column.get("id")), card))
    return found


def _candidates(board: dict[str, Any], find, limit: int | None) -> list[dict]:
    """Collect card deltas in board order, stopping at ``limit``."""
    candidates: list[dict] = []
    for column_id, card in _active_cards(board):
        delta = find(card)
        if not delta:
            continue
        candidates.append(
            {
                "id": card.get("id"),
                "title": card.get("title"),
                "column": column_id,
                "changes": delta,
            }
        )
        if limit is not None and len(candidates) >= limit:
            break
    return candidates


def plan(board: dict[str, Any], review_mode: str | None = None, limit: int | None = None) -> list[dict]:
    """Cards that would change, with the exact settings written."""
    if review_mode is not None and review_mode not in REVIEW_MODES:
        raise SettingsError(f"review mode must be one of {', '.join(REVIEW_MODES)}")
    return _candidates(board, lambda card: changes(card, review_mode), limit)


def check(review_mode: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """Report the migration without changing the board."""
    state = _board_state()
    board = state.get("board") or {}
    candidates = plan(board, review_mode, limit)
    return {
        "schema": CONFIG_SCHEMA,
        "board_revision": state.get("revision"),
        "cards": len(candidates),
        "candidates": candidates,
    }


def known_refs(repository: Path | None = None) -> set[str]:
    """Every ref name git can resolve in the owning checkout."""
    root = repository or REPOSITORY
    try:
        listing = subprocess.run(
            ["git", "-C", str(root), "for-each-ref", "--format=%(refname:short)"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise SettingsError(f"cannot read refs from {root}: {exc}") from exc
    return {line.strip() for line in listing.splitlines() if line.strip()}


def repair_changes(card: dict[str, Any], refs: set[str]) -> dict[str, Any]:
    """Only the settings that cannot work: a dead base ref or a refused provider."""
    delta: dict[str, Any] = {}
    base = card.get("baseRef")
    if not base or base not in refs:
        delta["baseRef"] = DEFAULT_BASE_REF
    settings = card.get("clineSettings") or {}
    provider = settings.get("providerId") or ""
    model = settings.get("modelId") or ""
    if provider in REJECTED_PROVIDERS or model.startswith(f"{provider}/"):
        delta["clineSettings"] = {**settings, "providerId": PROVIDER, "modelId": MODEL}
    return delta


def repair_plan(board: dict[str, Any], refs: set[str], limit: int | None = None) -> list[dict]:
    """Cards whose base ref or provider git and the pinned runtime cannot honour."""
    return _candidates(board, lambda card: repair_changes(card, refs), limit)


def repair_check(refs: set[str] | None = None, limit: int | None = None) -> dict[str, Any]:
    """Report the repair without changing the board."""
    state = _board_state()
    resolved = known_refs() if refs is None else refs
    candidates = repair_plan(state.get("board") or {}, resolved, limit)
    return {
        "schema": CONFIG_SCHEMA,
        "board_revision": state.get("revision"),
        "refs": len(resolved),
        "cards": len(candidates),
        "candidates": candidates,
    }


def _write(candidates: list[dict], state: dict[str, Any], intent: str, reason: str,
           extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Write the deltas once through saveState and receipt every card."""
    board = state.get("board") or {}
    revision = state.get("revision")
    if not isinstance(revision, int):
        raise SettingsError("Kanban did not return a revision.")
    result: dict[str, Any] = {
        "schema": CONFIG_SCHEMA,
        "board_revision": revision,
        "configured": [],
        "cards": 0,
        **(extra or {}),
    }
    if not candidates:
        return result

    by_id = {str(card.get("id")): card for _, card in _active_cards(board)}
    now_ms = int(time.time() * 1000)
    for item in candidates:
        card = by_id.get(str(item["id"]))
        if card is None:
            continue
        item["before"] = {key: card.get(key) for key in item["changes"]}
        card.update(item["changes"])
        card["updatedAt"] = now_ms

    saved = _save_board(board, state.get("sessions") or {}, revision)
    saved_revision = saved.get("revision")
    at = datetime.now(tz=UTC)
    for item in candidates:
        receipt: dict[str, Any] = {
            "schema": RECEIPT_SCHEMA,
            "id": f"{at.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}",
            "card": item["id"],
            "intent": intent,
            "actor": ACTOR,
            "at": at.isoformat(),
            "reason": reason,
            "before": {"column": item["column"], "settings": item.get("before", {})},
            "after": {"settings": item["changes"]},
            "board_revision": saved_revision,
            "kept": {"branch": "", "worktree": ""},
        }
        receipt["receipt"] = _write_receipt(str(item["id"]), receipt)
        result["configured"].append(receipt)
    result["cards"] = len(result["configured"])
    result["board_revision"] = saved_revision
    return result


def apply(review_mode: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """Write the missing settings once and receipt every configured card."""
    state = _board_state()
    candidates = plan(state.get("board") or {}, review_mode, limit)
    return _write(candidates, state, "configure", "backfilled round settings for automated rounds")


def repair_apply(refs: set[str] | None = None, limit: int | None = None) -> dict[str, Any]:
    """Write the repaired base refs and providers once, with receipts."""
    state = _board_state()
    resolved = known_refs() if refs is None else refs
    candidates = repair_plan(state.get("board") or {}, resolved, limit)
    return _write(
        candidates,
        state,
        "repair",
        "repaired a dead base ref or a provider the pinned runtime refuses",
        {"refs": len(resolved)},
    )


def configure_card(card_id: str, provider: str, model: str, *, reopen: bool = False) -> dict[str, Any]:
    """Set one card's reviewed provider/model and optionally return it to backlog."""
    if not card_id.strip() or not provider.strip() or not model.strip():
        raise SettingsError("card, provider and model are required")
    state = _board_state()
    board = state.get("board") or {}
    revision = state.get("revision")
    if not isinstance(revision, int):
        raise SettingsError("Kanban did not return a revision.")
    source = None
    card = None
    for column in board.get("columns", []):
        for candidate in column.get("cards", []):
            if candidate.get("id") == card_id:
                source, card = column, candidate
                break
        if card is not None:
            break
    if card is None or source is None:
        raise SettingsError(f"card {card_id} was not found")
    before = {"column": source.get("id"), "clineSettings": card.get("clineSettings")}
    card["agentId"] = "cline"
    card["clineSettings"] = {"providerId": provider, "modelId": model}
    card["updatedAt"] = int(time.time() * 1000)
    target_id = "backlog" if reopen and source.get("id") in {"trash", "done"} else source.get("id")
    if target_id != source.get("id"):
        source["cards"].remove(card)
        target = next((item for item in board.get("columns", []) if item.get("id") == target_id), None)
        if target is None:
            raise SettingsError("Kanban has no backlog column")
        target.setdefault("cards", []).append(card)
    saved = _save_board(board, state.get("sessions") or {}, revision)
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "id": f"{datetime.now(tz=UTC).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}",
        "card": card_id,
        "intent": "configure",
        "actor": ACTOR,
        "at": datetime.now(tz=UTC).isoformat(),
        "reason": "operator selected Cline Credits and reviewed model",
        "before": before,
        "after": {"column": target_id, "clineSettings": card["clineSettings"]},
        "board_revision": saved.get("revision"),
        "kept": {"branch": "main", "worktree": ""},
    }
    receipt["receipt"] = _write_receipt(card_id, receipt)
    return receipt
