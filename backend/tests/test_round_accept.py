"""Round acceptance: approve, reconcile and park, with receipts."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import round_accept as rounds

LANDED = {
    "card": "69a7d",
    "board": "ucore",
    "state": "landed",
    "column": "review",
    "branch": "sprint/av-02-reference-pins",
    "commits": 15,
    "applied": 15,
    "pending": 0,
    "main_ref": "main",
    "main_head": "7f35a8e",
    "worktree": "/Users/fredbook/.cline/worktrees/69a7d/uCore",
    "flags": [{"code": "landed_while_in_review", "severity": "contradiction", "label": "x"}],
}

BOARD = {
    "columns": [
        {"id": "backlog", "cards": [{"id": "3f238"}]},
        {"id": "in_progress", "cards": []},
        {"id": "review", "cards": [{"id": "69a7d", "title": "AV-02"}]},
        {"id": "trash", "cards": []},
    ]
}


@pytest.fixture
def wiring(tmp_path, monkeypatch):
    monkeypatch.setattr(rounds.settings, "udos_home", tmp_path)
    monkeypatch.setattr(rounds, "_facts", lambda card: dict(LANDED))
    monkeypatch.setattr(
        rounds, "_board_state", lambda: {"board": json.loads(json.dumps(BOARD)), "sessions": {}, "revision": 186}
    )
    saved = {}

    def fake_save(board, sessions, revision):
        saved["board"] = board
        saved["revision"] = revision
        return {"board": board, "revision": (revision or 0) + 1}

    monkeypatch.setattr(rounds, "_save_board", fake_save)
    return saved


def test_reconcile_moves_a_landed_review_card_to_done(wiring, tmp_path) -> None:
    receipt = rounds.settle("69a7d", "reconcile", "owner", "AV-02 replayed by auto review")

    columns = {column["id"]: [card["id"] for card in column["cards"]] for column in wiring["board"]["columns"]}
    assert columns["review"] == []
    assert columns["trash"] == ["69a7d"]
    assert wiring["revision"] == 186
    assert receipt["schema"] == "ucore.round.receipt/1"
    assert receipt["before"]["flags"] == ["landed_while_in_review"]
    assert receipt["after"] == {"column": "trash"}
    stored = json.loads(Path(receipt["receipt"]).read_text())
    assert stored["intent"] == "reconcile"
    assert stored["kept"]["branch"] == "sprint/av-02-reference-pins"


def test_approve_requires_a_landed_round(wiring, monkeypatch) -> None:
    monkeypatch.setattr(rounds, "_facts", lambda card: {**LANDED, "state": "partial", "pending": 4})
    with pytest.raises(rounds.RoundError, match="still unapplied"):
        rounds.settle("69a7d", "approve", "owner")


def test_approve_accepts_commit_backed_primary_checkout_result(wiring, monkeypatch) -> None:
    monkeypatch.setattr(
        rounds,
        "_facts",
        lambda card: {
            **LANDED,
            "state": "no_worktree",
            "repository": "/tmp/uCore",
            "branch": "",
            "worktree": None,
            "flags": [{"code": "no_worktree"}],
        },
    )
    monkeypatch.setattr(
        rounds,
        "_primary_checkout_result",
        lambda card, repository: {
            "sha": "a" * 40,
            "evidence": ["scripts/kanban_cli_round.py"],
            "result": "/tmp/result.json",
        },
    )

    receipt = rounds.settle("69a7d", "approve", "owner")

    assert receipt["before"]["state"] == "landed"
    assert receipt["after"] == {"column": "trash"}
    assert receipt["primary_checkout_result"]["sha"] == "a" * 40


def test_reconcile_requires_the_contradiction(wiring, monkeypatch) -> None:
    monkeypatch.setattr(rounds, "_facts", lambda card: {**LANDED, "flags": []})
    with pytest.raises(rounds.RoundError, match="use approve"):
        rounds.settle("69a7d", "reconcile", "owner")


def test_a_live_session_blocks_settling(wiring, monkeypatch) -> None:
    monkeypatch.setattr(
        rounds, "_board_state", lambda: {"board": json.loads(json.dumps(BOARD)), "sessions": {"69a7d": {"state": "running"}}, "revision": 186}
    )
    with pytest.raises(rounds.RoundError, match="live session"):
        rounds.settle("69a7d", "approve", "owner")


def test_park_needs_a_reason_and_moves_to_backlog(wiring) -> None:
    with pytest.raises(rounds.RoundError, match="reason"):
        rounds.settle("69a7d", "park", "owner", "wait")
    receipt = rounds.settle("69a7d", "park", "owner", "waiting on the reference pins round")
    columns = {column["id"]: [card["id"] for card in column["cards"]] for column in wiring["board"]["columns"]}
    assert columns["backlog"] == ["3f238", "69a7d"]
    assert receipt["after"] == {"column": "backlog"}


def test_unknown_intent_is_refused(wiring) -> None:
    with pytest.raises(rounds.RoundError, match="intent must be"):
        rounds.settle("69a7d", "merge", "owner")


def test_foreign_board_is_refused(wiring, monkeypatch) -> None:
    monkeypatch.setattr(rounds, "_facts", lambda card: {**LANDED, "board": "uflow"})
    with pytest.raises(rounds.RoundError, match="not ucore"):
        rounds.settle("69a7d", "approve", "owner")

def test_park_uses_the_cards_board(wiring, monkeypatch) -> None:
    monkeypatch.setattr(rounds, "_facts", lambda card: {**LANDED, "board": "groovebox"})
    loaded = []
    written = []

    def load(workspace):
        loaded.append(workspace)
        return {"board": json.loads(json.dumps(BOARD)), "sessions": {}, "revision": 186}

    def save(board, sessions, revision, *, workspace):
        written.append(workspace)
        return {"board": board, "revision": revision + 1}

    monkeypatch.setattr(rounds, "_board_state", load)
    monkeypatch.setattr(rounds, "_save_board", save)
    result = rounds.settle("69a7d", "park", "owner", "Review later", workspace="groovebox")
    assert loaded == written == ["groovebox"]
    assert result["after"]["column"] == "backlog"
