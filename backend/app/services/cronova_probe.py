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

import ipaddress
import json
from pathlib import Path
from urllib.parse import urlparse

from app.services import installation
from app.services.installation import TransportError

READY_PATH = "/readyz"
OVERVIEW_PATH = "/api/overview"
INFO_PATH = "/api/info"
RUNS_PATH = "/api/runs/{run_id}"
TASK_LOG_PATH = "/api/tasks/{task_id}/log"
DEFAULT_TIMEOUT = 2.0

# An attempt tail is a bounded courtesy, not a log viewer. Twenty lines is what
# fits in the Routines block before it stops being a summary.
TAIL_LINES = 20
TAIL_CHARS = 2000

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

#: Private overlay ranges a remote console may live in. A tailnet hands out
#: 100.64/10; WireGuard typically 10/8 or fd00::/8; a home LAN is 192.168/16. A
#: public address is never acceptable, whatever transport is declared, because the
#: transport is what confines the console and a public hostname is not confined.
OVERLAY_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fd00::/8")
)

PIN_ARTIFACT_ID = "cronova-v0.5.0-darwin-arm64"
PIN_SCHEMA = "ucore.cronova.pin/1"

STATUS_UP = "up"
STATUS_DEGRADED = "degraded"
STATUS_DOWN = "down"

#: The uCore console's default port, used when a host stanza does not say.
UCORE_PORT = 8484


class ProbeError(ValueError):
    """Raised when a Cronova endpoint is not usable under the runtime contract."""


def _is_overlay_host(host: str) -> bool:
    """Whether ``host`` is an IP inside a private overlay range.

    A hostname is not: DNS can resolve anywhere, and the point of the check is that
    the address itself cannot be reached from the public internet.
    """
    try:
        address = ipaddress.ip_address((host or "").strip())
    except ValueError:
        return False
    return any(address in network for network in OVERLAY_NETWORKS if network.version == address.version)


def _transport(transport: str | None) -> str:
    """The declared transport, defaulting to the recorded one (``loopback``)."""
    if transport:
        return str(transport).strip().lower()
    try:
        return installation.federation_transport()
    except TransportError:
        # An unreadable transport is not a licence to probe remotely.
        return installation.FEDERATION_DEFAULT


def validate_base_url(base_url: str, *, transport: str | None = None) -> str:
    """Return a normalised base URL this transport permits, or refuse it.

    Loopback is unchanged: the console ships with authentication disabled, so a
    same-host console is the default and remains the only place where auth may be
    absent. Off loopback the transport has to be named *and* the address has to sit
    inside a private overlay, because "loopback because auth is off" inverts the
    moment the console leaves the host.
    """
    choice = _transport(transport)
    if choice not in installation.FEDERATION_CHOICES:
        raise ProbeError(
            f"{installation.FEDERATION_ENV}={choice!r} is not a recorded transport"
        )
    parsed = urlparse((base_url or "").strip())
    if parsed.scheme != "http":
        raise ProbeError("Cronova must be probed over plain http inside a private transport")
    host = (parsed.hostname or "").casefold()
    if host in LOOPBACK_HOSTS:
        if not parsed.port:
            raise ProbeError("Cronova base URL needs an explicit port")
        return f"http://{parsed.hostname}:{parsed.port}"
    if choice not in installation.FEDERATION_REMOTE_CHOICES:
        raise ProbeError(
            f"Cronova must bind loopback, not {host or 'an empty host'!r}; "
            f"a remote console needs {installation.FEDERATION_ENV} set to one of "
            f"{', '.join(sorted(installation.FEDERATION_REMOTE_CHOICES))}"
        )
    if not _is_overlay_host(host):
        raise ProbeError(
            f"Cronova at {host!r} is not inside a private overlay; a public address is "
            "never acceptable, whatever transport is declared"
        )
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
    """Dag count, recent activity, failing runs and the next wakeup.

    ``next_wakeup`` is the console's own vocabulary — ``due``, ``in 1m``,
    ``paused`` — taken verbatim. Recomputing it from the cron expression would
    be a second clock disagreeing with the first, so this module never parses
    a schedule; it only reports what the supervisor says about itself.
    """
    empty = {
        "dags": 0,
        "failing": 0,
        "activity": 0,
        "last_run": "",
        "last_run_id": "",
        "next_wakeup": "",
        "latest_state": "",
        "failures": [],
    }
    if not isinstance(payload, dict):
        return empty
    dags = payload.get("dags")
    activity = payload.get("activity")
    dag_rows = [row for row in dags if isinstance(row, dict)] if isinstance(dags, list) else []
    activity_rows = activity if isinstance(activity, list) else []
    failing = [row for row in activity_rows if isinstance(row, dict) and row.get("state") == "failed"]
    wakeup = next((row for row in dag_rows if not row.get("paused")), dag_rows[0] if dag_rows else {})
    latest = activity_rows[0] if activity_rows and isinstance(activity_rows[0], dict) else {}
    return {
        "dags": len(dags) if isinstance(dags, list) else 0,
        "failing": len(failing),
        "activity": len(activity_rows),
        "last_run": str(latest.get("finished", "")),
        "last_run_id": str(latest.get("run_id", "")),
        "next_wakeup": str(wakeup.get("next_schedule", "") or ""),
        "latest_state": str(wakeup.get("latest_state", "") or latest.get("state", "") or ""),
        "failures": [
            {
                "dag_id": str(row.get("dag_id", "") or ""),
                "run_id": str(row.get("run_id", "") or ""),
                "finished": str(row.get("finished", "") or ""),
            }
            for row in failing
        ],
    }


