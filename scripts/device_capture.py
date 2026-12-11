"""Capture read-only host evidence into a device intake bundle.

Owner: uCore Engineering. Feeds ``device_observe.py``, which turns a bundle into
capability records.

Two invariants hold by construction, not by convention:

* **Redaction happens before disk.** Probe output is redacted in memory and only the
  redacted transcript is written. There is no code path that writes a raw serial to a
  transcript, so no later step can leak one by forgetting.
* **Identifiers are confined to the personal lane.** Serial and hardware UUID go to
  ``identifiers.json`` in the personal lane (``~/Documents/Vault`` by default) and
  nowhere else. The shared lane (``~/Documents/Shared`` by default) and any public
  successor cannot carry them.

Lanes, per the knowledge layering spec: personal is Layer 2, shared is Layer 1.
Both resolve from uCore settings-compatible sources — ``UDOS_VAULT_ROOT`` /
``UDOS_USER_VAULT_ROOT`` and ``UDOS_SHARED_ROOT``, then
``$UDOS_HOME/data/vault_paths.json``, then the documented defaults (see
``scripts/vault_roots.py``). Canon is Layer 0 and is written only by
``device_observe.py`` from redacted evidence.

    python3 scripts/device_capture.py --lane personal
    python3 scripts/device_capture.py --lane shared --timeout 30
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from device_capabilities import redact_text
from vault_roots import personal_vault_root, shared_vault_root, udos_home

SCHEMA = "udos.device.capture/1"
UDOS_HOME = udos_home()


def lane_roots() -> dict[str, Path]:
    """Resolve the capture lanes from settings-compatible vault roots.

    Resolved at call time, not import time, so an environment or persisted
    topology change is honoured without re-importing the module.
    """
    return {
        "personal": personal_vault_root() / "Captures",
        "shared": shared_vault_root() / "device-captures",
    }


#: Backwards-compatible snapshot for importers that read LANES directly.
LANES = lane_roots()

#: Read-only probes. Nothing here mutates the host; nothing here needs root, because a
#: capture that asks for sudo is a capture that never gets run.
DARWIN_PROBES = (
    ("uname", ["uname", "-a"]),
    ("os", ["sw_vers"]),
    ("hardware", ["system_profiler", "SPHardwareDataType"]),
    ("usb", ["system_profiler", "SPUSBDataType"]),
    ("display", ["system_profiler", "SPDisplaysDataType"]),
    ("pci", ["system_profiler", "SPPCIDataType"]),
)
LINUX_PROBES = (
    ("uname", ["uname", "-a"]),
    ("os", ["cat", "/etc/os-release"]),
    ("cpu", ["lscpu"]),
    ("pci", ["lspci", "-nn"]),
    ("usb", ["lsusb"]),
    ("block", ["lsblk", "-o", "NAME,SIZE,TYPE,MODEL,TRAN"]),
)
#: Labels that identify the machine rather than describe the model, used only to fill
#: the personal identifiers file.
SERIAL_LABELS = {
    "serial": re.compile(r"Serial Number \(system\):\s*(\S+)"),
    "hardware_uuid": re.compile(r"Hardware UUID:\s*(\S+)"),
    "serial_fallback": re.compile(r"^\s*Serial:\s*(\S+)", re.MULTILINE),
}


def install_id() -> str:
    """Read the installation identity; empty if the host has never been initialised.

    Never invent an identity: an unnamed host is honest, a guessed one is not.
    """
    path = UDOS_HOME / "data" / "identity.json"
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get("install_id", ""))
    except (OSError, ValueError):
        return ""


def probe_commands() -> tuple[tuple[str, list[str]], ...]:
    system = platform.system()
    if system == "Darwin":
        probes = DARWIN_PROBES
    elif system == "Linux":
        probes = LINUX_PROBES
    else:
        probes = (("uname", ["uname", "-a"]),)
    if shutil.which("sonic"):
        probes = probes + (("sonic_scan", ["sonic", "scan", "--json"]),)
    return probes


def run_probe(command: list[str], timeout: int) -> tuple[str, int]:
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"<probe failed: {error}>", 1
    return completed.stdout + completed.stderr, completed.returncode


def extract_identifiers(raw: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for name, pattern in SERIAL_LABELS.items():
        match = pattern.search(raw)
        if match:
            found[name.replace("_fallback", "")] = match.group(1)
    return found


def intake_id(created: datetime, machine: str) -> str:
    return f"{created.strftime('%Y%m%d-%H%M%S')}-device-capture-{machine[:12]}"


def capture(lane: str, timeout: int, output_dir: Path | None = None) -> dict[str, Any]:
    created = datetime.now(UTC)
    machine = platform.node().split(".")[0] or "host"
    bundle = (output_dir or lane_roots()[lane]) / intake_id(created, machine)

    transcripts: list[dict[str, Any]] = []
    identifiers: dict[str, str] = {}
    redactions: dict[str, int] = {"serial": 0, "uuid": 0, "mac": 0}

    bundle.mkdir(parents=True, exist_ok=True)
    for name, command in probe_commands():
        raw, code = run_probe(command, timeout)
        redacted, counts = redact_text(raw)
        for kind, count in counts.items():
            redactions[kind] = redactions.get(kind, 0) + count
        for kind, value in extract_identifiers(raw).items():
            identifiers.setdefault(kind, value)

        path = bundle / f"{name}.txt"
        path.write_text(redacted, encoding="utf-8")
        transcripts.append({
            "probe": name,
            "command": command,
            "exit": code,
            "bytes": len(redacted),
            "sha256_raw": hashlib.sha256(raw.encode()).hexdigest(),
            "sha256_transcript": hashlib.sha256(redacted.encode()).hexdigest(),
            "redactions": counts,
        })

    manifest = {
        "schema": SCHEMA,
        "intake": bundle.name,
        "created": created.isoformat().replace("+00:00", "Z"),
        "lane": lane,
        "host": {
            "install_id": install_id(),
            "platform": platform.system(),
            "machine": platform.machine(),
            "probe_identity": machine,
        },
        "redaction": {
            "policy": "identifiers are redacted before write; serial and UUID are personal",
            "totals": redactions,
        },
        "probes": transcripts,
    }
    (bundle / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    if lane == "personal" and identifiers:
        (bundle / "identifiers.json").write_text(
            json.dumps(identifiers, indent=2) + "\n", encoding="utf-8"
        )
        bundle.chmod(0o700)
        (bundle / "identifiers.json").chmod(0o600)

    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", choices=sorted(lane_roots()), default="personal")
    parser.add_argument("--timeout", type=int, default=60, help="Per-probe seconds.")
    parser.add_argument("--output-dir", type=Path, help="Override the lane directory.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    manifest = capture(args.lane, args.timeout, args.output_dir)
    if args.json:
        print(json.dumps(manifest, indent=2))
        return 0

    totals = manifest["redaction"]["totals"]
    print(f"intake {manifest['intake']} · lane {manifest['lane']} · host "
          f"{manifest['host']['install_id'] or '(uninitialised)'}")
    for probe in manifest["probes"]:
        state = "ok" if probe["exit"] == 0 else f"exit {probe['exit']}"
        print(f"  {probe['probe']:10s} {probe['bytes']:7d} B  {state}")
    print(f"  redacted: {totals}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
