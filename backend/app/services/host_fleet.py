"""The fleet as rows: this host always, peers only over a real transport.

Snackbar is the operator client for two runtimes. It needs one row per host with the
same three answers the single-host ops view gives: what the maintenance clock owes,
what the supervisor says, and how fresh the receipts are.

Two rules keep this honest:

* **The local row is the ops projection, not a second one.** ``row_from_ops`` is the
  only place an ops payload becomes a row, and ``_local_ops_row`` in the API layer
  feeds it the same payload ``/api/system/ops`` returns.
* **Loopback does no network I/O.** With the default transport there are no peers to
  read, so the endpoint returns one row. A federated read is bounded by a 2 s
  timeout, never raises, and falls back to the last good row with its age attached:
  stale data shows its age rather than blocking.

Read-only throughout. Nothing here triggers, restarts or admits anything.

Spec: docs/plans/CRONOVA_RUNTIME_SUPERVISION.md
Evidence: docs/handovers/CRONOVA_H6_DRONE_FEDERATION_2026-12-04.md
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from app.core.settings import settings
from app.services import installation

SCHEMA = "ucore.hosts/1"

#: A federated read is a courtesy, not a wait. Two seconds is the same bound the
#: Cronova probe uses, so one unreachable host cannot stall the Routines tab.
TIMEOUT = 2.0

#: The four verdicts the operator reads. ``due-now`` folds into ``agrees`` and the
#: remaining verdicts are not this panel's question.
VERDICT_KEYS = ("agrees", "owner-lagging", "blocked", "ineligible-here")

STATE_LOCAL = "local"
STATE_ONLINE = "online"
STATE_OFFLINE = "offline"


def config_path() -> Path:
    """Where the operator declares peers: ``$UDOS_HOME/config/hosts.json``."""
    return settings.udos_home / "config" / "hosts.json"


def cache_dir() -> Path:
    """Last good peer rows, one file per host, so an offline host keeps its age."""
    return settings.udos_home / "runtime" / "hosts"


def _cache_path(host: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", host).strip("_") or "host"
    return cache_dir() / f"{safe}.json"


def load_peers(path: Path | None = None) -> list[dict]:
    """Peers from ``hosts.json``; an unreadable file means no peers, not an error."""
    source = path or config_path()
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = payload.get("hosts") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    peers: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        host = str(row.get("host") or "").strip()
        if not host or host in seen:
            continue
        seen.add(host)
        peers.append(
            {
                "host": host,
                "base_url": str(row.get("base_url") or "").strip(),
                "role": str(row.get("role") or "").strip(),
                "cronova": row.get("cronova") if isinstance(row.get("cronova"), dict) else {},
            }
        )
    return peers


def age_seconds(as_of: str, now: datetime | None = None) -> int | None:
    """How old a row is, in seconds. ``None`` when there is no timestamp to trust."""
    if not as_of:
        return None
    try:
        stamp = datetime.fromisoformat(str(as_of))
    except ValueError:
        return None
    moment = now or datetime.now(UTC)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return max(0, int((moment - stamp).total_seconds()))


def row_from_ops(
    host: str,
    ops: dict,
    *,
    state: str = STATE_ONLINE,
    stale: bool = False,
    now: datetime | None = None,
) -> dict:
    """The single projection: one ``/api/system/ops`` payload, one host row.

    Local and peer rows come through here, so the panel cannot disagree with itself
    about what a verdict or a receipt means.
    """
    payload = ops if isinstance(ops, dict) else {}
    identity = payload.get("installation") or {}
    maintenance = payload.get("maintenance") or {}
    counts = maintenance.get("counts") or {}
    supervisor = payload.get("supervisor") or {}
    receipts = payload.get("receipts") or {}
    as_of = str(payload.get("at") or maintenance.get("at") or "")
    return {
        "host": str(host or ""),
        "installation": str(identity.get("install_id") or ""),
        "role": str(identity.get("role") or ""),
        "state": state,
        "as_of": as_of,
        "stale": bool(stale),
        "age_seconds": age_seconds(as_of, now),
        "maintenance": {
            "verdicts": {key: int(counts.get(key) or 0) for key in VERDICT_KEYS},
            "owner": str(maintenance.get("owner") or ""),
            "paused": bool(maintenance.get("paused")),
            # Which job-day belongs to which host. The panel names the owner rather
            # than reporting somebody else's work as this host lagging.
            "claims": {
                str(job_id): str(owner)
                for job_id, owner in (maintenance.get("claims") or {}).items()
                if str(owner)
            },
        },
        "supervisor": {
            "status": str(supervisor.get("status") or "unknown"),
            "pin_ok": bool(supervisor.get("pin_ok")),
            "version": str(supervisor.get("version") or ""),
            "reasons": [str(reason) for reason in (supervisor.get("reasons") or [])],
        },
        "receipts": {
            "last_receipt_at": str(receipts.get("last_receipt_at") or ""),
            "days": int(receipts.get("days") or 0),
            "clean": bool(receipts.get("clean")),
            "disagreements_total": int(receipts.get("disagreements_total") or 0),
        },
    }


def _read_cache(host: str) -> dict:
    try:
        payload = json.loads(_cache_path(host).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_cache(host: str, ops: dict, *, now: datetime) -> None:
    """Remember the last good row. A failed write is not a failed read."""
    path = _cache_path(host)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "host": host,
                    "as_of": str(ops.get("at") or ""),
                    "cached_at": now.astimezone(UTC).isoformat(),
                    "ops": ops,
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )
    except OSError:
        return


async def _fetch_ops(base_url: str, timeout: float, fetcher=None) -> dict | None:
    """GET a peer's ops projection. Bounded, read-only, never raises."""
    url = f"{str(base_url).rstrip('/')}/api/system/ops"
    if fetcher is None:
        return await _fetch_json(url, timeout)
    try:
        answer = await fetcher(url, timeout)
    except Exception:  # noqa: BLE001 - a down peer is data, not an exception
        return None
    if not isinstance(answer, dict) or not answer.get("ok"):
        return None
    payload = answer.get("payload")
    return payload if isinstance(payload, dict) else None


