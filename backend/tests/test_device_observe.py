"""Observation: canon gains a model record, Vault gains the identifiers, rungs only rise."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("device_observe", SCRIPTS / "device_observe.py")
observe_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(observe_mod)

import device_capabilities as cap  # noqa: E402

HARDWARE = (
    "      Model Name: MacBook Air\n"
    "      Model Identifier: Mac14,15\n"
    "      Model Number: <redacted:order>\n"
    "      Chip: Apple M2\n"
    "      Total Number of Cores: 8\n"
    "      Memory: 24 GB\n"
    "      Serial Number (system): <redacted:serial>\n"
)


def make_bundle(root: Path, *, hardware=HARDWARE, lane_identifiers=True) -> Path:
    bundle = root / "20261201-101500-device-capture-host"
    bundle.mkdir(parents=True)
    (bundle / "hardware.txt").write_text(hardware, encoding="utf-8")
    (bundle / "manifest.json").write_text(json.dumps({
        "schema": "udos.device.capture/1",
        "intake": bundle.name,
        "created": "2026-12-01T10:15:00Z",
        "lane": "personal",
        "host": {"install_id": "host-x", "platform": "Darwin", "machine": "arm64"},
        "probes": [],
    }), encoding="utf-8")
    if lane_identifiers:
        (bundle / "identifiers.json").write_text(
            json.dumps({"serial": "SERIAL12345", "hardware_uuid": "UUID"}), encoding="utf-8"
        )
    return bundle


def empty_dataset():
    return {
        "schema": cap.SCHEMA,
        "authoring": {
            "rungs": list(cap.RUNGS),
            "mesh_kinds": list(cap.MESH_KINDS),
            "pin_classes": list(cap.PIN_CLASSES),
            "canon_cites": ["public"],
        },
        "records": [],
    }


def seed_record(**overrides):
    entry = {
        "id": "macbook-air",
        "class": "laptop",
        "vendor": "Apple",
        "model": "MacBook Air (Mac14,15)",
        "mesh": {"kind": "candidate", "why": "seed"},
        "support": {},
        "bindings": [],
        "verification": {"level": "unverified", "evidence": {"kind": "spec"}},
        "caveats": ["class, support and bindings not yet established"],
    }
    entry.update(overrides)
    return entry


def test_an_unknown_model_is_refused_without_create(tmp_path):
    bundle = make_bundle(tmp_path)

    try:
        observe_mod.apply(observe_mod.observe(bundle), empty_dataset(), create=False)
    except SystemExit as exit_error:
        assert "pass --create" in str(exit_error)
    else:  # pragma: no cover
        raise AssertionError("an unknown model must not be invented silently")


def test_create_adds_an_owned_observed_record(tmp_path):
    bundle = make_bundle(tmp_path)
    dataset = empty_dataset()

    identity = observe_mod.apply(observe_mod.observe(bundle), dataset, create=True)

    entry = dataset["records"][0]
    assert identity == "macbook-air"
    assert entry["model"] == "MacBook Air (Mac14,15)"
    assert entry["vendor"] == "Apple"
    assert entry["class"] == "laptop"
    assert entry["mesh"]["kind"] == "owned"
    assert entry["verification"]["level"] == "observed"
    assert entry["verification"]["evidence"]["host"] == "host-x"
    assert entry["support"] == {"cpu": "Apple M2", "ram_gb": 24, "cores": 8}


def test_the_bundle_name_becomes_the_evidence(tmp_path):
    bundle = make_bundle(tmp_path)
    dataset = empty_dataset()

    observe_mod.apply(observe_mod.observe(bundle), dataset, create=True)

    assert dataset["records"][0]["verification"]["evidence"]["capture"] == bundle.name


def test_an_existing_candidate_is_promoted_not_duplicated(tmp_path):
    bundle = make_bundle(tmp_path)
    dataset = empty_dataset()
    dataset["records"].append(seed_record())

    observe_mod.apply(observe_mod.observe(bundle), dataset, create=True)

    assert len(dataset["records"]) == 1
    entry = dataset["records"][0]
    assert entry["verification"]["level"] == "observed"
    assert entry["mesh"]["kind"] == "owned"
    assert not any("not yet established" in caveat for caveat in entry["caveats"])


def test_observation_never_demotes_a_verified_record(tmp_path):
    bundle = make_bundle(tmp_path)
    dataset = empty_dataset()
    dataset["records"].append(seed_record(
        mesh={"kind": "owned", "why": "verified earlier"},
        support={"profile": "workstation"},
        verification={"level": "verified", "evidence": {"kind": "verified"}},
    ))

    observe_mod.apply(observe_mod.observe(bundle), dataset, create=True)

    entry = dataset["records"][0]
    assert entry["verification"]["level"] == "verified"
    assert entry["support"]["profile"] == "workstation"
    assert entry["support"]["ram_gb"] == 24


def test_identifiers_go_to_the_personal_lane_only(tmp_path, monkeypatch):
    bundle = make_bundle(tmp_path)
    monkeypatch.setattr(observe_mod, "PERSONAL_ROOT", tmp_path / "vault-memory")
    dataset = empty_dataset()
    identity = observe_mod.apply(observe_mod.observe(bundle), dataset, create=True)

    path = observe_mod.write_personal(bundle, identity, dataset)

    assert path is not None and path.stat().st_mode & 0o777 == 0o600
    overlay = json.loads(path.read_text(encoding="utf-8"))
    assert overlay["identifiers"]["serial"] == "SERIAL12345"
    assert overlay["mesh"] == "owned"
    assert "SERIAL12345" not in json.dumps(dataset)
    assert cap.validate(dataset) == []


def test_no_identifiers_file_means_no_overlay(tmp_path, monkeypatch):
    bundle = make_bundle(tmp_path, lane_identifiers=False)
    monkeypatch.setattr(observe_mod, "PERSONAL_ROOT", tmp_path / "memory")
    dataset = empty_dataset()
    identity = observe_mod.apply(observe_mod.observe(bundle), dataset, create=True)

    assert observe_mod.write_personal(bundle, identity, dataset) is None


def test_a_bundle_without_hardware_is_refused(tmp_path):
    bundle = make_bundle(tmp_path, hardware="Hardware:\n\n    Hardware Overview:\n\n")

    try:
        observe_mod.observe(bundle)
    except SystemExit as exit_error:
        assert "cannot observe" in str(exit_error)
    else:  # pragma: no cover
        raise AssertionError("an empty transcript must not produce a record")


def test_the_newest_bundle_is_chosen(tmp_path):
    make_bundle(tmp_path)
    newer = tmp_path / "20261202-090000-device-capture-host"
    newer.mkdir()

    assert observe_mod.newest_bundle(tmp_path) == newer

