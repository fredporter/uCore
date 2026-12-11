"""uCore API — metadata endpoints (system info, etc.)"""

from __future__ import annotations

import os
import platform as plat
import subprocess
import time as time_mod
from pathlib import Path

from aiohttp import web

from ..core.settings import settings

POPCORN_PID_FILE = settings.udos_home / "ucore-popcorn.pid"


async def health_handler(request: web.Request) -> web.Response:
    """Return service health status (for liveness probe)."""
    return web.json_response(
        {
            "status": "ok",
            "service": "uCore",
            "version": settings.version,
            "popcorn": _get_popcorn_status(),
        }
    )


async def system_info_handler(request: web.Request) -> web.Response:
    """Return system/platform metadata with real-time resource data."""
    resources = _get_resource_snapshot()
    return web.json_response(
        {
            "platform": plat.system(),
            "machine": plat.machine(),
            "python": plat.python_version(),
            "hostname": plat.node(),
            "app": settings.app_name,
            "version": settings.version,
            "clipboard_shortcut": settings.clipboard_shortcut,
            "resources": resources,
            "services": _get_service_status(),
        }
    )


def _get_resource_snapshot() -> dict:
    resources: dict[str, object] = {}
    # CPU load
    try:
        load1, load5, load15 = _get_load_avg()
        resources["cpu_load_1m"] = round(load1, 2)
        resources["cpu_load_5m"] = round(load5, 2)
        resources["cpu_load_15m"] = round(load15, 2)
        resources["cpu_count"] = _count_cores()
    except OSError:
        pass
    # Memory
    try:
        mem = _get_memory_info()
        resources.update(mem)
    except Exception:
        pass
    # Disk
    try:
        resources["disk"] = _get_disk_info()
    except Exception:
        pass
    # Uptime
    try:
        resources["uptime_seconds"] = _get_uptime()
    except Exception:
        pass
    return resources