def _tail(text: str, *, lines: int = TAIL_LINES, chars: int = TAIL_CHARS) -> str:
    """The last few lines of an attempt log, bounded on both axes."""
    kept = [line.rstrip() for line in (text or "").splitlines() if line.strip()][-lines:]
    return "\n".join(kept)[-chars:]


async def _read_attempt(base: str, run_id: str, fetcher, text_fetcher, timeout: float) -> dict:
    """Read the newest failed attempt: which task, which try, and its tail.

    Two bounded GETs, and only while something is failing. Nothing here can
    degrade the supervisor: an unreadable run or log leaves the attempt empty
    and adds no reason, because a missing tail is not a broken console.
    """
    from urllib.parse import quote

    if not run_id:
        return {}
    detail = await fetcher(f"{base}{RUNS_PATH.format(run_id=quote(run_id, safe=''))}", timeout)
    payload = detail.get("payload") if detail and detail.get("ok") else None
    tasks = payload.get("tasks") if isinstance(payload, dict) else None
    rows = [task for task in tasks if isinstance(task, dict)] if isinstance(tasks, list) else []
    if not rows:
        return {}
    chosen = next((row for row in rows if row.get("state") == "failed"), rows[0])

    task_ref = str(chosen.get("id", "") or "")
    text = ""
    if task_ref:
        log = await text_fetcher(f"{base}{TASK_LOG_PATH.format(task_id=quote(task_ref, safe=''))}", timeout)
        text = str(log.get("text", "") or "") if log and log.get("ok") else ""

    return {
        "task_id": str(chosen.get("task_id", "") or ""),
        "run_id": str(run_id),
        "try_number": int(chosen.get("try_number") or 0),
        "max_retries": int(chosen.get("max_retries") or 0),
        "state": str(chosen.get("state", "") or ""),
        "tail": _tail(text),
    }


