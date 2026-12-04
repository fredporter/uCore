"""The Popcorn menu stays a closed four-item vocabulary.

Cronova is surfaced through the existing Services Health id, never a new menu
entry: ``popcorn_menu.FIELDS`` is what the native delegate renders, so adding a
key widens a host contract that a Cline round does not own.
"""
from __future__ import annotations

import pytest

from app.services import popcorn_menu

EXPECTED = {"open-ucore", "services", "snackmachine", "clipboard"}


def test_the_menu_is_still_exactly_four_items():
    assert set(popcorn_menu.FIELDS) == EXPECTED
    assert "cronova" not in popcorn_menu.FIELDS


def test_normalize_refuses_an_unknown_menu_id():
    with pytest.raises(ValueError):
        popcorn_menu.normalize([{"id": "cronova"}])


def test_normalize_fills_every_field_it_knows():
    items = popcorn_menu.normalize([])

    assert [item["id"] for item in items] == list(popcorn_menu.FIELDS)
