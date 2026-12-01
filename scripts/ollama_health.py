"""Watch the Ollama models: they can go off at any time, so say when they do.

Owner: uCore Engineering. Run by launchd every 10 minutes, by ``check_all`` and by the
``ollama_health`` skill.

Local models are the quietest failure in the stack. Nothing errors: the service answers,
``/api/tags`` still lists the weights, and a generation request returns **empty** with
``done_reason: "load"`` because the model had to be loaded first. Three separate bugs were
found by tripping over exactly that while building the writing skills, so it is monitored
rather than assumed.

What it checks, cheapest first:

1. **the service answers** — ``/api/tags`` returns a model list;
2. **the pinned models are present** — every model named in the distribution catalogue's
   ``ollama-models`` lane appears in that list;
3. **they can still generate** — a canary prompt through the same code path the skills use
   (``--deep``), which is the only check that notices a loaded-but-useless model.

State is kept in ``$UDOS_HOME/runtime/ollama/health.json`` so a run can report *what
changed* rather than just the current mood: a model that disappeared is a different event
from one that was never there.

    python3 scripts/ollama_health.py
    python3 scripts/ollama_health.py --deep
    python3 scripts/ollama_health.py --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

OLLAMA = os.environ.get("UCORE_OLLAMA_URL", "http://127.0.0.1:11434")
STATE = (
    Path(os.environ.get("UDOS_HOME", "~/Code/.udos")).expanduser()
    / "runtime/ollama/health.json"
)
CATALOGUE = Path("~/Code/global-knowledge/datasets/distribution_catalogue.json").expanduser()
RECEIPTS = (
    Path(os.environ.get("UDOS_HOME", "~/Code/.udos")).expanduser() / "receipts"
)


def receipted_removals() -> set[str]:
    """Models removed deliberately, according to the manager's receipts.

    The manager writes ``ollama-remove-<model>-<stamp>.json`` and
    ``ollama-prune-<stamp>.json`` every time it deletes something. A model named in one of
    those did not vanish: it was retired.
    """
    removed: set[str] = set()
    if not RECEIPTS.is_dir():
        return removed
    for path in RECEIPTS.glob("ollama-*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("model"):
            removed.add(str(data["model"]))
        rows = data.get("removed")
        # A remove receipt says `removed: true`; a prune receipt says `removed: [...]`.
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and row.get("name"):
                    removed.add(str(row["name"]))
    return removed


def pinned_models() -> list[str]:
    """The models this host is supposed to have, from the catalogue's managed lane."""
    if not CATALOGUE.is_file():
        return []
    data = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    for lane in data.get("managed_lanes", []):
        if lane.get("id") == "ollama-models":
            return sorted((lane.get("models") or {}).keys())
    return []


def previous_state() -> dict:
    if not STATE.is_file():
        return {}
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}



def evaluate(present: list[str], expected: list[str]) -> dict:
    """Decide what is wrong from the model lists. Pure, so it can be tested without Ollama.

    "Missing" is the event that matters: the service can be up, the tag list healthy, and
    a model someone removed or a pull that never finished still leaves the stack unable to
    answer. That is worth a test that does not need a 4 GB download to run.
    """
    present_set = set(present)
    missing = [name for name in expected if name not in present_set]
    problems = (
        ["pinned model(s) missing: " + ", ".join(missing)] if missing else []
    )
    return {"present": sorted(present_set), "missing": missing, "problems": problems}


async def probe(*, deep: bool) -> dict:
    import aiohttp
    from app.services import writing_assist

    report: dict = {
        "schema": "udos.ollama.health/1",
        "checked_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "url": OLLAMA,
        "service": {"up": False, "detail": ""},
        "models": {"expected": pinned_models(), "present": [], "missing": []},
        "canary": {"ran": deep, "generating": None, "sample": "", "detail": ""},
        "problems": [],
    }

    timeout = aiohttp.ClientTimeout(total=10)
    try:
        async with (
            aiohttp.ClientSession(timeout=timeout) as session,
            session.get(f"{OLLAMA.rstrip('/')}/api/tags") as response,
        ):
                if response.status >= 400:
                    report["service"]["detail"] = f"HTTP {response.status}"
                else:
                    payload = await response.json()
                    report["service"]["up"] = True
                    report["models"]["present"] = sorted(
                        model.get("name", "") for model in payload.get("models", [])
                    )
    except (aiohttp.ClientError, TimeoutError) as error:
        report["service"]["detail"] = str(error)[:160]

    if not report["service"]["up"]:
        report["problems"].append("ollama service is not answering")
        return report

    verdict = evaluate(report["models"]["present"], report["models"]["expected"])
    report["models"]["missing"] = verdict["missing"]
    report["problems"].extend(verdict["problems"])

    if deep:
        try:
            sample = await writing_assist.assist(
                writing_assist.CANARY, mode="summarise", style="concise"
            )
            report["canary"]["generating"] = True
            report["canary"]["sample"] = sample["text"][:120]
            report["canary"]["detail"] = f"{sample['backend']} · {sample.get('model', '')}"
        except (RuntimeError, ValueError, OSError, TimeoutError) as error:
            # A canary reports; it never crashes the monitor.
            report["canary"]["generating"] = False
            report["canary"]["detail"] = str(error)[:200]
            report["problems"].append("no model produced a canary summary")

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deep", action="store_true", help="Also prove a model generates.")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-write", action="store_true", help="Do not update the state.")
    args = parser.parse_args()

    import asyncio

    report = asyncio.run(probe(deep=args.deep))
    before = previous_state()
    if before.get("models", {}).get("present") and report["service"]["up"]:
        vanished = set(before["models"]["present"]) - set(report["models"]["present"])
        # A removal the manager receipted is an intention, not a disappearance. Without this
        # the health check reports every deliberate prune as a fault, which trains people to
        # ignore the one warning that matters.
        receipted = receipted_removals()
        report["changes"] = {
            "vanished": sorted(vanished - receipted),
            "intentionally_removed": sorted(vanished & receipted),
            "appeared": sorted(
                set(report["models"]["present"]) - set(before["models"]["present"])
            ),
        }
        if report["changes"]["vanished"]:
            report["problems"].append(
                "model(s) went away since last check: "
                + ", ".join(report["changes"]["vanished"])
            )

    report["ok"] = not report["problems"]

    if not args.no_write:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        service = "up" if report["service"]["up"] else f"DOWN ({report['service']['detail']})"
        print(
            f"ollama {service} · {len(report['models']['present'])} model(s) · "
            f"{len(report['models']['missing'])} pinned missing"
        )
        if report["canary"]["ran"]:
            state = "generates" if report["canary"]["generating"] else "WILL NOT GENERATE"
            print(f"  canary: {state} — {report['canary']['detail']}")
        for problem in report["problems"]:
            print(f"  {problem}")
        print("  models healthy" if report["ok"] else "  models DEGRADED")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