async def _fetch_json(url: str, timeout: float) -> dict | None:
    """GET a JSON document with aiohttp. Returns the payload or None."""
    from aiohttp import ClientSession, ClientTimeout

    try:
        async with ClientSession(timeout=ClientTimeout(total=timeout)) as session:
            async with session.get(url) as response:
                if not 200 <= response.status < 300:
                    return None
                payload = await response.json(content_type=None)
    except Exception:  # noqa: BLE001 - down, refused or timed out
        return None
    return payload if isinstance(payload, dict) else None


async def _peer_row(
    peer: dict,
    *,
    now: datetime,
    fetcher=None,
    timeout: float = TIMEOUT,
) -> dict:
    """One peer: live if it answers, otherwise its cached row with its age attached."""
    host = str(peer.get("host") or "").strip()
    base_url = str(peer.get("base_url") or "").strip()
    ops = await _fetch_ops(base_url, timeout, fetcher) if base_url else None
    if ops and isinstance(ops.get("installation"), dict):
        _write_cache(host, ops, now=now)
        return row_from_ops(host, ops, state=STATE_ONLINE, now=now)
    cached = _read_cache(host)
    if cached and isinstance(cached.get("ops"), dict):
        row = row_from_ops(host, cached["ops"], state=STATE_OFFLINE, stale=True, now=now)
        if cached.get("as_of"):
            row["as_of"] = str(cached["as_of"])
            row["age_seconds"] = age_seconds(row["as_of"], now)
        return row
    return row_from_ops(host, {}, state=STATE_OFFLINE, stale=True, now=now)



async def snapshot(
    *,
    local: dict,
    transport: str | None = None,
    now: datetime | None = None,
    fetcher=None,
    timeout: float = TIMEOUT,
    peers: list[dict] | None = None,
) -> dict:
    """The fleet view: the local row always, peers only when a transport exists.

    ``transport`` is passed in by the caller rather than read here, so the same
    record that answers "which transport did we choose" decides whether any network
    read happens at all.
    """
    moment = now or datetime.now(UTC)
    choice = (transport or installation.federation_transport()).strip().lower()
    federated = choice in installation.FEDERATION_REMOTE_CHOICES
    declared = (peers if peers is not None else load_peers()) if federated else []
    rows = [local]
    for peer in declared:
        rows.append(await _peer_row(peer, now=moment, fetcher=fetcher, timeout=timeout))
    return {
        "schema": SCHEMA,
        "at": moment.astimezone(UTC).isoformat(),
        "transport": choice,
        "requires_auth": federated,
        "hosts": rows,
    }
