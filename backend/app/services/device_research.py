"""device_research — report where device knowledge is thin, and what to do about it.

Owner: uCore Engineering tooling. Lifecycle: called by the ``device_research`` skill and
by the Developer surface. Read-only: it never writes canon, it names the next action.

The capability dataset is only useful if its gaps are visible. A record at
``unverified`` with no support matrix and no bindings is not a small amount of
knowledge — it is a claim about a model that nothing has checked. This service turns
that into a list someone can work through:

* **no support matrix** — nothing is known about what runs on it,
* **no bindings** — no pinned artifact is attached, so the Depot cannot help it,
* **no procedure** — there is no document telling anyone what to do with the device,
* **spec-sourced** — the record rests on a datasheet rather than a device,
* **declared revival, unqualified** — a candidate that someone means to revive.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_DATASET = Path("~/Code/global-knowledge/datasets/device-capabilities.json").expanduser()
DEFAULT_CATALOGUE = Path(
    "~/Code/global-knowledge/datasets/distribution_catalogue.json"
).expanduser()

GAPS = {
    "no_support": "no support matrix: nothing is known about what runs on it",
    "no_bindings": "no bindings: no pinned artifact is attached",
    "no_procedure": "no procedure: nothing tells anyone what to do with it",
    "procedure_unqualified": "has a procedure, but no profile has been reproduced",
    "spec_sourced": "spec-sourced: rests on a datasheet, not a device",
    "declared_only": "declared by the Wizard, never observed",
    "revival_unqualified": "declared revival target that nobody has qualified",
}


def load(dataset: Path | None = None) -> dict[str, Any]:
    return json.loads((dataset or DEFAULT_DATASET).read_text(encoding="utf-8"))


def catalogue_index(catalogue: Path | None = None) -> dict[str, dict[str, Any]]:
    data = json.loads((catalogue or DEFAULT_CATALOGUE).read_text(encoding="utf-8"))
    index: dict[str, dict[str, Any]] = {}
    for title in data.get("titles", []):
        for edition in title.get("editions", []):
            for capsule in edition.get("capsules", []):
                index[capsule["id"]] = {"edition": edition["id"], "title": title["id"]}
    return index


def gaps(record: dict[str, Any]) -> list[str]:
    """Return the gap keys for one record, most fundamental first."""
    found: list[str] = []
    evidence = (record.get("verification") or {}).get("evidence") or {}
    level = (record.get("verification") or {}).get("level")
    if not record.get("support"):
        found.append("no_support")
    if not record.get("bindings"):
        found.append("no_bindings")
    if not record.get("procedure"):
        found.append("no_procedure")
    elif level not in ("verified", "qualified"):
        found.append("procedure_unqualified")
    if evidence.get("kind") == "spec":
        found.append("spec_sourced")
    elif evidence.get("kind") == "declared":
        found.append("declared_only")
    provisioning = record.get("provisioning") or {}
    if provisioning.get("flash_eligible") and level in ("unverified", "observed"):
        found.append("revival_unqualified")
    return found


def report(
    dataset: dict[str, Any] | None = None,
    index: dict[str, dict[str, Any]] | None = None,
    *,
    record: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Summarise the corpus and rank the next research actions."""
    data = dataset if dataset is not None else load()
    artifacts = index if index is not None else catalogue_index()
    records = data.get("records", [])

    rungs: dict[str, int] = {}
    per_record: dict[str, list[str]] = {}
    for entry in records:
        level = (entry.get("verification") or {}).get("level", "unknown")
        rungs[level] = rungs.get(level, 0) + 1
        found = gaps(entry)
        if found:
            per_record[entry["id"]] = found

    if record:
        focus = next((item for item in records if item["id"] == record), None)
        if focus is None:
            return {"success": False, "error": f"no record {record!r}"}
        return {
            "success": True,
            "record": record,
            "model": focus.get("model", ""),
            "rung": (focus.get("verification") or {}).get("level", ""),
            "mesh": (focus.get("mesh") or {}).get("kind", ""),
            "bindings": [binding.get("artifact") for binding in focus.get("bindings") or []],
            "gaps": [GAPS[key] for key in gaps(focus)],
        }

    total = len(records) or 1
    ranked = sorted(
        ((rid, found) for rid, found in per_record.items()),
        key=lambda item: (-len(item[1]), item[0]),
    )
    dangling = [
        f"{entry['id']}: binding {binding.get('artifact')!r} is not in the catalogue"
        for entry in records
        for binding in entry.get("bindings") or []
        if binding.get("artifact") and binding["artifact"] not in artifacts
    ]

    return {
        "success": True,
        "records": len(records),
        "rungs": dict(sorted(rungs.items())),
        "coverage": {
            "support": round(sum(1 for r in records if r.get("support")) / total, 3),
            "bindings": round(sum(1 for r in records if r.get("bindings")) / total, 3),
            "procedure": round(sum(1 for r in records if r.get("procedure")) / total, 3),
            "procedure_qualified": round(
                sum(
                    1
                    for r in records
                    if r.get("procedure")
                    and (r.get("verification") or {}).get("level") in ("verified", "qualified")
                )
                / total,
                3,
            ),
            "observed_or_better": round(
                sum(
                    1
                    for r in records
                    if (r.get("verification") or {}).get("level") in ("observed", "verified", "qualified")
                )
                / total,
                3,
            ),
        },
        "gaps": {key: sum(1 for found in per_record.values() if key in found) for key in GAPS},
        "next": [
            {"record": rid, "model": next(r["model"] for r in records if r["id"] == rid),
             "gaps": [GAPS[key] for key in found]}
            for rid, found in ranked[:limit]
        ],
        "dangling_bindings": dangling,
    }
