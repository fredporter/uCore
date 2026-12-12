"""Read, validate and redact the device capability dataset.

Owner: uCore Engineering. Shared by ``device_capture.py``, ``device_observe.py``, the
tests and ``scripts/check_all.sh``, so the rules live in one place instead of in prose.

The dataset is public canon, which makes one rule absolute: **identifiers never enter
it**. A serial number or MAC address identifies *this* machine, not the model, and canon
describes models. The validator therefore refuses a dataset containing anything that
looks like an identifier rather than trusting authors to remember.

**Write target (§3.6 / N01 decision).** ``DEFAULT_DATASET`` is the Wizard-authoring
clone under ``~/Code/global-knowledge`` — the one writable dataset. The installed
canon under the public root (``<public>/global-knowledge``, resolved by
``scripts/vault_roots.py:global_knowledge_root()``) is read-only by policy and is
*never* a write target from these scripts: ``save()`` refuses any path inside it.
Identifiers stay in the personal vault overlay (0700/0600, owned by
``device_capture``/``device_observe``); canon receives redacted evidence only.

    python3 scripts/device_capabilities.py --check
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

#: Wizard-authoring clone — the writable dataset. Deliberately NOT the
#: read-only installed canon under the public root; see module docstring.
DEFAULT_DATASET = Path("~/Code/global-knowledge/datasets/device-capabilities.json").expanduser()
DEFAULT_CATALOGUE = Path(
    "~/Code/global-knowledge/datasets/distribution_catalogue.json"
).expanduser()

SCHEMA = "udos.device.capabilities/1"
RUNGS = ("unverified", "observed", "verified", "qualified")
MESH_KINDS = ("owned", "candidate")
EVIDENCE_KINDS = ("spec", "declared", "observed", "verified", "qualified")
LICENCE_FLAGS = ("local", "bundled")
PIN_CLASSES = ("public", "shared", "personal")

#: What an identifier looks like. Deliberately loose: a false positive costs one
#: conversation with the author, a false negative publishes somebody's hardware serial.
IDENTIFIER_PATTERNS = (
    ("serial", re.compile(r"^[A-Z0-9]{10,12}$")),
    ("uuid", re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")),
    ("mac", re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")),
)
#: Keys whose values are legitimately opaque tokens rather than identifiers.
IDENTIFIER_EXEMPT_KEYS = {
    "id", "class", "vendor", "model", "hardware_revision", "kind", "why", "level",
    "source", "revision", "at", "artifact", "pin", "version", "title", "notes",
    "slug", "host", "capture", "rung", "status", "schema", "description",
}
REDACTION = {
    "serial": "<redacted:serial>",
    "uuid": "<redacted:uuid>",
    "mac": "<redacted:mac>",
    "order": "<redacted:order>",
}
#: Labels that carry identity whatever the value looks like. A build-to-order number
#: and a provisioning UDID are not identifier-shaped, but they still name one purchase
#: of one machine, so they are matched on the label rather than on the value.
IDENTIFYING_LABELS = {
    "serial number (system)": "serial",
    "serial number (hardware)": "serial",
    "hardware uuid": "uuid",
    "provisioning udid": "uuid",
    "model number": "order",
    "order number": "order",
}



def load(path: Path | None = None) -> dict[str, Any]:
    return json.loads((path or DEFAULT_DATASET).read_text(encoding="utf-8"))


def _installed_canon_root() -> Path:
    """Read-only installed canon root, via the shared vault resolver.

    Imported lazily (sibling-or-package fallback, like the other scripts) so
    this module stays loadable by spec under any name in the tests.
    """
    try:
        from vault_roots import global_knowledge_root
    except ImportError:  # spec-loaded without the scripts dir on sys.path
        from scripts.vault_roots import global_knowledge_root

    return global_knowledge_root()


def save(dataset: dict[str, Any], path: Path | None = None) -> Path:
    """Write the dataset — refusing the read-only installed canon root.

    The Wizard-authoring clone (``DEFAULT_DATASET``) is the default write
    target. A path inside ``<public>/global-knowledge`` is installed canon
    and is never written by these scripts.
    """
    target = path or DEFAULT_DATASET
    canon = _installed_canon_root()
    try:
        inside_canon = target.expanduser().resolve().is_relative_to(canon.resolve())
    except (OSError, RuntimeError):
        inside_canon = False
    if inside_canon:
        raise ValueError(
            f"refusing to write the read-only installed canon at {canon}: "
            "author in the Wizard clone (~/Code/global-knowledge) instead"
        )
    target.write_text(json.dumps(dataset, indent=2) + "\n", encoding="utf-8")
    return target


def catalogue_index(catalogue: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Flatten titles → editions → capsules into one artifact index.

    The Depot can only restore what the catalogue describes, so this index is the
    authority a binding is checked against.
    """
    index: dict[str, dict[str, Any]] = {}
    for title in catalogue.get("titles", []):
        for edition in title.get("editions", []):
            for capsule in edition.get("capsules", []):
                index[capsule["id"]] = {
                    "artifact": capsule["id"],
                    "kind": capsule.get("kind", ""),
                    "title": title["id"],
                    "edition": edition["id"],
                    "version": capsule.get("version", ""),
                    "licence": "bundled"
                    if edition.get("media_policy") == "bundled"
                    else "local",
                    "sha256": capsule.get("sha256", ""),
                }
    return index


