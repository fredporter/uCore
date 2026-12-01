"""Curation: archive without destroying, declare without pretending to know."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("device_curate", SCRIPTS / "device_curate.py")
curate_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(curate_mod)

import device_capabilities as cap  # noqa: E402


def seeded(tmp_path, monkeypatch, ids=("keep", "drop")):
    monkeypatch.setattr(curate_mod, "ARCHIVE", tmp_path / "archive.json")
    monkeypatch.setattr(curate_mod, "RECEIPTS", tmp_path / "receipts")
    return {
        "schema": cap.SCHEMA,
        "records": [
            {
                "id": rid, "class": "laptop", "vendor": "V", "model": rid,
                "mesh": {"kind": "candidate", "why": "seed"},
                "support": {}, "bindings": [], "procedure": "",
                "verification": {"level": "unverified", "evidence": {"kind": "spec"}},
            }
            for rid in ids
        ],
    }


def test_archiving_removes_from_the_working_set_only(tmp_path, monkeypatch):
    dataset = seeded(tmp_path, monkeypatch)

    result = curate_mod.archive(dataset, ["drop"], "outside the working set")

    assert result["archived"] == ["drop"]
    assert [record["id"] for record in dataset["records"]] == ["keep"]
    store = json.loads((tmp_path / "archive.json").read_text(encoding="utf-8"))
    assert store["archived"][0]["record"]["id"] == "drop"
    assert store["archived"][0]["reason"] == "outside the working set"


def test_archived_records_are_kept_whole(tmp_path, monkeypatch):
    """Nothing is destroyed: the full record survives in the archive."""
    dataset = seeded(tmp_path, monkeypatch)

    curate_mod.archive(dataset, ["drop"], "reason")

    store = json.loads((tmp_path / "archive.json").read_text(encoding="utf-8"))
    kept = store["archived"][0]["record"]
    assert kept["verification"]["level"] == "unverified"
    assert kept["model"] == "drop"


def test_archiving_twice_appends_and_never_duplicates_the_kept_set(tmp_path, monkeypatch):
    dataset = seeded(tmp_path, monkeypatch, ids=("a", "b", "c"))

    curate_mod.archive(dataset, ["a"], "first")
    curate_mod.archive(dataset, ["b"], "second")

    store = json.loads((tmp_path / "archive.json").read_text(encoding="utf-8"))
    assert [item["record"]["id"] for item in store["archived"]] == ["a", "b"]
    assert [record["id"] for record in dataset["records"]] == ["c"]


def test_archiving_an_unknown_id_refuses_the_whole_operation(tmp_path, monkeypatch):
    dataset = seeded(tmp_path, monkeypatch)

    try:
        curate_mod.archive(dataset, ["drop", "ghost"], "reason")
    except SystemExit as error:
        assert "ghost" in str(error)
    else:  # pragma: no cover
        raise AssertionError("an unknown id must not half-apply an archive")

    assert [record["id"] for record in dataset["records"]] == ["keep", "drop"]


def test_a_declaration_lands_unverified_with_declared_evidence(tmp_path, monkeypatch):
    dataset = seeded(tmp_path, monkeypatch, ids=())

    added = curate_mod.declare(dataset, [{
        "id": "ipad",
        "class": "tablet",
        "vendor": "Apple",
        "model": "iPad",
        "profile_fit": ["browser-client"],
    }])

    entry = dataset["records"][0]
    assert added == ["ipad"]
    assert entry["verification"]["level"] == "unverified"
    assert entry["verification"]["evidence"]["kind"] == "declared"
    assert entry["mesh"]["kind"] == "candidate"
    assert entry["provisioning"]["profile_fit"] == ["browser-client"]
    assert cap.validate(dataset) == []


def test_declaring_an_existing_device_is_a_no_op(tmp_path, monkeypatch):
    dataset = seeded(tmp_path, monkeypatch, ids=("ipad",))

    added = curate_mod.declare(dataset, [{"id": "ipad", "class": "tablet", "model": "iPad"}])

    assert added == []
    assert len(dataset["records"]) == 1


def test_declarations_are_sorted_for_a_stable_diff(tmp_path, monkeypatch):
    dataset = seeded(tmp_path, monkeypatch, ids=())

    curate_mod.declare(dataset, [
        {"id": "zeta", "class": "tablet", "model": "Z"},
        {"id": "alpha", "class": "tablet", "model": "A"},
    ])

    assert [record["id"] for record in dataset["records"]] == ["alpha", "zeta"]


def test_a_declaration_cannot_claim_a_higher_rung(tmp_path, monkeypatch):
    """A declaration is not evidence, so it may not buy a rung."""
    dataset = seeded(tmp_path, monkeypatch, ids=())
    curate_mod.declare(dataset, [{"id": "x", "class": "tablet", "model": "X"}])
    dataset["records"][0]["verification"]["level"] = "observed"

    problems = cap.validate(dataset)

    assert any("a declaration is not evidence" in problem for problem in problems)


def test_the_receipt_records_what_happened(tmp_path, monkeypatch):
    payload = {"archive": {"archived": ["drop"]}}

    path = curate_mod.receipt("device-curate", payload)

    assert path.is_file()
    assert json.loads(path.read_text(encoding="utf-8"))["archive"]["archived"] == ["drop"]
