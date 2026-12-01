"""Device research: gap reporting that names what is missing without inventing it."""
from __future__ import annotations

from app.services import device_research


def record(**overrides):
    base = {
        "id": "thinkpad-t480",
        "class": "laptop",
        "vendor": "Lenovo",
        "model": "ThinkPad T480",
        "mesh": {"kind": "candidate", "why": "seed"},
        "support": {},
        "bindings": [],
        "procedure": "",
        "provisioning": {"flash_eligible": False},
        "verification": {"level": "unverified", "evidence": {"kind": "spec"}},
    }
    base.update(overrides)
    return base


def dataset(*records):
    return {"schema": "udos.device.capabilities/1", "records": list(records)}


CATALOGUE = {"node-22.23.1-darwin-arm64": {"edition": "node-22.23.1", "title": "node"}}


def test_a_seed_record_reports_every_gap():
    assert device_research.gaps(record()) == [
        "no_support", "no_bindings", "no_procedure", "spec_sourced",
    ]


def test_a_fully_documented_record_reports_no_gaps():
    complete = record(
        support={"cpu": "i5"},
        bindings=[{"artifact": "node-22.23.1-darwin-arm64"}],
        procedure="tech/devices/thinkpad-t480.md",
        verification={"level": "verified", "evidence": {"kind": "verified"}},
    )

    assert device_research.gaps(complete) == []


def test_an_observed_record_is_not_spec_sourced():
    observed = record(verification={"level": "observed", "evidence": {"kind": "observed"}})

    assert "spec_sourced" not in device_research.gaps(observed)


def test_a_declared_revival_target_is_flagged_until_qualified():
    """Claiming a machine is flashable and then not qualifying it is the gap."""
    pending = record(
        provisioning={"flash_eligible": True},
        verification={"level": "observed", "evidence": {"kind": "observed"}},
    )
    qualified = record(
        provisioning={"flash_eligible": True},
        verification={"level": "qualified", "evidence": {"kind": "qualified"}},
    )

    assert "revival_unqualified" in device_research.gaps(pending)
    assert "revival_unqualified" not in device_research.gaps(qualified)


def test_coverage_is_reported_as_a_fraction_of_the_corpus():
    report = device_research.report(
        dataset(
            record(id="a"),
            record(id="b", support={"cpu": "i5"}),
        ),
        index=CATALOGUE,
    )

    assert report["coverage"]["support"] == 0.5
    assert report["coverage"]["bindings"] == 0.0
    assert report["coverage"]["procedure"] == 0.0


def test_rungs_are_counted():
    report = device_research.report(
        dataset(
            record(id="a"),
            record(id="b", verification={"level": "observed", "evidence": {"kind": "observed"}}),
        ),
        index=CATALOGUE,
    )

    assert report["rungs"] == {"observed": 1, "unverified": 1}


def test_next_actions_rank_the_thinnest_records_first():
    report = device_research.report(
        dataset(
            record(id="rich", support={"cpu": "i5"}, bindings=[{"artifact": "node-22.23.1-darwin-arm64"}],
                   procedure="tech/devices/rich.md",
                   verification={"level": "verified", "evidence": {"kind": "verified"}}),
            record(id="thin"),
        ),
        index=CATALOGUE,
    )

    assert report["next"][0]["record"] == "thin"
    assert len(report["next"]) == 1


def test_a_binding_that_leaves_the_catalogue_is_reported_as_dangling():
    report = device_research.report(
        dataset(record(id="a", bindings=[{"artifact": "gone-darwin-arm64"}])),
        index=CATALOGUE,
    )

    assert report["dangling_bindings"]
    assert "gone-darwin-arm64" in report["dangling_bindings"][0]


def test_focus_reports_one_record_checklist():
    report = device_research.report(
        dataset(record(id="a", support={"cpu": "i5"})), index=CATALOGUE, record="a"
    )

    assert report["success"] is True
    assert report["record"] == "a"
    assert "no procedure: nothing tells anyone what to do with it" in report["gaps"]


def test_focus_on_an_unknown_record_is_an_error_not_an_empty_report():
    report = device_research.report(dataset(), index=CATALOGUE, record="nope")

    assert report["success"] is False
    assert "nope" in report["error"]


def test_a_declared_device_is_flagged_as_never_observed():
    declared = record(verification={"level": "unverified", "evidence": {"kind": "declared"}})

    found = device_research.gaps(declared)

    assert "declared_only" in found
    assert "spec_sourced" not in found


def test_a_procedure_without_a_reproduced_profile_is_not_qualified():
    """A generated procedure is a start, not a qualification: say so."""
    documented = record(procedure="tech/devices/thinkpad-t480.md")

    found = device_research.gaps(documented)

    assert "procedure_unqualified" in found
    assert "no_procedure" not in found


def test_a_qualified_procedure_clears_the_gap():
    done = record(
        procedure="tech/devices/thinkpad-t480.md",
        verification={"level": "verified", "evidence": {"kind": "verified"}},
    )

    assert "procedure_unqualified" not in device_research.gaps(done)


def test_the_shipped_dataset_reports_a_real_corpus():
    root = device_research.DEFAULT_DATASET
    if not root.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")

    report = device_research.report()

    assert report["records"] >= 17
    assert report["dangling_bindings"] == []
    # Every record has a generated procedure document; at least one is now qualified
    # (macbook-air, on a 21/21 offline drill) while the rest still are not.
    assert report["coverage"]["procedure"] == 1.0
    assert 0.0 < report["coverage"]["procedure_qualified"] < 1.0
    assert report["gaps"]["procedure_unqualified"] == report["records"] - 1

