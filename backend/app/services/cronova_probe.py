"""Read-only probe and registration contract for the Cronova supervisor.

Cronova owns one narrow job in uCore: it is the clock and dependency engine for
finite background work. It owns no authority — admission, grants, run ids and
receipts stay in uFlow, so this module may read Cronova and must never ask it to
do anything.

Two things live here:

* ``probe`` — liveness from ``/readyz``, plus fleet state from ``/api/overview``
  (dag count, recent activity, failing runs) and a comparison of the running
  version against the Depot pin. A drifted binary is ``degraded``, not ``up``:
  an unqualified version is exactly what the pin exists to prevent.
* ``service_entry`` — the service-registry stanza that lets the existing Popcorn
  "Services Health" item and ``/server?tab=services`` show Cronova. No new menu id
  is introduced: ``popcorn_menu.FIELDS`` is a closed four-item vocabulary and the
  native delegate renders only those ids.

``LOOPBACK`` is enforced rather than assumed. The console ships with
authentication disabled, so a non-loopback base URL would be an unauthenticated
scheduler console on the network. ``restart`` is deliberately absent from the
registry entry: uCore restarts only services with a reviewed recovery adapter, and
Cronova must drain and cancel first (milestone 4).

Spec: docs/plans/CRONOVA_RUNTIME_SUPERVISION.md
Evidence: docs/handovers/CRONOVA_MILESTONE1_2026-12-01.md
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

READY_PATH = "/readyz"
OVERVIEW_PATH = "/api/overview"
INFO_PATH = "/api/info"
DEFAULT_TIMEOUT = 2.0

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

PIN_ARTIFACT_ID = "cronova-v0.5.0-darwin-arm64"
PIN_SCHEMA = "ucore.cronova.pin/1"

STATUS_UP = "up"
STATUS_DEGRADED = "degraded"
STATUS_DOWN = "down"


class ProbeError(ValueError):
    """Raised when a Cronova endpoint is not usable under the runtime contract."""


def validate_base_url(base_url: str) -> str:
    """Return a normalised loopback base URL, or refuse it.

    The console is unauthenticated by default, so anything off-host is refused
    here rather than left to a deployment mistake.
    """
    parsed = urlparse((base_url or "").strip())
    if parsed.scheme != "http":
        raise ProbeError("Cronova must be probed over plain http on the loopback interface")
    host = (parsed.hostname or "").casefold()
    if host not in LOOPBACK_HOSTS:
        raise ProbeError(f"Cronova must bind loopback, not {host or 'an empty host'!r}")
    if not parsed.port:
        raise ProbeError("Cronova base URL needs an explicit port")
    return f"http://{parsed.hostname}:{parsed.port}"


def normalise_version(value: str) -> str:
    """Strip a leading ``v`` so ``v0.5.0`` and ``0.5.0`` compare equal."""
    return (value or "").strip().lstrip("vV")


def _depot_root() -> Path:
    import os

    override = os.environ.get("SONIC_DEPOT_ROOT", "").strip()
    return Path(override).expanduser() if override else Path("~/Code/Depot").expanduser()


def pinned_version(depot_root: Path | None = None, artifact_id: str = PIN_ARTIFACT_ID) -> str:
    """The version the Depot pin names, or '' when the artifact is not registered."""
    root = depot_root or _depot_root()
    manifest = root / "depot_manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    entry = data.get(artifact_id) if isinstance(data, dict) else None
    if not isinstance(entry, dict):
        return ""
    return str(entry.get("version", "") or "")


def _summarise_overview(payload: object) -> dict:
    """Dag count, recent activity and failing runs from the console overview."""
    if not isinstance(payload, dict):
        return {"dags": 0, "failing": 0, "activity": 0, "last_run": ""}
    dags = payload.get("dags")
    activity = payload.get("activity")
    dag_rows = dags if isinstance(dags, list) else []
    activity_rows = activity if isinstance(activity, list) else []
    failing = [row for row in activity_rows if isinstance(row, dict) and row.get("state") == "failed"]
    return {
        "dags": len(dag_rows),
        "failing": len(failing),
        "activity": len(activity_rows),
        "last_run": str(activity_rows[0].get("finished", "")) if activity_rows else "",
    }


async def probe(
    base_url: str,
    *,
    expected_version: str = "",
    timeout: float = DEFAULT_TIMEOUT,
    fetcher=None,
) -> dict:
    """Probe one Cronova instance. Read-only and bounded; never raises for a down service."""
    try:
        base = validate_base_url(base_url)
    except ProbeError as exc:
        return {
            "status": STATUS_DOWN,
            "base_url": base_url,
            "reasons": [str(exc)],
            "notes": [],
            "dags": 0,
            "failing": 0,
            "activity": 0,
            "last_run": "",
            "version": "",
            "expected_version": normalise_version(expected_version),
            "pin_ok": False,
            "executor": "",
            "auth_enabled": None,
        }

    if fetcher is None:
        fetcher = _fetch_json

    reasons: list[str] = []
    notes: list[str] = []
    ready = await fetcher(f"{base}{READY_PATH}", timeout)
    if ready is None:
        return {
            "status": STATUS_DOWN,
            "base_url": base,
            "reasons": ["no answer from /readyz"],
            "notes": [],
            "dags": 0,
            "failing": 0,
            "activity": 0,
            "last_run": "",
            "version": "",
            "expected_version": normalise_version(expected_version),
            "pin_ok": False,
            "executor": "",
            "auth_enabled": None,
        }
    if not ready.get("ok"):
        reasons.append(f"/readyz answered {ready.get('status')}")

    overview = await fetcher(f"{base}{OVERVIEW_PATH}", timeout)
    summary = _summarise_overview(overview.get("payload") if overview and overview.get("ok") else None)
    if not overview or not overview.get("ok"):
        reasons.append("/api/overview unavailable")

    info = await fetcher(f"{base}{INFO_PATH}", timeout)
    info_payload = info.get("payload") if info and info.get("ok") else None
    if not isinstance(info_payload, dict):
        info_payload = {}
    version = normalise_version(str(info_payload.get("version", "") or ""))
    executor = str(info_payload.get("executor", "") or "")
    auth_enabled = info_payload.get("auth_enabled")
    if not info or not info.get("ok"):
        reasons.append("/api/info unavailable")

    pin_ok = bool(expected_version) and version == normalise_version(expected_version)
    if expected_version and version and not pin_ok:
        reasons.append(f"version {version} drifted from pinned {expected_version}")
    if expected_version and not version:
        reasons.append("running version unknown; pin unverified")
    if executor and executor not in {"remote", "executor"}:
        notes.append(f"{executor} executor: running tasks are lost if the scheduler restarts")
    if auth_enabled is False:
        notes.append("console authentication disabled; loopback binding is load-bearing")

    if summary["failing"]:
        reasons.append(f"{summary['failing']} failing run(s)")

    status = STATUS_UP
    if not ready.get("ok") or not (overview and overview.get("ok")) or not pin_ok:
        status = STATUS_DEGRADED
    if not ready.get("ok"):
        status = STATUS_DOWN

    return {
        "status": status,
        "base_url": base,
        "reasons": reasons,
        "notes": notes,
        "dags": summary["dags"],
        "failing": summary["failing"],
        "activity": summary["activity"],
        "last_run": summary["last_run"],
        "version": version,
        "expected_version": normalise_version(expected_version),
        "pin_ok": pin_ok,
        "executor": executor,
        "auth_enabled": auth_enabled,
    }


async def _fetch_json(url: str, timeout: float) -> dict:
    """GET a JSON document. Returns {'ok','status','payload'}; never raises."""
    from aiohttp import ClientSession, ClientTimeout

    try:
        async with ClientSession(timeout=ClientTimeout(total=timeout)) as session:
            async with session.get(url) as response:
                ok = 200 <= response.status < 300
                payload = None
                if ok:
                    try:
                        payload = await response.json(content_type=None)
                    except Exception:  # noqa: BLE001 - a non-JSON 200 is still an answer
                        payload = None
                return {"ok": ok, "status": response.status, "payload": payload}
    except Exception:  # noqa: BLE001 - down, refused or timed out
        return None


def service_entry(base_url: str, *, description: str = "") -> dict:
    """Service-registry stanza for Cronova, in the shape ``load_service_registry`` reads.

    ``restart`` is intentionally absent: ``handle_restart_service`` allows only
    services uCore has a reviewed recovery adapter for, and Cronova must drain and
    cancel before any restart (milestone 4).
    """
    base = validate_base_url(base_url)
    parsed = urlparse(base)
    return {
        "id": "cronova",
        "name": "Cronova",
        "category": "system",
        "host": parsed.hostname,
        "port": int(parsed.port or 0),
        "health": {"path": READY_PATH},
        "probe": {"timeout_seconds": int(DEFAULT_TIMEOUT)},
        "description": description or "Background job supervisor (DAGs, retries, attempt logs)",
    }


def registration_contract() -> dict:
    """The rules a Cronova registration must satisfy. Evidence for the review."""
    return {
        "schema": "ucore.cronova.registration/1",
        "entry_id": "cronova",
        "loopback_only": sorted(LOOPBACK_HOSTS),
        "health_path": READY_PATH,
        "diagnostics_path": OVERVIEW_PATH,
        "pin_artifact": PIN_ARTIFACT_ID,
        "pin_behaviour": "a version that is not the pinned one is degraded, never up",
        "authority": "uFlow owns schedules, grants, run ids and receipts; Cronova owns the clock",
        "forbidden": [
            "a new popcorn menu id (popcorn_menu.FIELDS is a closed four-item vocabulary)",
            "restart from the service registry before milestone 4 drain and rollback",
            "triggering a run from Snackbar or the menu bar",
            "exposing the console beyond loopback while authentication is disabled",
        ],
        "surfaces": [
            "/server?tab=services (canonical service health)",
            "Popcorn Services Health item (existing id, no new menu entry)",
            "Snackbar Routines tab (read-only block)",
        ],
    }

