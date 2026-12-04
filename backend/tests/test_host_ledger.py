"""Ownership resolves to exactly one host per job-day.

The card's acceptance test: two hosts cannot both admit the same job-day. The
ledger is what stops a laptop replaying the drone's night after a wake, so this
suite is the evidence, not an illustration.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.services import host_ledger

DAY = "2026-12-01"
LAPTOP = "macbook.local-arm64-af6f24a3#laptop"
DRONE = "macbook.local-arm64-af6f24a3#drone"


@pytest.fixture
def ledger(tmp_path):
    return host_ledger.HostLedger(tmp_path / "ownership.db")


def test_two_hosts_cannot_both_admit_the_same_job_day(ledger):
    first = ledger.admit("backup", DAY, host=DRONE, installation="macbook.local-arm64-af6f24a3")
    second = ledger.admit("backup", DAY, host=LAPTOP, installation="macbook.local-arm64-af6f24a3")

    assert first.admitted is True
    assert second.admitted is False, "a laptop cannot replay the drone's night"
    assert second.owner == DRONE
    assert second.held_elsewhere is True
    assert ledger.claims(DAY) == {"backup": DRONE}


def test_same_host_again_re_attaches_instead_of_duplicating(ledger):
    ledger.admit("backup", DAY, host=DRONE)
    again = ledger.admit("backup", DAY, host=DRONE)

    assert again.admitted is False, "the row already existed; nothing was inserted"
    assert again.owner == DRONE, "the owner is itself, so a retry re-attaches"
    assert ledger.claims(DAY) == {"backup": DRONE}


def test_the_same_host_cannot_admit_twice_even_from_a_second_process(tmp_path):
    """Two ledger objects over one file are two dispatchers, not one."""
    first = host_ledger.HostLedger(tmp_path / "ownership.db")
    second = host_ledger.HostLedger(tmp_path / "ownership.db")

    assert first.admit("backup", DAY, host=DRONE).admitted is True
    assert second.admit("backup", DAY, host=LAPTOP).admitted is False


def test_a_different_day_is_a_different_claim(ledger):
    assert ledger.admit("backup", DAY, host=DRONE).admitted is True
    tomorrow = ledger.admit("backup", "2026-12-02", host=LAPTOP)

    assert tomorrow.admitted is True, "the drone owning the 1st says nothing about the 2nd"
    assert tomorrow.day_key == "backup:2026-12-02"
    assert ledger.claims("2026-12-02") == {"backup": LAPTOP}


def test_two_jobs_on_one_day_are_independent(ledger):
    ledger.admit("backup", DAY, host=DRONE)
    dedupe = ledger.admit("flow_dedupe", DAY, host=LAPTOP)

    assert dedupe.admitted is True
    assert dedupe.day_key == "flow_dedupe:2026-12-01"
    assert ledger.claims(DAY) == {"backup": DRONE, "flow_dedupe": LAPTOP}


def test_the_claim_names_the_host_in_its_receipt_label(ledger):
    claim = ledger.admit("backup", DAY, host=DRONE, installation="install-a")

    assert claim.owner_key == f"install-a:{DRONE}:backup:{DAY}"
    assert claim.day_key == f"backup:{DAY}"


def test_an_unnamed_host_admits_nothing(ledger):
    """An unresolvable owner is better than an invented one."""
    claim = ledger.admit("backup", DAY, host="", installation="install-a")

    assert claim.admitted is False
    assert claim.owner == ""
    assert claim.held_elsewhere is False
    assert ledger.claims(DAY) == {}


def test_release_only_works_for_the_owner(ledger):
    ledger.admit("backup", DAY, host=DRONE)

    assert ledger.release("backup", DAY, host=LAPTOP) is False
    assert ledger.claims(DAY) == {"backup": DRONE}
    assert ledger.release("backup", DAY, host=DRONE) is True
    assert ledger.claims(DAY) == {}


def test_the_claim_time_is_recorded_so_age_is_answerable(ledger):
    moment = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    claim = ledger.admit("backup", DAY, host=DRONE, now=moment)

    assert claim.since == moment.isoformat()
    assert claim.as_dict()["since"] == moment.isoformat()


def test_the_ledger_is_a_database_constraint_not_a_convention(tmp_path):
    """The primary key is the proof: one row per job-day, whatever the caller does."""
    ledger = host_ledger.HostLedger(tmp_path / "ownership.db")
    for host in ("a#laptop", "b#drone", "c#laptop", "d#drone"):
        ledger.admit("backup", DAY, host=host)

    assert ledger.claims(DAY) == {"backup": "a#laptop"}