def _get_load_avg() -> tuple[float, float, float]:
    """Get load average — works on macOS and Linux."""
    try:
        with open("/proc/loadavg", encoding="utf-8") as f:
            values = f.read().split()[:3]
        return float(values[0]), float(values[1]), float(values[2])
    except (FileNotFoundError, OSError):
        pass
    try:
        result = subprocess.run(
            ["sysctl", "-n", "vm.loadavg"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        values = result.stdout.strip().strip("{}").split()
        return float(values[0]), float(values[1]), float(values[2])
    except Exception:
        return 0.0, 0.0, 0.0


def _count_cores() -> int:
    import os

    return os.cpu_count() or 1


def _get_memory_info() -> dict:
    try:
        result = subprocess.run(
            ["vm_stat"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        page_size = 16384  # Apple Silicon
        free = active = inactive = wired = 0
        for line in result.stdout.splitlines():
            if "Pages free" in line:
                free = int(line.split()[-1].rstrip("."))
            elif "Pages active" in line:
                active = int(line.split()[-1].rstrip("."))
            elif "Pages inactive" in line:
                inactive = int(line.split()[-1].rstrip("."))
            elif "Pages wired down" in line:
                wired = int(line.split()[-1].rstrip("."))
        total = free + active + inactive
        used = active + wired
        return {
            "memory_free_mb": round(free * page_size / 1024 / 1024, 1),
            "memory_active_mb": round(active * page_size / 1024 / 1024, 1),
            "memory_used_pct": round(used / max(total, 1) * 100, 1),
            "memory_total_mb": round(total * page_size / 1024 / 1024, 1),
        }
    except Exception:
        return {}


def _get_disk_info() -> dict:
    try:
        result = subprocess.run(
            ["df", "-h", "/"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        parts = result.stdout.splitlines()[-1].split()
        if len(parts) >= 5:
            return {
                "total": parts[1],
                "used": parts[2],
                "free": parts[3],
                "used_pct": int(parts[4].rstrip("%")),
            }
    except Exception:
        pass
    return {}


def _get_uptime() -> float:
    try:
        result = subprocess.run(
            ["sysctl", "-n", "kern.boottime"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        import re

        m = re.search(r"sec\s*=\s*(\d+)", result.stdout)
        if m:
            return time_mod.time() - int(m.group(1))
    except Exception:
        pass
    return 0.0


def _get_service_status() -> dict:
    services: dict[str, object] = {"ucore": "running"}
    # Ollama
    try:
        import urllib.request

        with urllib.request.urlopen(
            "http://localhost:11434/api/tags",
            timeout=2,
        ):
            services["ollama"] = "running"
    except Exception:
        services["ollama"] = "stopped"
    # Docker
    try:
        result = subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        containers = [c for c in result.stdout.splitlines() if c.strip()]
        services["docker"] = "running" if result.returncode == 0 else "unavailable"
        if containers:
            services["containers"] = containers[:5]
    except Exception:
        services["docker"] = "unavailable"

    try:
        from app.services.provider_router import get_router

        router = get_router()
        services["ai_runtime"] = router.stats()
    except Exception:
        services["ai_runtime"] = {"status": "unavailable"}

    return services


def _get_tray_state() -> dict:
    tray: dict[str, object] = {
        "status": "stopped",
        "pid": None,
        "lockfile": str(POPCORN_PID_FILE),
    }

    if not POPCORN_PID_FILE.exists():
        return tray

    try:
        raw_pid = POPCORN_PID_FILE.read_text(encoding="utf-8").strip()
        pid = int(raw_pid)
        if pid <= 0:
            tray["status"] = "stale-lock"
            return tray
    except (ValueError, OSError):
        tray["status"] = "stale-lock"
        return tray

    try:
        os.kill(pid, 0)
        tray["status"] = "running"
        tray["pid"] = pid
    except ProcessLookupError:
        tray["status"] = "stale-lock"
    except PermissionError:
        # Process exists but cannot be signaled by current user.
        tray["status"] = "running"
        tray["pid"] = pid

    return tray


async def _local_ops_payload() -> dict:
    """The one projection behind ``/api/system/ops`` and the local fleet row.

    Both surfaces read this, so the Snackbar host panel cannot drift from the
    single-host view it is built on.
    """
    import os as _os
    from datetime import datetime as _datetime

    from app.services import cronova_probe, host_ledger, installation, maintenance_shadow
    from app.services.identity import get_full_identity
    from app.services.maintenance_scheduler import DEFAULT_JOBS, get_maintenance_scheduler

    scheduler = get_maintenance_scheduler()
    jobs = scheduler.jobs if scheduler is not None else DEFAULT_JOBS
    state = scheduler.state_snapshot() if scheduler is not None else {}
    running = bool(scheduler is not None and scheduler.status().get("status") == "running")
    identity = get_full_identity()
    install_id = str(identity.get("install_id") or "")
    today = _datetime.now().astimezone().date().isoformat()

    # Which host owns which job today. The scheduler records a refusal when another
    # host holds the row; the local ledger is read only when it already exists, so a
    # read cannot create one.
    claims = {
        str(job_id): str((record or {}).get("owner") or "")
        for job_id, record in (state.get("claims") or {}).items()
        if isinstance(record, dict) and record.get("day") == today
    }
    ledger_path = settings.data_dir / "ownership.db"
    if ledger_path.exists():
        try:
            claims.update(host_ledger.HostLedger(ledger_path).claims(today))
        except Exception as exc:  # noqa: BLE001 - a read-only view must not fail on this
            log_claims_failure(exc)
    claims = {job_id: owner for job_id, owner in claims.items() if owner}

    projection = maintenance_shadow.project(
        jobs,
        state=state,
        paused=not running,
        owner="inproc" if scheduler is not None else "none",
        host=plat.node(),
        session=installation.has_session(),
        installation=install_id,
        claims=claims,
    )

    supervisor = {"status": "not-configured", "base_url": ""}
    base_url = _os.environ.get("UCORE_CRONOVA_URL", "").strip()
    transport = installation.federation_record()
    if base_url:
        supervisor = await cronova_probe.probe(
            base_url,
            expected_version=cronova_probe.pinned_version(),
            transport=transport["transport"],
        )

    receipts = maintenance_shadow.summarise(days=7, installation=install_id)
    return {
        "schema": "ucore.ops/1",
        "installation": {
            "install_id": install_id,
            "host_id": installation.host_id(),
            "role": installation.role(),
            "host": plat.node(),
            "device_name": identity.get("device_name", ""),
            "authenticated": bool(identity.get("authenticated", False)),
        },
        # Derived, not hardcoded: the default transport keeps this True, and a
        # federated install says so rather than asserting a loopback it does not have.
        "loopback_only": transport["transport"] not in installation.FEDERATION_REMOTE_CHOICES,
        "federation": transport,
        "maintenance": projection,
        "supervisor": supervisor,
        "receipts": receipts,
        "cutover": maintenance_shadow.cutover_ready(receipts, nights=7),
    }


def log_claims_failure(exc: Exception) -> None:
    """A ledger read failure is worth a line, never a failed ops view."""
    import logging

    logging.getLogger(__name__).warning("Host ledger unreadable: %s", exc)


async def _local_ops_row(*, now=None) -> dict:
    """Build the local row from a fresh projection (``now`` is passed through)."""
    from app.services import host_fleet

    payload = await _local_ops_payload()
    return host_fleet.row_from_ops(
        plat.node(), payload, state=host_fleet.STATE_LOCAL, now=now
    )


async def ops_summary_handler(request: web.Request) -> web.Response:
    """GET /api/system/ops — one read-only view for the Snackbar Routines tab.

    Answers the three questions an operator has without opening a console: which
    installation is this, what does the maintenance clock owe today, and is the
    supervisor healthy. Nothing here admits work, and the supervisor probe is
    skipped unless a loopback URL is configured.
    """
    payload = await _local_ops_payload()
    payload["canon"] = canon_state()
    return web.json_response(payload)


async def hosts_handler(request: web.Request) -> web.Response:
    """GET /api/system/hosts — the fleet as read-only rows, local host first.

    Under the default transport this is one row and no network I/O: a loopback
    console has no peers to read. With a named transport each declared peer is read
    from its own ``/api/system/ops`` with a 2 s bound, and an unreachable peer keeps
    its last good row with the age attached rather than blocking the tab.
    """
    from app.services import host_fleet, installation

    transport = installation.federation_record()
    local = await _local_ops_row()
    fleet = await host_fleet.snapshot(local=local, transport=transport["transport"])
    return web.json_response({**fleet, "federation": transport})


def canon_state() -> dict:
    """Report which canon the product is serving, and whether it is behind.

    The published tree is what uKnowledge indexes, so "which canon is live" is a
    question with an answer: the commit recorded in ``PUBLISH.json``. The repository is
    where canon is authored; when the two differ, the product is serving an older canon
    and that is worth saying out loud rather than discovering through search results.
    """
    import json as _json
    import subprocess
    from pathlib import Path as _Path

    from app.knowledge.config import global_knowledge_root

    root = global_knowledge_root()
    state: dict = {
        "root": str(root),
        "published_commit": "",
        "published_at": "",
        "published_files": 0,
        "source_head": "",
        "drift": None,
    }

    index = root / "PUBLISH.json"
    if index.is_file():
        try:
            payload = _json.loads(index.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        state["published_commit"] = str(payload.get("source_commit") or "")
        state["published_at"] = str(payload.get("published_at") or "")
        state["published_files"] = int(payload.get("files") or 0)

    # The authoring repo is a sibling of the published tree by convention.
    repo = _Path("~/Code/global-knowledge").expanduser()
    if (repo / ".git").exists():
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=False,
        )
        if result.returncode == 0:
            state["source_head"] = result.stdout.strip()

    if state["published_commit"] and state["source_head"]:
        state["drift"] = state["published_commit"] != state["source_head"]
    return state


async def maintenance_shadow_handler(request: web.Request) -> web.Response:
    """POST /api/system/maintenance/shadow — project due jobs without running any.

    Evidence for the Cronova cutover: what a second dispatcher *would* have run,
    compared with what the in-process scheduler recorded. It cannot admit work —
    no skill is invoked and no state is written beyond the receipt line.
    """
    from app.services import maintenance_shadow
    from app.services.execution_authority import active_identity
    from app.services.maintenance_scheduler import (
        DEFAULT_JOBS,
        get_maintenance_scheduler,
    )

    identity = active_identity()
    if not identity.get("authenticated", True):
        return web.json_response({"error": "Authenticate a local profile to project maintenance"}, status=403)

    scheduler = get_maintenance_scheduler()
    jobs = scheduler.jobs if scheduler is not None else DEFAULT_JOBS
    state = scheduler.state_snapshot() if scheduler is not None else {}
    running = bool(scheduler is not None and scheduler.status().get("status") == "running")

    # A CMMint drone runs the same code with UCORE_HOST_ROLE=drone: no logged-in
    # session, so user-session jobs are ineligible rather than late.
    role = os.environ.get("UCORE_HOST_ROLE", "laptop").strip().lower()
    from app.services.installation import uid as installation_uid

    projection = maintenance_shadow.project(
        jobs,
        state=state,
        paused=not running,
        owner="inproc" if scheduler is not None else "none",
        host=plat.node() or role,
        session=role != "drone",
        installation=installation_uid(),
    )
    path = maintenance_shadow.record(projection)
    return web.json_response({**projection, "receipt": str(path)})


async def maintenance_shadow_receipts_handler(request: web.Request) -> web.Response:
    """GET /api/system/maintenance/shadow — agreement per day and every disagreement."""
    from app.services import maintenance_shadow

    try:
        days = int(request.query.get("days", "7"))
    except ValueError:
        return web.json_response({"error": "days must be an integer"}, status=400)
    return web.json_response(maintenance_shadow.summarise(days=days))


async def maintenance_status_handler(request: web.Request) -> web.Response:
    """Return maintenance scheduler status and last-run information."""
    from app.services.maintenance_scheduler import get_maintenance_scheduler

    scheduler = get_maintenance_scheduler()
    tray = _get_tray_state()
    if scheduler is None:
        return web.json_response(
            {
                "status": "unavailable",
                "reason": "scheduler not started",
                "tray": tray,
            },
            status=503,
        )
    return web.json_response(
        {"status": "ok", "tray": tray, **scheduler.status()},
    )


async def maintenance_run_handler(request: web.Request) -> web.Response:
    """Run one configured maintenance job with explicit local administrator approval."""
    from app.api.connections_api import profile
    from app.services.identity import get_full_identity
    from app.services.maintenance_scheduler import get_maintenance_scheduler

    owner = profile(request)
    identity = get_full_identity()
    role = str((identity.get("active_profile") or {}).get("role", ""))
    from app.services.human_roles import is_wizard
    if identity.get("active_profile_id") != owner or not is_wizard(role, authenticated=bool(identity.get("authenticated"))):
        raise web.HTTPForbidden(text="Only a local administrator can run maintenance routines.")
    if request.headers.get("x-ucore-confirm") != "true":
        return web.json_response({"error": "Confirm this one-time run first."}, status=409)
    scheduler = get_maintenance_scheduler()
    if scheduler is None:
        return web.json_response({"error": "Maintenance scheduler unavailable."}, status=503)
    try:
        outcome = await scheduler.run_once(request.match_info["skill_id"])
    except KeyError:
        return web.json_response({"error": "Routine not found."}, status=404)
    except RuntimeError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    result = outcome["result"]
    return web.json_response(
        {"success": bool(result.get("success")), "error": result.get("error")},
        status=200 if result.get("success") else 422,
    )


async def workflow_status_handler(request: web.Request) -> web.Response:
    """Return workflow surface status for Developer/System UI wiring."""
    from app.services.maintenance_scheduler import get_maintenance_scheduler
    from app.services.workflow_status import build_workflow_status

    scheduler = get_maintenance_scheduler()
    tray = _get_tray_state()
    maintenance = {"status": "unavailable", "tray": tray}
    if scheduler is not None:
        maintenance = {"status": "ok", "tray": tray, **scheduler.status()}
    return web.json_response(
        {"status": "ok", **build_workflow_status(maintenance=maintenance)},
    )


def _get_popcorn_status() -> str:
    tray = _get_tray_state()
    if tray["status"] == "running":
        return "running"
    return "stopped"
