"""Derive capability records from a capture bundle.

Owner: uCore Engineering. Consumes a bundle from ``device_capture.py`` and writes:

* **canon** — ``~/Code/global-knowledge/datasets/device-capabilities.json``: the model
  record, raised to the ``observed`` rung with the capture named as evidence. Redacted
  evidence only, so no identifier can arrive here.
* **personal** — ``<personal vault>/Memory/devices/<id>.json``: ownership and
  identifiers. This is where the serial lives, because it identifies *this* machine
  and canon describes models. The personal vault resolves from settings-compatible
  sources (``UDOS_VAULT_ROOT`` / ``UDOS_USER_VAULT_ROOT``, then
  ``$UDOS_HOME/data/vault_paths.json``, then ``~/Documents/Vault`` — see
  ``scripts/vault_roots.py``); the canon dataset keeps its source-repo default
  because it is the Wizard-authored catalogue, not the read-only installed
  canon under the public root.

Rung movement is monotonic: observation never demotes a verified record, and a model
seen on a real host stops being a library candidate.

    python3 scripts/device_observe.py                  # newest personal capture
    python3 scripts/device_observe.py --bundle <dir> --create
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import device_capabilities as capabilities
from vault_roots import personal_vault_root


def captures_root() -> Path:
    """Where personal capture bundles land (settings-resolved personal vault)."""
    return personal_vault_root() / "Captures"


def personal_root() -> Path:
    """Where personal device overlays live; identifiers are confined here."""
    return personal_vault_root() / "Memory" / "devices"


#: Backwards-compatible snapshots for importers that read these directly.
#: ``write_personal``/``newest_bundle`` resolve at call time (via the helpers
#: above) unless a caller has monkeypatched the module attribute.
CAPTURES = captures_root()
PERSONAL_ROOT = personal_root()

RUNG_ORDER = {rung: index for index, rung in enumerate(capabilities.RUNGS)}

MODEL_NAME = re.compile(r"Model Name:\s*(.+)")
MODEL_IDENTIFIER = re.compile(r"Model Identifier:\s*(\S+)")
CHIP = re.compile(r"Chip:\s*(.+)")
MEMORY = re.compile(r"Memory:\s*(\d+)\s*GB")
CORES = re.compile(r"Total Number of Cores:\s*(\d+)")


def newest_bundle(root: Path | None = None) -> Path:
    # A monkeypatched CAPTURES (tests) wins over re-resolution; otherwise the
    # root is resolved at call time so env/persisted changes are honoured.
    search_root = root if root is not None else (
        CAPTURES if CAPTURES != captures_root() else captures_root()
    )
    bundles = sorted(search_root.glob("*-device-capture-*"))
    if not bundles:
        raise SystemExit(f"no capture bundle under {search_root}")
    return bundles[-1]


def read(bundle: Path, name: str) -> str:
    path = bundle / f"{name}.txt"
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def observe(bundle: Path) -> dict[str, Any]:
    """Extract what the transcripts actually show. Absent facts stay absent."""
    hardware = read(bundle, "hardware")
    model_name = MODEL_NAME.search(hardware)
    identifier = MODEL_IDENTIFIER.search(hardware)
    if not model_name:
        raise SystemExit(f"{bundle}: no 'Model Name' in hardware transcript; cannot observe")

    label = model_name.group(1).strip()
    model = f"{label} ({identifier.group(1)})" if identifier else label
    support: dict[str, Any] = {}
    if chip := CHIP.search(hardware):
        support["cpu"] = chip.group(1).strip()
    if memory := MEMORY.search(hardware):
        support["ram_gb"] = int(memory.group(1))
    if cores := CORES.search(hardware):
        support["cores"] = int(cores.group(1))

    return {
        "model": model,
        "class": "laptop" if "book" in label.casefold() else "desktop",
        "support": support,
        "platform": platform_of(manifest_host(bundle)),
        "manifest": json.loads((bundle / "manifest.json").read_text(encoding="utf-8")),
    }


def manifest_host(bundle: Path) -> dict[str, Any]:
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    return manifest.get("host") or {}


def platform_of(host: dict[str, Any]) -> dict[str, str]:
    """Normalise the host platform into the triple that capsule editions encode.

    ``platform.system()`` and ``platform.machine()`` are the observed truth; the names
    are folded to the catalogue's vocabulary (``darwin``/``linux``, ``arm64``/``x86_64``)
    so a binding can be computed instead of guessed.
    """
    os_name = str(host.get("platform", "")).strip().casefold()
    machine = str(host.get("machine", "")).strip().casefold()
    os_name = {"darwin": "darwin", "linux": "linux"}.get(os_name, os_name)
    machine = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x86_64", "amd64": "x86_64"}.get(
        machine, machine
    )
    return {"os": os_name, "arch": machine} if os_name and machine else {}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def record_id(model: str) -> str:
    return slug(re.sub(r"\(.*?\)", "", model))


#: Vendor from the product family, not from splitting the model string: "MacBook Air"
#: split on whitespace yields "MacBook", which is a product line, not a vendor.
VENDOR_HINTS = {
    "macbook": "Apple", "imac": "Apple", "mac mini": "Apple", "mac pro": "Apple",
    "mac studio": "Apple", "thinkpad": "Lenovo", "thinkcentre": "Lenovo",
    "optiplex": "Dell", "latitude": "Dell", "precision": "Dell",
    "elitebook": "HP", "probook": "HP", "surface": "Microsoft",
}


def vendor_for(label: str) -> str:
    lowered = label.casefold()
    for hint, vendor in VENDOR_HINTS.items():
        if lowered.startswith(hint):
            return vendor
    return "unknown"


def apply(observation: dict[str, Any], dataset: dict[str, Any], *, create: bool) -> str:
    """Merge the observation into canon. Returns the record id it touched."""
    manifest = observation["manifest"]
    entry = capabilities.find_record(dataset, model=observation["model"])
    created = str(manifest.get("created", ""))[:10]
    evidence = {
        "kind": "observed",
        "host": manifest["host"].get("install_id") or "(uninitialised)",
        "capture": manifest["intake"],
        "at": created,
    }

    if entry is None:
        if not create:
            raise SystemExit(
                f"{observation['model']!r} is not in the dataset; pass --create to add it"
            )
        entry = {
            "id": record_id(observation["model"]),
            "class": observation["class"],
            "vendor": vendor_for(re.sub(r"\(.*?\)", "", observation["model"])),
            "model": observation["model"],
            "hardware_revision": None,
            "mesh": {"kind": "owned", "why": "captured on this host"},
            "library_ids": [],
            "platform": observation["platform"],
            "identifiers": {},
            "support": observation["support"],
            "bindings": [],
            "provisioning": {
                "flash_eligible": False,
                "boot_from_usb": None,
                "ventoy_compatible": None,
                "profile_fit": [],
                "firmware_lock": "",
            },
            "procedure": "",
            "references": [],
            "legacy_claims": {},
            "verification": {"level": "observed", "evidence": evidence, "at": created},
            "caveats": ["observed once; verified needs a reproduced profile on this class"],
        }
        dataset["records"].append(entry)
        return entry["id"]

    current = (entry.get("verification") or {}).get("level", "unverified")
    if RUNG_ORDER.get(current, 0) < RUNG_ORDER["observed"]:
        entry["verification"] = {"level": "observed", "evidence": evidence, "at": created}
    if observation["support"]:
        entry["support"] = {**entry.get("support", {}), **observation["support"]}
    if observation.get("platform"):
        entry["platform"] = observation["platform"]
    if (entry.get("mesh") or {}).get("kind") == "candidate":
        entry["mesh"] = {"kind": "owned", "why": "captured on this host"}
    entry["caveats"] = list(dict.fromkeys(
        [c for c in entry.get("caveats", []) if "not yet established" not in c]
        + ["observed once; verified needs a reproduced profile on this class"]
    ))
    return entry["id"]


def write_personal(bundle: Path, identity: str, dataset: dict[str, Any]) -> Path | None:
    """Ownership and identifiers live here, never in canon."""
    identifiers_path = bundle / "identifiers.json"
    if not identifiers_path.is_file():
        return None
    entry = next((r for r in dataset["records"] if r["id"] == identity), {})
    overlay = {
        "id": identity,
        "model": entry.get("model", ""),
        "mesh": "owned",
        "identifiers": json.loads(identifiers_path.read_text(encoding="utf-8")),
        "capture": bundle.name,
        "note": "personal lane: identifiers are confined here by device_capture.py",
    }
    # Honour a monkeypatched PERSONAL_ROOT (tests); otherwise resolve at call time.
    root = PERSONAL_ROOT if PERSONAL_ROOT != personal_root() else personal_root()
    root.mkdir(parents=True, exist_ok=True)
    root.chmod(0o700)
    path = root / f"{identity}.json"
    path.write_text(json.dumps(overlay, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, help="Capture bundle directory.")
    parser.add_argument(
        "--dataset", type=Path, default=capabilities.DEFAULT_DATASET,
        help="Wizard-authoring dataset (default). The read-only installed "
             "canon under the public root is never a write target; "
             "capabilities.save() refuses it.",
    )
    parser.add_argument("--create", action="store_true", help="Add an unknown model.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    bundle = args.bundle or newest_bundle()
    observation = observe(bundle)
    dataset = capabilities.load(args.dataset)
    identity = apply(observation, dataset, create=args.create)

    problems = capabilities.validate(dataset)
    if problems:
        print("dataset would be invalid; refusing to write:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    entry = next(r for r in dataset["records"] if r["id"] == identity)
    print(f"{identity}: {entry['model']} · rung {entry['verification']['level']} · "
          f"mesh {entry['mesh']['kind']} · support {entry['support'] or '{}'}")
    if args.dry_run:
        print(f"  dry run: {bundle.name} not applied to canon")
        return 0

    capabilities.save(dataset, args.dataset)
    print(f"  canon updated: {args.dataset}")
    overlay = write_personal(bundle, identity, dataset)
    if overlay:
        print(f"  personal overlay: {overlay}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