def find_record(dataset: dict[str, Any], *, model: str) -> dict[str, Any] | None:
    """Match on the model string, case-insensitively: it is the only stable join key."""
    wanted = model.strip().casefold()
    for record in dataset.get("records", []):
        if str(record.get("model", "")).strip().casefold() == wanted:
            return record
    return None


def redact_value(value: str) -> tuple[str, str | None]:
    """Return (possibly redacted value, identifier class or None)."""
    stripped = value.strip()
    for name, pattern in IDENTIFIER_PATTERNS:
        if pattern.match(stripped):
            return REDACTION[name], name
    return value, None


def redact_text(text: str) -> tuple[str, dict[str, int]]:
    """Redact identifier-shaped tokens anywhere in a transcript.

    Line-oriented rather than clever: probe output is ``Key: Value`` or tab separated,
    so the label and value are separable, and over-redaction is the safe error.
    """
    counts: dict[str, int] = {}
    out: list[str] = []
    for line in text.splitlines():
        trailing = re.search(r"(\S+)\s*$", line)
        label, _, _ = line.partition(":")
        labelled = IDENTIFYING_LABELS.get(label.strip().casefold())
        if labelled and trailing:
            line = line[: trailing.start(1)] + REDACTION[labelled] + line[trailing.end(1):]
            counts[labelled] = counts.get(labelled, 0) + 1
            out.append(line)
            continue
        token = trailing.group(1) if trailing else line.strip()
        redacted, kind = redact_value(token)
        if kind and trailing:
            line = line[: trailing.start(1)] + redacted + line[trailing.end(1):]
            counts[kind] = counts.get(kind, 0) + 1
        elif kind:
            line = REDACTION[kind]
            counts[kind] = counts.get(kind, 0) + 1
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), counts


