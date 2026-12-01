"""Cutover gate reports when the window started and when it clears."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.services import maintenance_shadow


@pytest.fixture()
def receipts(tmp_path, monkeypatch):
    root = tmp_path / "shadow"
    root.mkdir()
    monkeypatch.setattr(maintenance_shadow, "receipts_dir", lambda: root)
    return root


def write_day(root: Path, day: str, *, at: str, installation: str = "host-x") -> None:
    (root / f"{day}.jsonl").write_text(
        json.dumps({"at": at, "agrees": 9, "disagreements": [], "installation": installation})
        + "\n",
        encoding="utf-8",
    )


def test_the_window_names_its_start_and_its_clearing_date(receipts):
    write_day(receipts, "2026-12-01", at="2026-12-01T04:00:00+00:00")
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    summary = maintenance_shadow.summarise(days=7, now=now, installation="host-x")
    gate = maintenance_shadow.cutover_ready(summary, nights=7)

    assert summary["first_day"] == "2026-12-01"
    assert gate["window_started"] == "2026-12-01"
    assert gate["eligible_on"] == "2026-12-07"  # the seventh night
    assert gate["ready"] is False


def test_seven_nights_clear_the_gate(receipts):
    start = datetime(2026, 12, 1, 4, 0, tzinfo=UTC)
    for offset in range(7):
        moment = start + timedelta(days=offset)
        write_day(
            receipts,
            moment.date().isoformat(),
            at=moment.isoformat(),
        )

    # "Now" must sit inside the freshness bound: seven clean nights written by a
    # supervisor that has since stopped is not a cutover, it is a quiet outage.
    summary = maintenance_shadow.summarise(
        days=7, now=start + timedelta(days=6, minutes=1), installation="host-x"
    )
    gate = maintenance_shadow.cutover_ready(summary, nights=7)

    assert summary["days"] == 7
    assert gate["ready"] is True, gate["reasons"]
    assert gate["eligible_on"] == "2026-12-07"


def test_a_stale_supervisor_still_blocks(receipts):
    """Seven clean receipts and a dead supervisor must not add up to a cutover."""
    for offset in range(7):
        write_day(
            receipts,
            f"2026-12-0{offset + 1}",
            at=datetime(2026, 12, 1 + offset, 4, 0, tzinfo=UTC).isoformat(),
        )
    later = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

    summary = maintenance_shadow.summarise(days=7, now=later, installation="host-x")
    gate = maintenance_shadow.cutover_ready(summary, nights=7)

    assert summary["stale"] is True
    assert gate["ready"] is False
    assert any("supervisor may be down" in reason for reason in gate["reasons"])


def test_identity_drift_blocks_the_cutover(receipts):
    write_day(receipts, "2026-12-01", at="2026-12-01T04:00:00+00:00", installation="other-host")
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    summary = maintenance_shadow.summarise(days=7, now=now, installation="host-x")
    gate = maintenance_shadow.cutover_ready(summary, nights=7)

    assert summary["identity_drift"] == ["other-host"]
    assert gate["ready"] is False
    assert any("other identity" in reason for reason in gate["reasons"])


def test_no_receipts_means_no_window(receipts):
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    summary = maintenance_shadow.summarise(days=7, now=now, installation="host-x")
    gate = maintenance_shadow.cutover_ready(summary, nights=7)

    assert summary["first_day"] == ""
    assert gate["window_started"] == ""
    assert gate["eligible_on"] == ""
    assert gate["ready"] is False
