"""Capture bundles: redaction before write, and identifiers confined to the personal lane."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("device_capture", SCRIPTS / "device_capture.py")
capture_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(capture_mod)

SERIAL = "GK2VRFKHKH"
UUID = "E87F6705-AB54-59B4-A51A-EACF10CC213C"
HARDWARE = (
    "      Model Name: MacBook Air\n"
    "      Model Identifier: Mac14,15\n"
    "      Model Number: Z18T000UTX/A\n"
    "      Chip: Apple M2\n"
    "      Total Number of Cores: 8\n"
    "      Memory: 24 GB\n"
    f"      Serial Number (system): {SERIAL}\n"
    f"      Hardware UUID: {UUID}\n"
)


def fake_probes(monkeypatch, text=HARDWARE):
    monkeypatch.setattr(capture_mod, "probe_commands", lambda: (("hardware", ["fake"]),))
    monkeypatch.setattr(capture_mod, "run_probe", lambda command, timeout: (text, 0))


def bundle_files(bundle: Path) -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in bundle.iterdir()}


def test_no_identifier_reaches_a_transcript(tmp_path, monkeypatch):
    fake_probes(monkeypatch)

    manifest = capture_mod.capture("personal", 5, tmp_path)
    bundle = tmp_path / manifest["intake"]
    files = bundle_files(bundle)

    written = "".join(name != "identifiers.json" and text or "" for name, text in files.items())
    assert SERIAL not in written
    assert UUID.split("-")[0] not in written
    assert "Z18T000UTX" not in written
    assert "MacBook Air" in files["hardware.txt"]


def test_the_personal_lane_keeps_identifiers_in_one_file(tmp_path, monkeypatch):
    fake_probes(monkeypatch)

    manifest = capture_mod.capture("personal", 5, tmp_path)
    bundle = tmp_path / manifest["intake"]

    identifiers = json.loads((bundle / "identifiers.json").read_text(encoding="utf-8"))
    assert identifiers["serial"] == SERIAL
    assert (bundle / "identifiers.json").stat().st_mode & 0o777 == 0o600
    assert bundle.stat().st_mode & 0o777 == 0o700


def test_the_shared_lane_never_writes_identifiers(tmp_path, monkeypatch):
    """Layer 1 is shared by definition, so it gets no identifiers file at all."""
    fake_probes(monkeypatch)

    manifest = capture_mod.capture("shared", 5, tmp_path)
    bundle = tmp_path / manifest["intake"]

    assert not (bundle / "identifiers.json").exists()
    assert SERIAL not in bundle_files(bundle)["manifest.json"]


def test_the_manifest_records_provenance_and_redaction_counts(tmp_path, monkeypatch):
    fake_probes(monkeypatch)

    manifest = capture_mod.capture("personal", 5, tmp_path)

    assert manifest["schema"] == "udos.device.capture/1"
    assert manifest["redaction"]["totals"]["serial"] == 1
    assert manifest["probes"][0]["sha256_raw"] != manifest["probes"][0]["sha256_transcript"]
    # A host identity may legitimately be empty (never initialised); what it must never be
    # is invented. CI runners are uninitialised, this laptop is not — the contract is the
    # type and the honesty, both covered by the identity tests.
    assert isinstance(manifest["host"]["install_id"], str)
    assert (tmp_path / manifest["intake"] / "manifest.json").is_file()


def test_a_failed_probe_is_recorded_rather_than_aborting(tmp_path, monkeypatch):
    monkeypatch.setattr(capture_mod, "probe_commands", lambda: (("missing", ["nope"]),))
    monkeypatch.setattr(capture_mod, "run_probe", lambda command, timeout: ("<probe failed>", 1))

    manifest = capture_mod.capture("personal", 5, tmp_path)

    assert manifest["probes"][0]["exit"] == 1


def test_an_uninitialised_identity_stays_empty(tmp_path, monkeypatch):
    """Never invent an identity: an unnamed host is honest, a guessed one is not."""
    monkeypatch.setattr(capture_mod, "UDOS_HOME", tmp_path)
    fake_probes(monkeypatch)

    manifest = capture_mod.capture("personal", 5, tmp_path / "out")

    assert manifest["host"]["install_id"] == ""


def test_identity_is_read_from_the_state_file(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "identity.json").write_text(
        json.dumps({"install_id": "host-x"}), encoding="utf-8"
    )
    monkeypatch.setattr(capture_mod, "UDOS_HOME", tmp_path)

    assert capture_mod.install_id() == "host-x"


def test_capture_is_read_only(monkeypatch, tmp_path):
    """No probe may mutate the host: every command is a query."""
    commands = [command for _, command in capture_mod.probe_commands()]
    assert commands
    for command in commands:
        assert not {"dd", "mkfs", "flash", "rm", "shutdown", "reboot"} & set(command)
        assert os.path.basename(command[0]) != "sudo"
