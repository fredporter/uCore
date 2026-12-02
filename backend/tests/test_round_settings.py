"""Round settings backfill: what changes, written once, with receipts."""
from __future__ import annotations

import json

import pytest

from app.services import round_settings as migrate


def board() -> dict:
    return {
        "columns": [
            {
                "id": "backlog",
                "cards": [{"id": "a1", "title": "needs plan", "autoReviewMode": "commit"}],
            },
            {"id": "in_progress", "cards": []},
            {
                "id": "review",
                "cards": [
                    {
                        "id": "r1",
                        "title": "needs agent",
                        "startInPlanMode": True,
                        "autoReviewEnabled": True,
                        "autoReviewMode": "pr",
                    }
                ],
            },
            {"id": "trash", "cards": [{"id": "done1", "title": "done"}]},
        ]
    }


@pytest.fixture
def wiring(tmp_path, monkeypatch):
    state = {"board": board(), "sessions": {}, "revision": 300}
    monkeypatch.setattr(migrate, "_board_state", lambda: json.loads(json.dumps(state)))

    saved: dict = {}

    def fake_save(current_board, sessions, revision):
        saved["board"] = current_board
        saved["revision"] = revision
        return {"board": current_board, "revision": (revision or 0) + 1}

    monkeypatch.setattr(migrate, "_save_board", fake_save)

    receipts: list[tuple[str, dict]] = []

    def fake_receipt(card, receipt):
        receipts.append((card, receipt))
        return str(tmp_path / f"{card}.receipt.json")

    monkeypatch.setattr(migrate, "_write_receipt", fake_receipt)
    return {"saved": saved, "receipts": receipts, "state": state}


def test_changes_name_only_the_missing_settings():
    delta = migrate.changes({"id": "a1", "autoReviewMode": "commit"})

    assert delta == {
        "startInPlanMode": True,
        "autoReviewEnabled": True,
        "agentId": "cline",
        "clineSettings": {"providerId": "cline", "modelId": migrate.MODEL},
        "baseRef": "main",
    }
    assert "autoReviewMode" not in delta


def test_changes_keep_an_existing_provider_choice():
    card = {"clineSettings": {"providerId": "ollama", "modelId": "llama3"}}

    assert "clineSettings" not in migrate.changes(card)


def test_plan_skips_done_cards(wiring):
    candidates = migrate.plan(wiring["state"]["board"])

    assert [item["id"] for item in candidates] == ["a1", "r1"]
    assert {item["column"] for item in candidates} == {"backlog", "review"}


def test_plan_preserves_a_chosen_review_mode(wiring):
    for candidate in migrate.plan(wiring["state"]["board"], review_mode="commit"):
        assert "autoReviewMode" not in candidate["changes"]


def test_plan_fills_a_missing_mode_with_pr(wiring):
    card = {"id": "n1"}
    delta = migrate.changes(card)

    assert delta["autoReviewMode"] == "pr"


def test_explicit_commit_mode_is_used_only_when_missing():
    assert migrate.changes({"id": "n1"}, review_mode="commit")["autoReviewMode"] == "commit"


def test_an_unknown_review_mode_is_refused():
    with pytest.raises(migrate.SettingsError, match="review mode"):
        migrate.changes({"id": "n1"}, review_mode="auto")


def test_check_changes_nothing(wiring):
    report = migrate.check()

    assert report["cards"] == 2
    assert report["board_revision"] == 300
    assert wiring["saved"] == {}
    assert wiring["receipts"] == []


def test_apply_writes_once_and_receipts_every_card(wiring):
    report = migrate.apply()

    assert wiring["saved"]["revision"] == 300
    columns = {
        column["id"]: {card["id"]: card for card in column["cards"]}
        for column in wiring["saved"]["board"]["columns"]
    }
    assert columns["backlog"]["a1"]["agentId"] == "cline"
    assert columns["backlog"]["a1"]["autoReviewMode"] == "commit"
    assert columns["review"]["r1"]["startInPlanMode"] is True
    assert columns["trash"]["done1"].get("agentId") is None

    assert [card for card, _ in wiring["receipts"]] == ["a1", "r1"]
    assert report["board_revision"] == 301
    receipt = report["configured"][0]
    assert receipt["schema"] == "ucore.round.receipt/1"
    assert receipt["intent"] == "configure"
    assert receipt["actor"] == "kanban-round-settings"
    assert receipt["board_revision"] == 301
    assert receipt["receipt"].endswith("a1.receipt.json")


