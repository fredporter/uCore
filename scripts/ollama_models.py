"""Pump and dump the local model library: evaluate, promote, expire, download.

Owner: uCore Engineering. Run weekly by launchd, ad hoc by the ``ollama_models`` skill.

A local model library is a cache with taste. Left alone it fills the disk with models
nobody has run since they were pulled; curated by hand it never has the model a job needs.
This manages it the way the rest of the ecosystem manages artifacts: inventory, a plan
from policy, a roundtable that measures models instead of trusting reputations, and
download/delete actions with a receipt for every removal.

    python3 scripts/ollama_models.py --inventory
    python3 scripts/ollama_models.py --plan
    python3 scripts/ollama_models.py --roundtable --models mistral:7b,qwen3:4b
    python3 scripts/ollama_models.py --pick writing
    python3 scripts/ollama_models.py --prune --apply
    python3 scripts/ollama_models.py --pull <model> --apply
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

UDOS_HOME = Path(os.environ.get("UDOS_HOME", "~/Code/.udos")).expanduser()
RUNTIME = UDOS_HOME / "runtime/ollama"
USAGE_FILE = RUNTIME / "usage.json"
RANKING_FILE = RUNTIME / "ranking.json"
RECEIPTS = UDOS_HOME / "receipts"
# Repo-relative (S4): the old ``~/Code/uCore`` hardcode only resolved in the primary
# checkout and bypassed the settings-resolved path the backend uses.
POLICY_FILE = Path(__file__).resolve().parents[1] / "config" / "model-policy.json"
LOCK_FILE = RUNTIME / "manager.lock"
LOCK_MAX_AGE = 900  # a lock older than this is a crashed run, not a busy one
GB = 1024 ** 3


def policy() -> dict:
    if not POLICY_FILE.is_file():
        return {}
    try:
        return json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ollama_policy() -> dict:
    return policy().get("ollama") or {}


def usage() -> dict:
    if not USAGE_FILE.is_file():
        return {"models": {}, "days": {}}
    try:
        return json.loads(USAGE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"models": {}, "days": {}}


def free_disk_gb() -> float:
    return shutil.disk_usage(str(Path.home())).free / GB


def running_models() -> set[str]:
    """Names currently loaded in Ollama (via ``ollama ps`` CLI; {} on failure)."""
    try:
        result = subprocess.run(
            ["ollama", "ps"], capture_output=True, text=True, check=False, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    names: set[str] = set()
    for line in result.stdout.splitlines()[1:]:
        parts = line.split()
        if parts:
            names.add(parts[0])
    return names


def _local_assistant():
    try:
        from app.services import local_assistant as service

        return service
    except Exception:  # noqa: BLE001 - script must keep working without the backend import
        return None


def model_blockers(name: str, *, running: set[str] | None = None) -> list[str]:
    """Delegate to ``local_assistant.model_blockers`` (one shared definition)."""
    service = _local_assistant()
    if service is not None:
        return service.model_blockers(
            name,
            policy=ollama_policy(),
            running=running if running is not None else running_models(),
        )
    # Fallback mirrors the shared helper's policy lane when backend import fails.
    config = ollama_policy()
    blockers: list[str] = []
    if name in {str(n) for n in (config.get("keep") or [])}:
        blockers.append(f"{name} is pinned in config/model-policy.json (ollama.keep)")
    for task, preferred in (config.get("prefer") or {}).items():
        if str(preferred) == name:
            blockers.append(f"{name} is the policy-preferred model for '{task}'")
    if str(config.get("writing_model") or "") == name:
        blockers.append(f"{name} is the writing model in config/model-policy.json")
    if running and name in running:
        blockers.append(f"{name} is currently loaded in Ollama")
    return blockers


def evaluation_times() -> dict[str, str]:
    """Model -> last evaluation timestamp (ranking.json + usage.json evaluations)."""
    times: dict[str, str] = {}
    current = ranking()
    ran_at = str(current.get("at") or "")
    if ran_at:
        for run in current.get("runs") or []:
            if isinstance(run, dict) and isinstance(run.get("model"), str):
                times[run["model"]] = ran_at
        for name in current.get("order") or []:
            if isinstance(name, str):
                times.setdefault(name, ran_at)
    evaluations = usage().get("evaluations")
    if isinstance(evaluations, dict):
        for name, value in evaluations.items():
            stamp = value.get("ran_at") if isinstance(value, dict) else value
            if isinstance(name, str) and isinstance(stamp, str) and stamp:
                times[name] = stamp
    return times


class Busy(RuntimeError):
    """Another manager run holds the lock."""


def acquire_lock() -> None:
    """Take the manager lock, or refuse.

    Two roundtables started at once thrash the single Ollama instance: each wants a
    different model resident, so the weights load and evict in a loop and a two-model
    ranking takes minutes instead of seconds. A lock is cheaper than that.
    """
    RUNTIME.mkdir(parents=True, exist_ok=True)
    if LOCK_FILE.is_file():
        age = time.time() - LOCK_FILE.stat().st_mtime
        if age < LOCK_MAX_AGE:
            raise Busy(
                f"another run holds {LOCK_FILE} ({int(age)}s old); "
                "wait for it or remove the file if it crashed"
            )
        LOCK_FILE.unlink(missing_ok=True)  # stale
    LOCK_FILE.write_text(f"{os.getpid()}\n", encoding="utf-8")


def release_lock() -> None:
    LOCK_FILE.unlink(missing_ok=True)


def api_models() -> list[dict]:
    """Inventory from the Ollama daemon: name, size, digest."""
    result = subprocess.run(
        ["ollama", "list"], capture_output=True, text=True, check=False
    )
    models: list[dict] = []
    for line in result.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 3:
            continue
        size = 0
        try:
            factor = {"GB": GB, "MB": 1024 ** 2, "KB": 1024}.get(parts[3] if len(parts) > 3 else "", 1)
            size = int(float(parts[2]) * factor)
        except ValueError:
            size = 0
        models.append({"name": parts[0], "size": size, "digest": parts[1]})
    return models


def inventory() -> dict:
    used = usage().get("models", {})
    rows = []
    for model in api_models():
        name = model["name"]
        record = used.get(name, {})
        rows.append({
            "name": name,
            "size_gb": round(model["size"] / GB, 2),
            "digest": model["digest"],
            "last_used": record.get("last_used", ""),
            "calls": int(record.get("calls", 0)),
        })
    return {
        "schema": "udos.ollama.inventory/1",
        "at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "models": rows,
        "total_gb": round(sum(row["size_gb"] for row in rows), 2),
        "free_disk_gb": round(free_disk_gb(), 2),
    }


def plan(inv: dict | None = None) -> dict:
    """Decide what to keep and what to expire, from policy and usage evidence."""
    inv = inv or inventory()
    config = ollama_policy()
    pinned = {str(name) for name in config.get("keep") or []}
    expire_days = int(config.get("expire_after_days") or 30)
    budget_gb = float(config.get("max_library_gb") or 60)
    floor_gb = float(config.get("min_free_disk_gb") or 20)
    now = datetime.now(UTC)

    # Pressure decides the reason an operator reads, so it is known before any row is
    # expired: a model dropped at the disk floor is recorded as a disk decision even
    # when it was also idle, because idleness alone would not have removed it.
    over_budget = inv["total_gb"] > budget_gb
    low_disk = inv["free_disk_gb"] < floor_gb
    pressure = ("free disk below floor" if low_disk
                else "library over budget" if over_budget else "")

    keep, expire, never_used = [], [], []
    for row in inv["models"]:
        if row["name"] in pinned:
            keep.append(row)
            continue
        last = row.get("last_used") or ""
        try:
            seen = datetime.fromisoformat(last) if last else None
        except ValueError:
            seen = None
        if seen is None:
            # We have no evidence about it: a candidate, not an automatic removal.
            never_used.append(row["name"])
            keep.append(row)
            continue
        if now - seen > timedelta(days=expire_days):
            expire.append({**row, "why": pressure or f"unused for more than {expire_days} days"})
        else:
            keep.append(row)

    if over_budget or low_disk:
        running = inv["total_gb"]
        candidates = sorted(
            [row for row in keep if row["name"] not in pinned],
            key=lambda row: row.get("last_used") or "",
        )
        for row in candidates:
            need_disk = inv["free_disk_gb"] + (inv["total_gb"] - running) >= floor_gb
            if running <= budget_gb and need_disk:
                break
            expire.append({**row, "why": pressure})
            keep = [item for item in keep if item["name"] != row["name"]]
            running -= row["size_gb"]

    return {
        "schema": "udos.ollama.plan/1",
        "keep": [row["name"] for row in keep],
        "expire": expire,
        "never_used": never_used,
        "pinned": sorted(pinned),
        "budget_gb": budget_gb,
        "min_free_disk_gb": floor_gb,
        "total_gb": inv["total_gb"],
        "free_disk_gb": inv["free_disk_gb"],
        "over_budget": over_budget,
        "low_disk": low_disk,
        "reclaim_gb": round(sum(row["size_gb"] for row in expire), 2),
    }




async def roundtable(models: list[str], task: str = "writing") -> dict:
    """Score several models on the same task: speed, substance, and that they answer.

    "Best model" is otherwise a matter of reputation. Each candidate gets the same prompt,
    and a model that echoes its input, returns nothing, or takes a minute is recorded as
    such — the ranking is evidence the manager can act on.
    """
    from app.services import writing_assist as w

    runs = []
    # A task is not a mode: "writing" means rewriting, and the modes are summarise /
    # rewrite / format. Mapping here keeps the CLI vocabulary (tasks) and the API
    # vocabulary (modes) from colliding.
    mode = "rewrite" if task == "writing" else task
    for model in models:
        started = time.monotonic()
        try:
            result = await w.assist(w.CANARY, mode=mode, backend="ollama", model=model)
            seconds = time.monotonic() - started
            runs.append({"model": model, "ok": True, "seconds": round(seconds, 2),
                         "chars": result["output_chars"], "sample": result["text"][:120]})
            w.record_usage("ollama", model, seconds)
        except (w.WritingUnavailable, ValueError) as error:
            runs.append({"model": model, "ok": False,
                         "seconds": round(time.monotonic() - started, 2),
                         "error": str(error)[:160]})

    scored = sorted((run for run in runs if run["ok"]),
                    key=lambda run: (run["seconds"], -run["chars"]))
    ranking = {
        "schema": "udos.ollama.ranking/1",
        "task": task,
        "at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "order": [run["model"] for run in scored],
        "runs": runs,
    }
    RANKING_FILE.parent.mkdir(parents=True, exist_ok=True)
    RANKING_FILE.write_text(json.dumps(ranking, indent=2) + "\n", encoding="utf-8")
    return ranking


def ranking() -> dict:
    if not RANKING_FILE.is_file():
        return {}
    try:
        return json.loads(RANKING_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pick(task: str) -> dict:
    """The best model for a job.

    Policy wins where someone has judged quality, because a ranking measures latency and
    latency is not faithfulness: llama3.2:3b answered in 1.6s while mistral:7b took 9.4s,
    but on a real rewrite llama3.2 invented an owner for the pipe and mistral did not. So
    `prefer.<task>` names the quality choice, and the measured ranking answers when policy
    is silent. A currently-resident model is recorded as the reason when it is the pick
    the evidence (policy/ranking) already names; selection stays advisory — see
    ``local_assistant.selection_reason`` for the backend read model.
    """
    order = ranking().get("order") or []
    config = ollama_policy()
    keep = [str(name) for name in (config.get("keep") or [])]
    prefer = (config.get("prefer") or {}).get(task)

    if prefer and prefer in keep:
        return {"task": task, "model": str(prefer), "source": "policy.prefer",
                "ranking": order, "policy_keep": keep}
    if order:
        return {"task": task, "model": order[0], "source": "roundtable",
                "ranking": order, "policy_keep": keep}
    if keep:
        return {"task": task, "model": keep[0], "source": "policy",
                "ranking": [], "policy_keep": keep}
    return {"task": task, "model": "", "source": "none", "ranking": [], "policy_keep": keep}


def prune(*, apply: bool = False, confirm: str | None = None) -> dict:
    """Expire what the plan says, with a receipt for every removal.

    Dependency-aware + evaluation-gated (S4): a blocked model is reported,
    never removed; an expiry also needs a recorded evaluation for that model
    or an explicit operator confirmation naming it. Never-used models stay
    candidates (the plan already keeps them). ``blockers`` rides each row.
    """
    decision = plan()
    running = running_models()
    evaluated = evaluation_times()
    removed = []
    for row in decision["expire"]:
        name = row["name"]
        blockers = model_blockers(name, running=running)
        last_evaluated = evaluated.get(name)
        if not blockers and not last_evaluated and confirm != name:
            blockers = [
                f"{name} has no recorded evaluation; record a roundtable/ranking "
                f"first, or confirm explicitly by name"
            ]
        entry = {**row, "blockers": blockers, "last_evaluated": last_evaluated}
        if blockers:
            removed.append({**entry, "removed": False, "refused": "; ".join(blockers)})
            continue
        if apply:
            result = subprocess.run(["ollama", "rm", name],
                                    capture_output=True, text=True, check=False)
            if result.returncode != 0:
                removed.append({**entry, "removed": False, "error": result.stderr[:120]})
                continue
        removed.append({**entry, "removed": apply})
    receipt = {
        "schema": "udos.ollama.prune/1",
        "at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "applied": apply,
        "removed": removed,
        "reclaimed_gb": round(sum(row["size_gb"] for row in removed), 2),
        "kept": decision["keep"],
    }
    if apply and removed:
        RECEIPTS.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        path = RECEIPTS / f"ollama-prune-{stamp}.json"
        path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        receipt["receipt"] = str(path)
    return receipt


def pull(model: str, *, apply: bool = False) -> dict:
    """Download a model, but only if there is disk to hold it."""
    floor = float(ollama_policy().get("min_free_disk_gb") or 20)
    free = free_disk_gb()
    if free < floor:
        return {"model": model, "pulled": False,
                "refused": f"{free:.1f} GB free is below the {floor:.0f} GB floor"}
    if not apply:
        return {"model": model, "pulled": False, "would_pull": True,
                "free_disk_gb": round(free, 2)}
    started = time.monotonic()
    result = subprocess.run(["ollama", "pull", model],
                            capture_output=True, text=True, check=False)
    return {"model": model, "pulled": result.returncode == 0,
            "seconds": round(time.monotonic() - started, 1),
            "error": (result.stderr or "")[:200] if result.returncode else ""}



def sync_catalogue(catalogue: Path, *, apply: bool = False) -> dict:
    """Rewrite the ollama-models lane from what is actually installed.

    A hand-maintained model list drifts the moment anyone pulls a model, and the drift is
    silent: the catalogue then claims a library that no longer exists and omits the one
    that does. The lane is therefore generated from ``ollama list``.
    """
    data = json.loads(catalogue.read_text(encoding="utf-8"))
    # The catalogue calls these managed lanes; older drafts used lanes/entries.
    key = next((name for name in ("managed_lanes", "lanes", "entries", "distributions")
                if isinstance(data.get(name), list)), "")
    if not key:
        return {"error": f"{catalogue} has no lane collection"}
    lane = next((item for item in data[key] if item.get("id") == "ollama-models"), None)
    if lane is None:
        return {"error": f"no ollama-models lane in {catalogue}"}

    installed = {row["name"]: row["digest"] for row in api_models()}
    before = dict(lane.get("models") or {})
    lane["models"] = installed
    # The lane carries the decision as well as the inventory: which model serves writing,
    # and which are installed but not eligible, with the measurement that decided it.
    config = ollama_policy()
    if config.get("writing_model"):
        lane["defaults"] = {"writing": str(config["writing_model"])}
    if config.get("rejected"):
        lane["rejected"] = {str(name): str(why) for name, why in config["rejected"].items()}
    added = sorted(set(installed) - set(before))
    removed = sorted(set(before) - set(installed))
    changed = sorted(name for name in set(before) & set(installed)
                     if before[name] != installed[name])
    if apply:
        catalogue.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {
        "catalogue": str(catalogue),
        "applied": apply,
        "models": len(installed),
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def candidates() -> list[str]:
    """The pool the autopilot may rank, and the only models it may pull."""
    return [str(name) for name in (ollama_policy().get("candidates") or [])]


def autopilot(*, apply: bool = False, rank_limit: int = 3) -> dict:
    """One housekeeping pass: expire what is stale, then rank what is left.

    The order matters. Pruning first frees the disk and leaves fewer models loaded, so the
    roundtable measures the library that will actually exist rather than one about to be
    trimmed. Only installed models are ranked: ranking a model that is not on disk would
    pull it as a side effect of measurement, which nobody asked for.
    """
    decision = plan()
    pruned = prune(apply=apply) if decision["expire"] else {
        "schema": "udos.ollama.prune/1", "applied": apply, "removed": [],
        "reclaimed_gb": 0.0, "kept": decision["keep"],
    }

    installed = {row["name"] for row in api_models()}
    # Candidates lead: the pool exists to test models that might serve the job, and the
    # keep-list also contains non-generative models like a formatter that would otherwise
    # pollute the writing ranking.
    pool = [name for name in candidates() if name in installed]
    pinned = [name for name in decision["keep"] if name in installed and name not in pool]
    to_rank = (pool + pinned)[:max(1, rank_limit)]

    ranked: dict = {}
    if to_rank:
        import asyncio

        ranked = asyncio.run(roundtable(to_rank))

    pulled: list[dict] = []
    if apply and ollama_policy().get("auto_pull"):
        for name in candidates():
            if name in installed:
                continue
            result = pull(name, apply=True)
            pulled.append(result)
            if result.get("pulled"):
                break  # one new model per week is plenty

    report = {
        "schema": "udos.ollama.autopilot/1",
        "at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "applied": apply,
        "prune": pruned,
        "ranked": ranked.get("order") or [],
        "pulled": pulled,
        "kept": decision["keep"],
        "free_disk_gb": decision["free_disk_gb"],
    }
    if apply:
        RECEIPTS.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        path = RECEIPTS / f"ollama-autopilot-{stamp}.json"
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        report["receipt"] = str(path)
    return report


def remove(model: str, *, apply: bool = False) -> dict:
    """Remove one named model, with a receipt.

    ``prune`` only touches what the plan marks stale, which deliberately leaves a model we
    have no evidence about alone. When the judgement is a measurement rather than a clock —
    a model that returns nothing for the job — it has to be nameable, and it still has to
    leave a receipt. A pinned model is refused: the policy says keep it, and a person who
    means it can edit the policy first.
    """
    installed = {row["name"]: row for row in api_models()}
    row = installed.get(model)
    if row is None:
        return {"model": model, "removed": False, "refused": f"{model} is not installed"}
    blockers = model_blockers(model)
    if blockers:
        return {"model": model, "removed": False,
                "refused": "; ".join(blockers), "blockers": blockers}

    if apply:
        result = subprocess.run(["ollama", "rm", model],
                                capture_output=True, text=True, check=False)
        if result.returncode != 0:
            return {"model": model, "removed": False, "error": result.stderr[:160]}

    receipt = {
        "schema": "udos.ollama.remove/1",
        "at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "model": model,
        "size_gb": round(row["size"] / GB, 2),
        "applied": apply,
        "removed": apply,
        "blockers": blockers,
    }
    if apply:
        RECEIPTS.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        path = RECEIPTS / f"ollama-remove-{model.replace(':', '-').replace('/', '-')}-{stamp}.json"
        path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        receipt["receipt"] = str(path)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", action="store_true")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--roundtable", action="store_true")
    parser.add_argument("--models", help="Comma-separated models for the roundtable.")
    parser.add_argument("--pick", metavar="TASK", help="Best model for a task.")
    parser.add_argument("--prune", action="store_true")
    parser.add_argument("--autopilot", action="store_true",
                        help="Prune what is stale, then rank the survivors.")
    parser.add_argument("--pull", metavar="MODEL")
    parser.add_argument("--remove", metavar="MODEL",
                        help="Remove one named model, with a receipt (refuses pinned).")
    parser.add_argument("--sync-catalogue", metavar="CATALOGUE",
                        help="Rewrite the ollama-models lane from the installed set.")
    parser.add_argument("--apply", action="store_true", help="Perform prune/pull for real.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    import asyncio

    # A roundtable is the only action that keeps Ollama busy for minutes; the rest are
    # reads. Locking all of them is simpler than reasoning about which can overlap.
    try:
        acquire_lock()
    except Busy as busy:
        print(f"busy: {busy}", file=sys.stderr)
        return 2
    try:
        if args.inventory or not any(
            (args.plan, args.roundtable, args.pick, args.prune, args.pull,
             args.sync_catalogue, args.autopilot, args.remove)
        ):
            report = inventory()
        elif args.plan:
            report = plan()
        elif args.roundtable:
            models = [name.strip() for name in (args.models or "").split(",") if name.strip()]
            if not models:
                models = [str(name) for name in (ollama_policy().get("keep") or [])]
            report = asyncio.run(roundtable(models))
        elif args.pick:
            report = pick(args.pick)
        elif args.sync_catalogue:
            report = sync_catalogue(Path(args.sync_catalogue).expanduser(), apply=args.apply)
        elif args.prune:
            report = prune(apply=args.apply)
        elif args.remove:
            report = remove(str(args.remove), apply=args.apply)
        elif args.autopilot:
            report = autopilot(apply=args.apply)
        else:
            report = pull(str(args.pull), apply=args.apply)
    finally:
        release_lock()

    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    if "models" in report and "total_gb" in report:
        print(f"{len(report['models'])} model(s) · {report['total_gb']} GB · "
              f"{report['free_disk_gb']} GB free")
        for row in sorted(report["models"], key=lambda r: -r["size_gb"]):
            print(f"  {row['name']:28s} {row['size_gb']:6.2f} GB  calls={row['calls']:<3d} "
                  f"last={row['last_used'] or '(never)'}")
    elif "keep" in report:
        print(f"keep {len(report['keep'])} · expire {len(report['expire'])} · "
              f"reclaim {report['reclaim_gb']} GB · {report['free_disk_gb']} GB free")
        for row in report["expire"]:
            print(f"  expire {row['name']:28s} {row['size_gb']:6.2f} GB  {row['why']}")
        if report["never_used"]:
            print(f"  never used by us (kept as candidates): {', '.join(report['never_used'])}")
    elif "order" in report:
        print(f"roundtable on {report['task']}: {len(report['order'])} model(s) answered")
        for row in report["runs"]:
            state = f"{row['seconds']:5.1f}s {row['chars']:4d} chars" if row["ok"] else f"failed: {row['error'][:50]}"
            print(f"  {row['model']:28s} {state}")
    elif "autopilot" in str(report.get("schema", "")):
        prune_info = report["prune"]
        print(f"autopilot {'applied' if report['applied'] else 'dry run'} · "
              f"pruned {len(prune_info['removed'])} · ranked {len(report['ranked'])} · "
              f"{report['free_disk_gb']} GB free")
        for name in report["ranked"]:
            print(f"  ranked {name}")
        for item in report["pulled"]:
            print(f"  pull {item['model']}: {'ok' if item.get('pulled') else item.get('refused') or 'skipped'}")
        if report.get("receipt"):
            print(f"  receipt {report['receipt']}")
    elif "catalogue" in report:
        if report.get("error"):
            print(f"error: {report['error']}")
        else:
            print(f"{'synced' if report['applied'] else 'would sync'} "
                  f"{report['models']} model(s) into {report['catalogue']}")
            for label in ("added", "removed", "changed"):
                if report[label]:
                    print(f"  {label}: {', '.join(report[label])}")
    elif "removed" in report and "model" in report:
        if report["removed"]:
            state = "removed"
        elif "refused" in report or "error" in report:
            state = "not removed"
        else:
            state = "would remove (pass --apply)"
        detail = report.get("refused") or report.get("error") or ""
        print(f"{report['model']}: {state}{f' — {detail}' if detail else ''}")
        if report.get("receipt"):
            print(f"  receipt {report['receipt']}")
    elif "removed" in report:
        print(f"{'pruned' if report['applied'] else 'would prune'} "
              f"{len(report['removed'])} model(s), reclaiming {report['reclaimed_gb']} GB")
        for row in report["removed"]:
            print(f"  {row['name']:28s} {row['size_gb']:6.2f} GB  {row['why']}")
    else:
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