def validate(
    dataset: dict[str, Any], catalogue: dict[str, dict[str, Any]] | None = None
) -> list[str]:
    """Return a list of problems. Empty means the dataset is publishable.

    Pass ``catalogue`` (an index from ``device_bind.catalogue_index``) to also prove that
    every binding names an artifact the Depot can actually restore. Without it the
    binding rules are unverifiable, so CI always passes it.
    """
    problems: list[str] = []

    if dataset.get("schema") != SCHEMA:
        problems.append(f"schema must be {SCHEMA!r}, found {dataset.get('schema')!r}")

    authoring = dataset.get("authoring") or {}
    for key, allowed in (
        ("rungs", RUNGS), ("mesh_kinds", MESH_KINDS), ("pin_classes", PIN_CLASSES)
    ):
        declared = tuple(authoring.get(key) or ())
        if declared and declared != allowed:
            problems.append(f"authoring.{key} {declared} disagrees with the supported {allowed}")
    if tuple(authoring.get("canon_cites") or ()) not in ((), ("public",)):
        problems.append(
            "canon_cites must be exactly ['public']: canon may not cite shared or personal pins"
        )

    seen: set[str] = set()
    for record in dataset.get("records", []):
        rid = record.get("id", "")
        if not rid:
            problems.append("record without an id")
            continue
        if rid in seen:
            problems.append(f"{rid}: duplicate id")
        seen.add(rid)

        if not record.get("class"):
            problems.append(f"{rid}: no class")
        if not record.get("model"):
            problems.append(f"{rid}: no model")

        mesh = (record.get("mesh") or {}).get("kind")
        if mesh not in MESH_KINDS:
            problems.append(f"{rid}: mesh.kind {mesh!r} not in {MESH_KINDS}")

        verification = record.get("verification") or {}
        rung = verification.get("level")
        if rung not in RUNGS:
            problems.append(f"{rid}: verification.level {rung!r} not in {RUNGS}")
        evidence = verification.get("evidence") or {}
        if evidence.get("kind") not in EVIDENCE_KINDS:
            problems.append(f"{rid}: evidence.kind {evidence.get('kind')!r} not in {EVIDENCE_KINDS}")
        if evidence.get("kind") == "spec" and rung != "unverified":
            problems.append(
                f"{rid}: spec-sourced record cannot sit at {rung!r}; nobody has held the device"
            )
        if evidence.get("kind") == "declared" and rung != "unverified":
            problems.append(
                f"{rid}: a declared device cannot sit at {rung!r}; a declaration is not evidence"
            )

        for binding in record.get("bindings") or []:
            if not binding.get("artifact"):
                problems.append(f"{rid}: binding without an artifact id")
            if binding.get("pin") and binding["pin"] not in PIN_CLASSES:
                problems.append(f"{rid}: binding pin {binding['pin']!r} not in {PIN_CLASSES}")
            if binding.get("licence") and binding["licence"] not in LICENCE_FLAGS:
                problems.append(
                    f"{rid}: binding licence {binding['licence']!r} not in {LICENCE_FLAGS}"
                )
            if catalogue is not None and binding.get("artifact"):
                known = catalogue.get(binding["artifact"])
                if known is None:
                    problems.append(
                        f"{rid}: binding artifact {binding['artifact']!r} is not in the "
                        "distribution catalogue"
                    )
                elif binding.get("sha256") and binding["sha256"] != known.get("sha256"):
                    problems.append(
                        f"{rid}: binding {binding['artifact']!r} carries a digest that "
                        "disagrees with the catalogue"
                    )

    problems.extend(_identifier_leaks(dataset))
    return problems


def _identifier_leaks(dataset: dict[str, Any]) -> list[str]:
    """Walk the dataset and report identifier-shaped values outside exempt keys."""
    problems: list[str] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                child = f"{path}.{key}" if path else str(key)
                if str(key).casefold() in IDENTIFIER_EXEMPT_KEYS:
                    continue
                walk(value, child)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")
        elif isinstance(node, str):
            _, kind = redact_value(node)
            if kind:
                problems.append(
                    f"{path}: looks like a {kind} identifier; identifiers are personal "
                    "and never enter the public dataset"
                )

    walk(dataset.get("records", []), "records")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=DEFAULT_DATASET,
        help="Wizard-authoring dataset (default). The read-only installed "
             "canon under the public root is never a write target.",
    )
    parser.add_argument("--catalogue", type=Path, default=DEFAULT_CATALOGUE)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    dataset = load(args.dataset)
    index: dict[str, dict[str, Any]] | None = None
    if args.catalogue.is_file():
        index = catalogue_index(json.loads(args.catalogue.read_text(encoding="utf-8")))
    else:
        print(
            f"warning: no catalogue at {args.catalogue}; bindings are unverified",
            file=sys.stderr,
        )
    problems = validate(dataset, catalogue=index)
    records = dataset.get("records", [])
    rungs: dict[str, int] = {}
    for record in records:
        level = (record.get("verification") or {}).get("level", "unknown")
        rungs[level] = rungs.get(level, 0) + 1

    if args.json:
        print(json.dumps(
            {"records": len(records), "rungs": rungs, "problems": problems}, indent=2
        ))
    else:
        print(f"{len(records)} record(s) · rungs {dict(sorted(rungs.items()))}")
        for problem in problems:
            print(f"  {problem}")
        print("  dataset OK" if not problems else f"  {len(problems)} problem(s)")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
