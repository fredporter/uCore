"""Capability dataset rules: the ladder, the mesh, the no-identifiers invariant,
and the N01 §3.6 write-target guard (installed canon is never written)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "scripts" / "device_capabilities.py"
spec = importlib.util.spec_from_file_location("device_capabilities", MODULE)
cap = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(cap)


def dataset(**overrides):
    base = {
        "schema": cap.SCHEMA,
        "authoring": {
            "rungs": list(cap.RUNGS),
            "mesh_kinds": list(cap.MESH_KINDS),
            "pin_classes": list(cap.PIN_CLASSES),
            "canon_cites": ["public"],
        },
        "records": [],
    }
    base.update(overrides)
    return base


def record(**overrides):
    base = {
        "id": "example",
        "class": "laptop",
        "vendor": "Example",
        "model": "Example 1",
        "mesh": {"kind": "candidate", "why": "seed"},
        "support": {},
        "bindings": [],
        "verification": {"level": "unverified", "evidence": {"kind": "spec"}},
    }
    base.update(overrides)
    return base


def test_a_clean_dataset_has_no_problems():
    assert cap.validate(dataset(records=[record()])) == []


def test_a_spec_sourced_record_cannot_claim_a_higher_rung():
    """A datasheet is not an observation: nobody has held the device."""
    entry = record(verification={"level": "observed", "evidence": {"kind": "spec"}})

    problems = cap.validate(dataset(records=[entry]))

    assert any("cannot sit at 'observed'" in problem for problem in problems)


def test_an_observed_record_needs_observed_evidence():
    entry = record(verification={"level": "observed", "evidence": {"kind": "observed"}})

    assert cap.validate(dataset(records=[entry])) == []


def test_duplicate_ids_are_rejected():
    problems = cap.validate(dataset(records=[record(), record()]))

    assert any("duplicate id" in problem for problem in problems)


def test_unknown_mesh_kind_is_rejected():
    problems = cap.validate(dataset(records=[record(mesh={"kind": "borrowed"})]))

    assert any("mesh.kind" in problem for problem in problems)


def test_bindings_need_an_artifact_and_a_valid_pin():
    entry = record(bindings=[{"pin": "public"}, {"artifact": "ventoy-1.1.18", "pin": "pirate"}])

    problems = cap.validate(dataset(records=[entry]))

    assert any("binding without an artifact" in problem for problem in problems)
    assert any("binding pin 'pirate'" in problem for problem in problems)


def test_canon_cites_public_pins_only():
    entry = dataset()
    entry["authoring"]["canon_cites"] = ["public", "personal"]

    problems = cap.validate(entry)

    assert any("canon may not cite shared or personal" in problem for problem in problems)


def test_a_serial_in_the_dataset_is_a_leak():
    entry = record(support={"serial": "GK2VRFKHKH", "ram_gb": 24})

    problems = cap.validate(dataset(records=[entry]))

    assert any("looks like a serial identifier" in problem for problem in problems)


def test_a_mac_address_in_the_dataset_is_a_leak():
    entry = record(support={"nic": "3C:22:FB:1A:2B:3C"})

    problems = cap.validate(dataset(records=[entry]))

    assert any("looks like a mac identifier" in problem for problem in problems)


def test_model_names_are_not_mistaken_for_identifiers():
    """The leak detector must not fire on ordinary descriptive values."""
    entry = record(support={"cpu": "Apple M2", "ram_gb": 24, "gpu": "RADEONRX6800XT"})

    assert cap.validate(dataset(records=[entry])) == []


def test_redaction_replaces_the_serial_and_keeps_the_model():
    transcript = (
        "      Model Name: MacBook Air\n"
        "      Model Number: Z18T000UTX/A\n"
        "      Serial Number (system): GK2VRFKHKH\n"
        "      Hardware UUID: E87F6705-AB54-59B4-A51A-EACF10CC213C\n"
    )

    redacted, counts = cap.redact_text(transcript)

    assert "GK2VRFKHKH" not in redacted
    assert "E87F6705" not in redacted
    assert "Z18T000UTX" not in redacted
    assert "MacBook Air" in redacted
    assert counts == {"serial": 1, "order": 1, "uuid": 1}


def test_redaction_catches_identifier_shaped_values_without_labels():
    redacted, counts = cap.redact_text("ifconfig: ether 3c:22:fb:1a:2b:3c\n")

    assert "3c:22:fb:1a:2b:3c" not in redacted
    assert counts == {"mac": 1}


def test_the_shipped_dataset_is_valid():
    root = Path("~/Code/global-knowledge/datasets/device-capabilities.json").expanduser()
    if not root.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")

    problems = cap.validate(json.loads(root.read_text(encoding="utf-8")))

    assert problems == []


# --- N01 §3.6: the installed canon is never a write target -----------------


def test_default_dataset_is_the_wizard_authoring_clone():
    """The writable default stays the authoring clone, not installed canon."""
    assert cap.DEFAULT_DATASET == Path.home() / "Code" / "global-knowledge" / "datasets" / "device-capabilities.json"


def test_save_refuses_the_installed_canon_root(tmp_path, monkeypatch):
    """Writes into <public>/global-knowledge are refused before touching disk."""
    import pytest

    public = tmp_path / "Public"
    monkeypatch.setenv("UDOS_PUBLIC_ROOT", str(public))
    canon_target = public / "global-knowledge" / "datasets" / "device-capabilities.json"

    with pytest.raises(ValueError, match="installed canon"):
        cap.save(dataset(records=[record()]), canon_target)

    assert not canon_target.exists()


def test_save_still_writes_outside_the_installed_canon(tmp_path, monkeypatch):
    """The authoring clone path (and any non-canon path) remains writable."""
    monkeypatch.setenv("UDOS_PUBLIC_ROOT", str(tmp_path / "Public"))
    target = tmp_path / "authoring" / "device-capabilities.json"
    target.parent.mkdir(parents=True)

    written = cap.save(dataset(records=[record()]), target)

    assert written == target
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == cap.SCHEMA
