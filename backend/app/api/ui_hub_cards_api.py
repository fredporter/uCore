"""UI Hub cards — a declarative dashboard lane owned outside uCore.

A product that wants a card on the dashboard installs one JSON document at
``$UDOS_HOME/ui-hub/cards/<id>.json``. uCore validates it and serves the list;
the card's own repository stays the source of truth, so uCore carries no product
names, routes or icons in its own source.

The card contract (`udos.ui-hub-card/1`) is exercised by the card repositories
themselves; `tools/validate_card.py` in `~/Code/udos-social` is the reference
validator and this module enforces the same rules. Keep them in step.

    GET /api/ui-hub/cards   → {cards, invalid, conflicts, count, directory}

Design notes:

* An invalid card is reported, never silently dropped: a card that "just does not
  appear" is the failure mode that wastes an afternoon.
* Two cards claiming one route is a conflict; the first wins by (order, id) and
  the loser is named in `conflicts` rather than half-rendering.
* Nothing is cached: the directory is small, and a card must disappear the moment
  its file is removed.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from aiohttp import web

from app.core.settings import settings

log = logging.getLogger("ucore.api.ui_hub_cards")

SCHEMA = "udos.ui-hub-card/1"
ALLOWED_FIELDS = {
    "schema",
    "id",
    "title",
    "description",
    "icon",
    "color",
    "kind",
    "route",
    "aliases",
    "target",
    "health",
    "order",
    "section",
    "owner",
    "repository",
}
REQUIRED_FIELDS = ("schema", "id", "title", "icon", "kind", "route")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
_ROUTE = re.compile(r"^/[a-z0-9][a-z0-9/_-]*$")
_COLOUR = re.compile(r"^var\(--usx-color-[a-z-]+\)$")
_HTTPS = re.compile(r"^https://[^\s]+$")
_ICON = re.compile(r"^[a-z0-9_]+$")


def cards_directory():
    """Where card documents live. Resolved at call time so tests can move UDOS_HOME."""
    return settings.udos_home / "ui-hub" / "cards"


def validate_card(card: Any) -> list[str]:
    """Return the problems with a card; an empty list means it may be served."""
    if not isinstance(card, dict):
        return ["the card must be a JSON object"]

    problems: list[str] = []
    unknown = sorted(set(card) - ALLOWED_FIELDS)
    if unknown:
        problems.append(f"unknown field(s): {', '.join(unknown)}")
    missing = [field for field in REQUIRED_FIELDS if field not in card]
    if missing:
        problems.append(f"missing required field(s): {', '.join(missing)}")
    if problems:
        return problems

    if card["schema"] != SCHEMA:
        problems.append(f"schema must be {SCHEMA}")
    if not isinstance(card["id"], str) or not _ID.match(card["id"]):
        problems.append("id must be lower-case words separated by hyphens")
    if not isinstance(card["title"], str) or not card["title"].strip():
        problems.append("title must be a non-empty string")
    elif len(card["title"]) > 40:
        problems.append("title must be 40 characters or fewer")
    if not isinstance(card["icon"], str) or not _ICON.match(card["icon"]):
        problems.append("icon must be a Material Symbols name")
    if card["kind"] not in ("surface", "external"):
        problems.append("kind must be 'surface' or 'external'")
    if not isinstance(card["route"], str) or not _ROUTE.match(card["route"]):
        problems.append("route must be an absolute path such as /social")

    colour = card.get("color")
    if colour is not None and (not isinstance(colour, str) or not _COLOUR.match(colour)):
        problems.append("color must be a USX token such as var(--usx-color-info)")

    aliases = card.get("aliases")
    if aliases is not None:
        if not isinstance(aliases, list):
            problems.append("aliases must be a list")
        else:
            for alias in aliases:
                if not isinstance(alias, str) or not _ROUTE.match(alias):
                    problems.append(f"alias {alias!r} must be an absolute path")

    target = card.get("target")
    if card["kind"] == "external" and target is None:
        problems.append("an external card needs target")
    if target is not None and (not isinstance(target, str) or not _HTTPS.match(target)):
        problems.append("target must be an https origin")

    order = card.get("order")
    if order is not None and (
        not isinstance(order, int) or isinstance(order, bool) or not 0 <= order <= 9999
    ):
        problems.append("order must be an integer between 0 and 9999")

    section = card.get("section")
    if section is not None and section not in ("apps", "extensions"):
        problems.append("section must be 'apps' or 'extensions'")

    return problems


def _routes_of(card: dict) -> list[str]:
    routes = [card["route"]]
    for alias in card.get("aliases") or []:
        if alias not in routes:
            routes.append(alias)
    return routes


def load_cards() -> dict[str, Any]:
    """Read the card directory and return what may be served, and what cannot."""
    directory = cards_directory()
    cards: list[dict] = []
    invalid: list[dict] = []
    conflicts: list[dict] = []

    if directory.is_dir():
        for path in sorted(directory.glob("*.json")):
            try:
                card = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                invalid.append({"file": path.name, "problems": [f"unreadable: {exc}"]})
                continue
            problems = validate_card(card)
            if problems:
                invalid.append({"file": path.name, "problems": problems})
                continue
            if card["id"] + ".json" != path.name:
                invalid.append(
                    {
                        "file": path.name,
                        "problems": [f"file name must be {card['id']}.json"],
                    }
                )
                continue
            cards.append(card)

    cards.sort(key=lambda card: (card.get("order", 9999), card["id"]))

    claimed: dict[str, str] = {}
    kept: list[dict] = []
    for card in cards:
        clash = next((route for route in _routes_of(card) if route in claimed), None)
        if clash is not None:
            conflicts.append({"id": card["id"], "route": clash, "held_by": claimed[clash]})
            continue
        for route in _routes_of(card):
            claimed[route] = card["id"]
        kept.append(card)

    return {
        "schema": SCHEMA,
        "directory": str(directory),
        "cards": kept,
        "invalid": invalid,
        "conflicts": conflicts,
        "count": len(kept),
    }


async def handle_ui_hub_cards(_request: web.Request) -> web.Response:
    """GET /api/ui-hub/cards — the declarative dashboard cards, and any problems."""
    payload = load_cards()
    if payload["invalid"] or payload["conflicts"]:
        log.warning(
            "UI Hub cards: %d invalid, %d conflicting",
            len(payload["invalid"]),
            len(payload["conflicts"]),
        )
    return web.json_response(payload)


def register_ui_hub_card_routes(app: web.Application) -> None:
    app.router.add_get("/api/ui-hub/cards", handle_ui_hub_cards)
    log.info("UI Hub card route registered (1 route)")
