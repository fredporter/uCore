"""UI Hub cards — the declarative dashboard lane.

The lane exists so a product can own its own card without uCore learning its
name. These tests hold that promise from the outside: a valid card is served, a
broken one is *reported*, and two cards cannot both claim one route.
"""
from __future__ import annotations

import json

import pytest

from app.api import ui_hub_cards_api as cards_api


VALID = {
    "schema": "udos.ui-hub-card/1",
    "id": "udos-social",
    "title": "Social",
    "description": "Schedule and publish posts",
    "icon": "campaign",
    "color": "var(--usx-color-info)",
    "kind": "external",
    "route": "/social",
    "aliases": ["/social"],
    "target": "https://usocialfeed.example.workers.dev",
    "order": 520,
    "section": "apps",
}


@pytest.fixture()
def card_dir(tmp_path, monkeypatch):
    """Point the lane at a temporary UDOS_HOME so the live directory is untouched."""
    monkeypatch.setattr(cards_api.settings, "udos_home", tmp_path, raising=False)
    directory = tmp_path / "ui-hub" / "cards"
    directory.mkdir(parents=True)
    return directory


def write(directory, card, name=None):
    (directory / (name or f"{card['id']}.json")).write_text(json.dumps(card), encoding="utf-8")


def test_the_live_card_directory_is_under_udos_home(monkeypatch, tmp_path):
    monkeypatch.setattr(cards_api.settings, "udos_home", tmp_path, raising=False)
    assert cards_api.cards_directory() == tmp_path / "ui-hub" / "cards"


def test_a_valid_card_is_served(card_dir):
    write(card_dir, VALID)

    payload = cards_api.load_cards()

    assert payload["count"] == 1
    assert payload["cards"][0]["id"] == "udos-social"
    assert payload["invalid"] == []
    assert payload["conflicts"] == []


def test_an_empty_directory_is_not_an_error(card_dir):
    payload = cards_api.load_cards()

    assert payload["count"] == 0
    assert payload["cards"] == []
    assert payload["invalid"] == []


def test_a_missing_directory_is_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(cards_api.settings, "udos_home", tmp_path, raising=False)

    payload = cards_api.load_cards()

    assert payload["count"] == 0


def test_an_external_card_without_a_target_is_reported_not_dropped(card_dir):
    broken = {key: value for key, value in VALID.items() if key != "target"}
    write(card_dir, broken)

    payload = cards_api.load_cards()

    assert payload["count"] == 0
    assert payload["invalid"][0]["file"] == "udos-social.json"
    assert any("target" in problem for problem in payload["invalid"][0]["problems"])


def test_an_emoji_icon_is_refused(card_dir):
    write(card_dir, {**VALID, "icon": "📣"})

    payload = cards_api.load_cards()

    assert payload["invalid"], "an emoji is not a Material Symbols icon"
    assert payload["count"] == 0


def test_a_hex_colour_is_refused(card_dir):
    write(card_dir, {**VALID, "color": "#ff8800"})

    assert cards_api.load_cards()["count"] == 0


def test_an_unknown_field_is_refused(card_dir):
    write(card_dir, {**VALID, "priority": 1})

    payload = cards_api.load_cards()

    assert payload["count"] == 0
    assert any("unknown" in problem for problem in payload["invalid"][0]["problems"])


def test_a_relative_route_is_refused(card_dir):
    write(card_dir, {**VALID, "route": "social", "aliases": []})

    assert cards_api.load_cards()["count"] == 0


def test_the_file_name_must_match_the_id(card_dir):
    write(card_dir, VALID, name="wrong-name.json")

    payload = cards_api.load_cards()

    assert payload["count"] == 0
    assert any("file name" in problem for problem in payload["invalid"][0]["problems"])


def test_unreadable_json_is_reported(card_dir):
    (card_dir / "udos-social.json").write_text("{not json", encoding="utf-8")

    payload = cards_api.load_cards()

    assert payload["count"] == 0
    assert "unreadable" in payload["invalid"][0]["problems"][0]


def test_two_cards_cannot_claim_one_route(card_dir):
    write(card_dir, VALID)
    write(
        card_dir,
        {
            **VALID,
            "id": "udos-social-shadow",
            "title": "Social (shadow)",
            "aliases": [],
            "order": 900,
        },
    )

    payload = cards_api.load_cards()

    assert payload["count"] == 1
    assert payload["cards"][0]["id"] == "udos-social"
    assert payload["conflicts"] == [
        {"id": "udos-social-shadow", "route": "/social", "held_by": "udos-social"}
    ]


def test_order_decides_what_is_served_first(card_dir):
    write(card_dir, {**VALID, "aliases": [], "order": 900})
    write(
        card_dir,
        {**VALID, "id": "udos-other", "title": "Other", "route": "/other", "aliases": [], "order": 100},
    )

    payload = cards_api.load_cards()

    assert [card["id"] for card in payload["cards"]] == ["udos-other", "udos-social"]