async def probe(
    base_url: str,
    *,
    expected_version: str = "",
    timeout: float = DEFAULT_TIMEOUT,
    fetcher=None,
    text_fetcher=None,
    transport: str | None = None,
) -> dict:
    """Probe one Cronova instance. Read-only and bounded; never raises for a down service."""
    choice = _transport(transport)
    try:
        base = validate_base_url(base_url, transport=choice)
    except ProbeError as exc:
        return {
            "status": STATUS_DOWN,
            "base_url": base_url,
            "transport": choice,
            "reasons": [str(exc)],
            "notes": [],
            "dags": 0,
            "failing": 0,
            "activity": 0,
            "last_run": "",
            "last_run_id": "",
            "next_wakeup": "",
            "last_state": "",
            "failures": [],
            "attempt": {},
            "version": "",
            "expected_version": normalise_version(expected_version),
            "pin_ok": False,
            "executor": "",
            "auth_enabled": None,
        }

    if fetcher is None:
        fetcher = _fetch_json
        text_fetcher = _fetch_text
    elif text_fetcher is None:
        # An injected fetcher is a transport, not a JSON reader: it is expected to
        # answer both the JSON endpoints and the text/plain attempt log.
        text_fetcher = fetcher

    reasons: list[str] = []
    notes: list[str] = []
    ready = await fetcher(f"{base}{READY_PATH}", timeout)
    if ready is None:
        return {
            "status": STATUS_DOWN,
            "base_url": base,
            "transport": choice,
            "reasons": ["no answer from /readyz"],
            "notes": [],
            "dags": 0,
            "failing": 0,
            "activity": 0,
            "last_run": "",
            "last_run_id": "",
            "next_wakeup": "",
            "last_state": "",
            "failures": [],
            "attempt": {},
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
    # Off loopback the old doctrine inverts: an unauthenticated console is no longer
    # protected by the bind, so "auth is off" becomes a reason rather than a note.
    auth_degraded = auth_enabled is False and choice in installation.FEDERATION_REMOTE_CHOICES
    if auth_degraded:
        reasons.append(
            f"remote console has no authentication; the {choice} transport must confine it"
        )
    elif auth_enabled is False:
        notes.append("console authentication disabled; loopback binding is load-bearing")

    if summary["failing"]:
        reasons.append(f"{summary['failing']} failing run(s)")

    status = STATUS_UP
    if (
        not ready.get("ok")
        or not (overview and overview.get("ok"))
        or not pin_ok
        or auth_degraded
    ):
        status = STATUS_DEGRADED
    if not ready.get("ok"):
        status = STATUS_DOWN

    attempt: dict = {}
    if summary["failing"]:
        newest = summary["failures"][0]["run_id"] if summary["failures"] else ""
        attempt = await _read_attempt(base, newest or summary["last_run_id"], fetcher, text_fetcher, timeout)

    return {
        "status": status,
        "base_url": base,
        "transport": choice,
        "reasons": reasons,
        "notes": notes,
        "dags": summary["dags"],
        "failing": summary["failing"],
        "activity": summary["activity"],
        "last_run": summary["last_run"],
        "last_run_id": summary["last_run_id"],
        "next_wakeup": summary["next_wakeup"],
        "last_state": summary["latest_state"],
        "failures": summary["failures"],
        "attempt": attempt,
        "version": version,
        "expected_version": normalise_version(expected_version),
        "pin_ok": pin_ok,
        "executor": executor,
        "auth_enabled": auth_enabled,
    }


async def _fetch_text(url: str, timeout: float) -> dict:
    """GET a plain-text document. Returns {'ok','status','text'}; never raises.

    The attempt log endpoint answers ``text/plain``, so the JSON reader would
    quietly return an empty payload for a perfectly good response.
    """
    from aiohttp import ClientSession, ClientTimeout

    try:
        async with ClientSession(timeout=ClientTimeout(total=timeout)) as session:
            async with session.get(url) as response:
                ok = 200 <= response.status < 300
                text = await response.text(errors="replace") if ok else ""
                return {"ok": ok, "status": response.status, "text": text}
    except Exception:  # noqa: BLE001 - down, refused or timed out
        return None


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


def host_service_entry(row: dict) -> dict:
    """Service-registry stanza for one uCore host, in the shape ``load_service_registry`` reads.

    The Popcorn "Services Health" item already counts ``downServices``, so listing
    each host as a stanza makes the existing item show the down count without a new
    menu id and without a trigger path.

    ``restart`` is absent for the same reason as ``service_entry``: uCore restarts
    only services with a reviewed recovery adapter, and a federated host is not this
    host's process to restart.
    """
    payload = row if isinstance(row, dict) else {}
    host = str(payload.get("host", "") or "").strip()
    if not host:
        raise ProbeError("a host service entry needs a host identity")
    port = int(payload.get("port") or 0)
    if not port:
        try:
            port = int(urlparse(str(payload.get("base_url", "") or "")).port or 0)
        except ValueError:
            port = 0
    return {
        "id": f"ucore-{host}",
        "name": f"uCore · {host}",
        "category": "system",
        "host": host,
        "port": port or UCORE_PORT,
        "health": {"path": "/api/health"},
        "probe": {"timeout_seconds": int(DEFAULT_TIMEOUT)},
        "description": f"uCore console on {host}",
    }


def registration_contract() -> dict:
    """The rules a Cronova registration must satisfy. Evidence for the review."""
    transport = installation.federation_record()
    return {
        "schema": "ucore.cronova.registration/1",
        "entry_id": "cronova",
        "loopback_only": sorted(LOOPBACK_HOSTS),
        "transport": transport["transport"],
        "transport_source": transport["source"],
        "transport_requires_auth": transport["requires_auth"],
        "transport_doctrine": transport["doctrine"],
        "off_loopback": "only inside a private overlay, and only with an authenticated console",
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

