"""Baby Shark fixture support: load the derived corpus and reproduce its mechanics.

This module is test support only. It deliberately does not add a campaign metric to the
runtime; it recomputes the documented mechanics so the archived figures can be compared
with the fixture goldens and with the pinned edition output.

The fixtures are derived, not recovered. See ``fixtures/baby_shark/MANIFEST.json``.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "baby_shark"
VERSIONS = ("v1", "v2")

#: Stable Binder doc ids for the three fixture sources, one revision per version.
FIXTURE_FILES = (
    ("src_tickets", "tickets.jsonl"),
    ("src_spend", "spend_windows.json"),
    ("src_plan", "plan.json"),
)


def files_for(version: str, root: Path | None = None) -> list[tuple[str, str, bytes]]:
    """(doc_id, file_name, payload) for a Binder intake of one fixture version."""
    base = (root or FIXTURE_ROOT) / version
    return [(doc_id, name, (base / name).read_bytes()) for doc_id, name in FIXTURE_FILES]


def load_manifest(root: Path | None = None) -> dict[str, Any]:
    return json.loads(((root or FIXTURE_ROOT) / "MANIFEST.json").read_text(encoding="utf-8"))


def load_expected(root: Path | None = None) -> dict[str, Any]:
    return json.loads(((root or FIXTURE_ROOT) / "expected.json").read_text(encoding="utf-8"))


def load_version(version: str, root: Path | None = None) -> dict[str, Any]:
    base = (root or FIXTURE_ROOT) / version
    tickets = [
        json.loads(line)
        for line in (base / "tickets.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    windows = json.loads((base / "spend_windows.json").read_text(encoding="utf-8"))["windows"]
    plan = json.loads((base / "plan.json").read_text(encoding="utf-8"))
    edition = (base / "edition.md").read_text(encoding="utf-8")
    return {"tickets": tickets, "windows": windows, "plan": plan, "edition": edition}


def round_half_up(numerator: int, denominator: int) -> int:
    """Integer half-up rounding, so the goldens never depend on float behaviour."""
    if denominator == 0:
        raise ValueError("denominator must not be zero")
    sign = -1 if (numerator < 0) != (denominator < 0) else 1
    numerator, denominator = abs(numerator), abs(denominator)
    return sign * ((numerator * 2 + denominator) // (2 * denominator))


def window_for(tickets: list[dict[str, Any]], windows: list[dict[str, Any]]) -> dict[str, Any]:
    """Match each ticket to its spend window; unmatched tickets stay explicit."""
    matched: dict[str, list[str]] = {window["window_id"]: [] for window in windows}
    unmatched: list[str] = []
    for ticket in tickets:
        opened = date.fromisoformat(ticket["opened_on"])
        hits = [
            window
            for window in windows
            if date.fromisoformat(window["start"]) <= opened <= date.fromisoformat(window["end"])
        ]
        if len(hits) == 1:
            matched[hits[0]["window_id"]].append(ticket["ticket_id"])
        else:
            unmatched.append(ticket["ticket_id"])
    return {"matched": matched, "unmatched": unmatched}


def summarize(version: dict[str, Any]) -> dict[str, Any]:
    """Reproduce ticket counts, matched windows, spend, eCPA and the 75% plan."""
    tickets = version["tickets"]
    windows = version["windows"]
    plan = version["plan"]
    match = window_for(tickets, windows)
    matched_windows = [window for window in windows if match["matched"].get(window["window_id"])]
    matched_ids = {ticket for ids in match["matched"].values() for ticket in ids}
    spend_cents = sum(int(window["spend_cents"]) for window in matched_windows)
    conversions = sum(int(window["conversions"]) for window in matched_windows)
    planned_spend_cents = int(plan["budget_cents"]) * int(plan["spend_share_bp"]) // 10000
    planned_conversions = int(plan["planned_conversions"])
    return {
        "ticket_count": len(tickets),
        "matched_tickets": len(matched_ids),
        "unmatched_tickets": len(match["unmatched"]),
        "tickets_per_window": {
            window["window_id"]: len(match["matched"].get(window["window_id"], []))
            for window in matched_windows
        },
        "resolved": sum(1 for ticket in tickets if ticket["status"] == "resolved"),
        "open": sum(1 for ticket in tickets if ticket["status"] == "open"),
        "matched_windows": [window["window_id"] for window in matched_windows],
        "spend_cents": spend_cents,
        "conversions": conversions,
        "ecpa_cents": round_half_up(spend_cents, conversions),
        "plan": {
            "budget_cents": int(plan["budget_cents"]),
            "planned_spend_cents": planned_spend_cents,
            "planned_conversions": planned_conversions,
            "plan_ecpa_cents": round_half_up(planned_spend_cents, planned_conversions),
            "ceiling_cents": int(plan["ecpa_ceiling_cents"]),
        },
        "attainment_bp": round_half_up(spend_cents * 10000, planned_spend_cents),
    }


def money(cents: int) -> str:
    """Format integer cents as the fixture edition text does."""
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(int(cents)), 100)
    return f"{sign}${whole:,}.{part:02d}"


def edition_figures(summary: dict[str, Any]) -> list[str]:
    """The exact strings the archived edition must carry, for text assertions."""
    per_window = ", ".join(
        f"{window} {count}" for window, count in summary["tickets_per_window"].items()
    )
    plan = summary["plan"]
    return [
        f"Tickets: {summary['ticket_count']}",
        f"Matched to a spend window: {summary['matched_tickets']}",
        f"Outside every window: {summary['unmatched_tickets']}",
        f"Per window: {per_window}",
        f"Resolved {summary['resolved']}, open {summary['open']}",
        f"Total: {money(summary['spend_cents'])} spend, {summary['conversions']} conversions",
        f"eCPA: {money(summary['ecpa_cents'])}",
        f"Plan at 75%: {money(plan['planned_spend_cents'])} spend, "
        f"{plan['planned_conversions']} conversions, "
        f"plan eCPA {money(plan['plan_ecpa_cents'])}",
        f"Ceiling: {money(plan['ceiling_cents'])}",
        f"Spend attainment: {summary['attainment_bp'] / 100:.2f}% of the plan",
    ]
