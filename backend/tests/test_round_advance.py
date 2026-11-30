"""Phase auto-advance: evidence, revision check and receipts."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import round_advance as advance

CHAIN = {
    "id": "b229c",
    "repository": "uCore",
    "results": "runtime/rounds/b229c",
    "cards": ["25e5e", "f2565", "3778f"],
}
CONFIG = {"schema": advance.CONFIG_SCHEMA, "chains": [CHAIN]}
SHA = "5fd6284"


def board(column: str = "review", card: str = "25e5e") -> dict:
    columns = {
        "backlog": [],
        "in_progress": [],
        "review": [],
        "trash": [],
    }
    columns[column] = [{"id": card, "title": "Phase 1"}]
    return {"columns": [{"id": key, "cards": value} for key, value in columns.items()]}


def result(**overrides) -> dict:
    payload = {
        "schema": advance.RESULT_SCHEMA,
        "chain": "b229c",
        "card": "25e5e",
        "status": "complete",
        "sha": SHA,
        "evidence": ["docs/handovers/UNIVERSAL_COMPATIBILITY_2026-11-30.md"],
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def wiring(tmp_path, monkeypatch):
    config_file = tmp_path / "kanban-advance.json"
    config_file.write_text(json.dumps(CONFIG))
    monkeypatch.setattr(advance, "config_path", lambda: config_file)
    monkeypatch.setattr(advance.settings, "udos_home", tmp_path)
    monkeypatch.setattr(advance, "_write_receipt", lambda card, receipt: str(tmp_path / f"{card}.receipt.json"))

    state = {"board": board(), "sessions": {}, "revision": 230}
    monkeypatch.setattr(advance, "_board_state", lambda: json.loads(json.dumps(state)) | {"sessions": state["sessions"]})

    saved: dict = {}

    def fake_save(current_board, sessions, revision):
        saved["board"] = current_board
        saved["revision"] = revision
        return {"board": current_board, "revision": (revision or 0) + 1}

    monkeypatch.setattr(advance, "_save_board", fake_save)

    markers = tmp_path / "runtime" / "rounds" / "b229c"
    markers.mkdir(parents=True)
    (markers / "25e5e.json").write_text(json.dumps(result()))

    git_calls: list[tuple[str, ...]] = []

    def fake_git(repo, *args):
        git_calls.append(args)
        if args[:2] == ("cat-file", "-e"):
            return (SHA in args[2], "" if SHA in args[2] else "missing")
        if args[:2] == ("merge-base", "--is-ancestor"):
            return (args[2] == SHA, "")
        if args[:2] == ("status", "--porcelain"):
            return True, ""
        return False, "unexpected"

    monkeypatch.setattr(advance, "_git", fake_git)
    return {"saved": saved, "git": git_calls, "markers": markers, "tmp": tmp_path}


def test_advances_a_complete_review_card_to_done(wiring):
    receipt = advance.apply("b229c")["moved"][0]

    board_after = wiring["saved"]["board"]
    columns = {column["id"]: [card["id"] for card in column["cards"]] for column in board_after["columns"]}
    assert columns["review"] == []
    assert columns["trash"] == ["25e5e"]
    assert wiring["saved"]["revision"] == 230
    assert receipt["schema"] == "ucore.round.receipt/1"
    assert receipt["intent"] == "advance"
    assert receipt["actor"] == "kanban-advance"
    assert receipt["before"]["commit"] == SHA
    assert receipt["after"] == {"column": "trash"}


def test_check_changes_nothing(wiring):
    report = advance.check("b229c")
    assert report["results"][0]["decision"] == "advance"
    assert wiring["saved"] == {}


def test_holds_without_a_result_marker(wiring):
    (wiring["markers"] / "25e5e.json").unlink()
    report = advance.check("b229c")
    assert report["results"][0]["reason"] == "no result recorded"
    assert advance.apply("b229c")["moved"] == []


def test_holds_when_the_phase_is_not_complete(wiring):
    (wiring["markers"] / "25e5e.json").write_text(json.dumps(result(status="blocked")))
    assert advance.check("b229c")["results"][0]["reason"] == "phase status is blocked"


def test_holds_when_the_result_belongs_to_another_card(wiring):
    (wiring["markers"] / "25e5e.json").write_text(json.dumps(result(card="f2565")))
    assert advance.check("b229c")["results"][0]["reason"] == "result belongs to another card"


def test_holds_without_evidence(wiring):
    (wiring["markers"] / "25e5e.json").write_text(json.dumps(result(evidence=[])))
    assert advance.check("b229c")["results"][0]["reason"] == "no evidence recorded"



def test_holds_when_the_commit_is_not_an_ancestor(wiring, monkeypatch):
    def fake_git(repo, *args):
        if args[:2] == ("cat-file", "-e"):
            return True, ""
        if args[:2] == ("merge-base", "--is-ancestor"):
            return False, ""
        return True, ""

    monkeypatch.setattr(advance, "_git", fake_git)
    reason = advance.check("b229c")["results"][0]["reason"]
    assert reason == f"commit {SHA} is not an ancestor of HEAD"


def test_holds_when_the_commit_is_absent(wiring, monkeypatch):
    monkeypatch.setattr(advance, "_git", lambda repo, *args: (False, "missing"))
    assert advance.check("b229c")["results"][0]["reason"] == f"commit {SHA} is not in the repository"


def test_holds_when_the_worktree_is_dirty(wiring, monkeypatch):
    def fake_git(repo, *args):
        if args[:2] == ("status", "--porcelain"):
            return True, " M docs/handover.md"
        return True, ""

    monkeypatch.setattr(advance, "_git", fake_git)
    assert advance.check("b229c")["results"][0]["reason"] == "working tree is not clean"


def test_holds_while_a_session_is_live(wiring, monkeypatch):
    state = {"board": board(), "sessions": {"25e5e": {"state": "running"}}, "revision": 231}
    monkeypatch.setattr(advance, "_board_state", lambda: state)
    assert advance.check("b229c")["results"][0]["reason"] == "a live session is attached"


def test_holds_when_the_card_is_not_allowlisted(wiring):
    chain = {**CHAIN, "cards": ["f2565"]}
    decision = advance.evaluate(board(), chain, "25e5e", {})
    assert decision["reason"] == "card is not in the allowlist"


def test_holds_when_the_card_is_not_in_review(wiring):
    decision = advance.evaluate(board(column="in_progress"), CHAIN, "25e5e", {})
    assert decision["reason"] == "card is in in_progress"


def test_holds_when_the_card_is_already_done(wiring):
    decision = advance.evaluate(board(column="trash"), CHAIN, "25e5e", {})
    assert decision["reason"] == "card is in trash"


def test_apply_stops_at_the_limit(wiring, monkeypatch):
    for card in ("f2565", "3778f"):
        (wiring["markers"] / f"{card}.json").write_text(json.dumps(result(card=card)))
    board_all = {
        "columns": [
            {"id": "backlog", "cards": []},
            {"id": "in_progress", "cards": []},
            {"id": "review", "cards": [{"id": card, "title": card} for card in CHAIN["cards"]]},
            {"id": "trash", "cards": []},
        ]
    }
    monkeypatch.setattr(
        advance,
        "_board_state",
        lambda: {"board": json.loads(json.dumps(board_all)), "sessions": {}, "revision": 240},
    )
    report = advance.apply("b229c", limit=1)
    assert [receipt["card"] for receipt in report["moved"]] == ["25e5e"]
    assert {item["card"] for item in report["held"]} == {"f2565", "3778f"}


def test_unknown_chain_is_refused(wiring):
    with pytest.raises(advance.AdvanceError, match="unknown chain"):
        advance.check("nope")


def test_missing_config_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(advance, "config_path", lambda: tmp_path / "absent.json")
    with pytest.raises(advance.AdvanceError, match="configuration missing"):
        advance.load_config()


def test_wrong_config_schema_is_refused(tmp_path, monkeypatch):
    path = tmp_path / "kanban-advance.json"
    path.write_text(json.dumps({"schema": "other/1", "chains": []}))
    monkeypatch.setattr(advance, "config_path", lambda: path)
    with pytest.raises(advance.AdvanceError, match="schema must be"):
        advance.load_config()


def test_evidence_paths_normalises_anchors_prefixes_and_absolute_paths():
    assert advance.evidence_paths(
        [
            "docs/handovers/X.md#phase-1--inventory",
            "uCoreMac:b74af8c udos_mac/src/file_monitor.py",
            "/abs/path.md",
            "~/Vault/note.md",
            "backend/tests/test_x.py:42",
            "https://example.com/doc",
        ]
    ) == ["docs/handovers/X.md", "backend/tests/test_x.py"]


def test_an_open_chain_advances_a_card_it_does_not_list(wiring):
    chain = {**CHAIN, "cards": "*"}
    (wiring["markers"] / "new99.json").write_text(json.dumps(result(card="new99")))

    decision = advance.evaluate(board(card="new99"), chain, "new99", {})

    assert decision["decision"] == "advance"
    assert decision["scope"] == ["docs/handovers/UNIVERSAL_COMPATIBILITY_2026-11-30.md"]


def test_an_open_chain_still_holds_a_card_without_a_marker(wiring):
    chain = {**CHAIN, "cards": None}

    decision = advance.evaluate(board(card="new99"), chain, "new99", {})

    assert decision["reason"] == "no result recorded"


def test_an_empty_cards_list_opens_the_chain(wiring):
    chain = {**CHAIN, "cards": []}
    (wiring["markers"] / "new99.json").write_text(json.dumps(result(card="new99")))

    assert advance.evaluate(board(card="new99"), chain, "new99", {})["decision"] == "advance"


def test_check_covers_every_review_card_on_an_open_chain(wiring, monkeypatch):
    config = {"schema": advance.CONFIG_SCHEMA, "chains": [{**CHAIN, "cards": "*"}]}
    path = wiring["tmp"] / "open-advance.json"
    path.write_text(json.dumps(config))
    monkeypatch.setattr(advance, "config_path", lambda: path)
    (wiring["markers"] / "f2565.json").write_text(json.dumps(result(card="f2565")))
    two = {
        "columns": [
            {"id": "backlog", "cards": []},
            {"id": "in_progress", "cards": []},
            {
                "id": "review",
                "cards": [{"id": "25e5e", "title": "a"}, {"id": "f2565", "title": "b"}],
            },
            {"id": "trash", "cards": []},
        ]
    }
    monkeypatch.setattr(
        advance,
        "_board_state",
        lambda: {"board": two, "sessions": {}, "revision": 250},
    )

    results = advance.check("b229c")["results"]

    assert [item["card"] for item in results] == ["25e5e", "f2565"]
    assert [item["decision"] for item in results] == ["advance", "advance"]


def test_cleanliness_is_scoped_to_the_evidenced_paths(wiring):
    advance.check("b229c")

    status_calls = [args for args in wiring["git"] if args[:2] == ("status", "--porcelain")]

    assert status_calls == [
        (
            "status",
            "--porcelain",
            "--untracked-files=no",
            "--",
            "docs/handovers/UNIVERSAL_COMPATIBILITY_2026-11-30.md",
        )
    ]


def test_dirt_outside_the_evidenced_paths_does_not_hold(wiring, monkeypatch):
    def fake_git(repo, *args):
        if args[:2] == ("status", "--porcelain"):
            return True, " M gridui-canvas.ts" if "gridui-canvas.ts" in args else ""
        return True, ""

    monkeypatch.setattr(advance, "_git", fake_git)

    assert advance.check("b229c")["results"][0]["decision"] == "advance"


def test_untracked_files_never_hold_when_no_repository_path_is_evidenced(wiring, monkeypatch):
    (wiring["markers"] / "25e5e.json").write_text(
        json.dumps(result(evidence=["uCoreMac:b74af8c udos_mac/src/file_monitor.py"]))
    )
    calls: list[tuple[str, ...]] = []

    def fake_git(repo, *args):
        calls.append(args)
        if "--untracked-files=no" in args:
            return True, ""
        return True, "?? scripts/kanban_cli_round.py"

    monkeypatch.setattr(advance, "_git", fake_git)

    decision = advance.check("b229c")["results"][0]

    assert decision["decision"] == "advance"
    assert decision["scope"] == []
    assert ("status", "--porcelain", "--untracked-files=no") in calls


def test_a_marker_with_only_foreign_evidence_still_advances_with_an_empty_scope(wiring):
    (wiring["markers"] / "25e5e.json").write_text(
        json.dumps(
            result(
                evidence=[
                    "uCoreMac:b74af8c udos_mac/src/file_monitor.py",
                    "https://github.com/fredporter/uCore/pull/77",
                ]
            )
        )
    )

    decision = advance.check("b229c")["results"][0]

    assert decision["decision"] == "advance"
    assert decision["scope"] == []