def test_apply_is_quiet_when_every_card_is_complete(wiring):
    for column in wiring["state"]["board"]["columns"]:
        column["cards"] = [card for card in column["cards"] if card["id"] == "done1"]

    report = migrate.apply()

    assert report["configured"] == []
    assert wiring["saved"] == {}
    assert wiring["receipts"] == []


def test_apply_refuses_without_a_revision(wiring, monkeypatch):
    monkeypatch.setattr(
        migrate,
        "_board_state",
        lambda: {"board": wiring["state"]["board"], "sessions": {}, "revision": None},
    )

    with pytest.raises(migrate.SettingsError, match="revision"):
        migrate.apply()


def test_limit_caps_the_migration(wiring):
    report = migrate.apply(limit=1)

    assert [receipt["card"] for receipt in report["configured"]] == ["a1"]


def test_receipt_records_previous_and_written_settings(wiring):
    receipt = migrate.apply()["configured"][0]

    assert receipt["before"]["settings"]["agentId"] is None
    assert receipt["before"]["settings"]["startInPlanMode"] is None
    assert receipt["after"]["settings"]["agentId"] == "cline"
    assert receipt["after"]["settings"]["startInPlanMode"] is True


def test_repair_replaces_a_base_ref_git_cannot_resolve():
    delta = migrate.repair_changes({"id": "s1", "baseRef": "sprint/gone"}, {"main"})

    assert delta == {"baseRef": "main"}


def test_repair_keeps_a_live_base_ref():
    assert migrate.repair_changes({"id": "s1", "baseRef": "main"}, {"main"}) == {}


def test_repair_replaces_the_refused_cline_pass_provider():
    card = {
        "id": "s1",
        "baseRef": "main",
        "clineSettings": {"providerId": "cline-pass", "modelId": "cline-pass/deepseek-v4.1-flash-1017"},
    }

    delta = migrate.repair_changes(card, {"main"})

    assert delta == {"clineSettings": {"providerId": "cline", "modelId": migrate.MODEL}}


def test_repair_keeps_a_deliberate_provider_choice():
    card = {
        "id": "s1",
        "baseRef": "main",
        "clineSettings": {"providerId": "ollama", "modelId": "llama3"},
    }

    assert migrate.repair_changes(card, {"main"}) == {}


def test_repair_plan_leaves_done_cards_alone(wiring):
    board = wiring["state"]["board"]
    board["columns"][0]["cards"] = [
        {"id": "a1", "baseRef": "sprint/gone"},
        {"id": "a2", "baseRef": "main"},
    ]
    board["columns"][3]["cards"] = [{"id": "done1", "baseRef": "sprint/gone"}]

    candidates = migrate.repair_plan(board, {"main"})

    assert [item["id"] for item in candidates] == ["a1", "r1"]
    assert "done1" not in [item["id"] for item in candidates]


def test_repair_check_changes_nothing(wiring):
    report = migrate.repair_check(refs={"main"})

    assert report["refs"] == 1
    assert report["cards"] == 2
    assert wiring["saved"] == {}
    assert wiring["receipts"] == []


def test_repair_apply_writes_once_and_receipts_every_card(wiring):
    report = migrate.repair_apply(refs={"main"})

    columns = {
        column["id"]: {card["id"]: card for card in column["cards"]}
        for column in wiring["saved"]["board"]["columns"]
    }
    assert columns["backlog"]["a1"]["baseRef"] == "main"
    assert columns["trash"]["done1"].get("baseRef") is None
    assert [card for card, _ in wiring["receipts"]] == ["a1", "r1"]
    assert report["configured"][0]["intent"] == "repair"
    assert report["configured"][0]["before"]["settings"]["baseRef"] is None
    assert report["configured"][0]["after"]["settings"]["baseRef"] == "main"
    assert report["board_revision"] == 301
