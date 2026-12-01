"""Verification rungs: money where the mouth is, or no rung."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("device_verify", SCRIPTS / "device_verify.py")
verify_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(verify_mod)

import device_capabilities as cap  # noqa: E402


def record(**overrides):
    base = {
        "id": "macbook-air",
        "class": "laptop",
        "vendor": "Apple",
        "model": "MacBook Air (Mac14,15)",
        "mesh": {"kind": "owned", "why": "captured"},
        "support": {},
        "bindings": [],
        "verification": {"level": "observed", "evidence": {"kind": "observed"}},
        "caveats": ["observed once; verified needs a reproduced profile on this class"],
    }
    base.update(overrides)
    return base


def dataset(*records):
    return {"schema": cap.SCHEMA, "records": list(records)}


def evidence(tmp_path: Path) -> Path:
    path = tmp_path / "drill.json"
    path.write_text('{"restored": 21}', encoding="utf-8")
    return path


def test_an_observed_record_can_be_verified_with_evidence(tmp_path):
    data = dataset(record())

    entry = verify_mod.verify(data, "macbook-air", evidence(tmp_path), "21/21 offline")

    assert entry["verification"]["level"] == "verified"
    assert entry["verification"]["evidence"]["kind"] == "verified"
    assert entry["verification"]["evidence"]["note"] == "21/21 offline"


def test_a_verified_record_loses_the_stale_caveat(tmp_path):
    data = dataset(record())

    entry = verify_mod.verify(data, "macbook-air", evidence(tmp_path), "done")

    assert not any("no profile has been reproduced" in c for c in entry["caveats"])


def test_an_unverified_record_cannot_skip_a_rung(tmp_path):
    data = dataset(record(
        verification={"level": "unverified", "evidence": {"kind": "spec"}}
    ))

    try:
        verify_mod.verify(data, "macbook-air", evidence(tmp_path), "done")
    except SystemExit as error:
        assert "capture it to observed" in str(error)
    else:  # pragma: no cover
        raise AssertionError("a datasheet must not become a verification")


def test_verification_never_demotes(tmp_path):
    data = dataset(record(
        verification={"level": "qualified", "evidence": {"kind": "qualified"}}
    ))

    try:
        verify_mod.verify(data, "macbook-air", evidence(tmp_path), "done")
    except SystemExit as error:
        assert "never demotes" in str(error)
    else:  # pragma: no cover
        raise AssertionError("a qualified record must not fall back")


def test_a_missing_evidence_file_is_refused(tmp_path):
    data = dataset(record())

    try:
        verify_mod.verify(data, "macbook-air", tmp_path / "absent.json", "done")
    except SystemExit as error:
        assert "does not exist" in str(error)
    else:  # pragma: no cover
        raise AssertionError("verification without evidence is an assertion")


def test_an_unknown_record_is_refused(tmp_path):
    data = dataset(record())

    try:
        verify_mod.verify(data, "ghost", evidence(tmp_path), "done")
    except SystemExit as error:
        assert "ghost" in str(error)
    else:  # pragma: no cover
        raise AssertionError("verifying nothing must fail")


def test_the_verified_dataset_still_validates(tmp_path):
    data = dataset(record())

    verify_mod.verify(data, "macbook-air", evidence(tmp_path), "done")

    assert cap.validate(data) == []
