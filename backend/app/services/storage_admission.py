"""Storage admission — one health snapshot and reservation gate.

Host metrics, Vault preservation status and provider quotas stay separate.
Capacity is resolved on the actual target and staging volumes; reservations
stop concurrent writers oversubscribing the same device.

Spec: docs/plans/VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md
("System health and resource budget").
"""
from __future__ import annotations

import json
import logging
import os
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from app.core.settings import settings

log = logging.getLogger("ucore.storage_admission")

SNAPSHOT_SCHEMA = "ucore.storage.snapshot/1"
RESERVATION_SCHEMA = "ucore.storage.reservations/1"
DEFAULT_MARGIN_BYTES = 64 * 1024 * 1024

_LOCKS_LOCK = threading.Lock()
_LOCKS: dict[str, threading.Lock] = {}


class AdmissionBlocked(Exception):
    """A reservation could not be granted; the decision explains why."""

    def __init__(self, decision: "AdmissionDecision") -> None:
        super().__init__(decision.binding_constraint or "blocked")
        self.decision = decision


@dataclass(frozen=True)
class VolumeReading:
    key: str
    path: str
    state: str  # "ok" | "unmounted" | "unreadable"
    total_bytes: int = 0
    free_bytes: int = 0
    device: int | None = None
    observed_at: float = 0.0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Reservation:
    id: str
    key: str
    path: str
    bytes: int
    device: int | None
    created_at: float
    expires_at: float
    pid: int
    purpose: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Reservation":
        return cls(**{name: value[name] for name in cls.__dataclass_fields__ if name in value})


def _pool_key(reading: VolumeReading) -> str:
    if reading.device is not None:
        return f"device:{reading.device}"
    return f"path:{reading.path}"


def _pool_from_device(device: int | None, key: str) -> str:
    return f"device:{device}" if device is not None else f"path:{key}"


def measure_tree_bytes(root: Path) -> int:
    """Sum apparent file sizes without following symlinks."""
    total = 0
    if not root.exists():
        return 0
    for current_root, _dirs, files in os.walk(root, followlinks=False):
        for name in files:
            item = Path(current_root) / name
            try:
                if item.is_symlink():
                    continue
                total += item.lstat().st_size
            except OSError:
                continue
    return total


def _default_probe(path: Path) -> tuple[int, int]:
    import shutil

    usage = shutil.disk_usage(path)
    return usage.total, usage.free


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True
@dataclass
class StorageSnapshot:
    status: str  # "ready" | "constrained" | "blocked"
    binding_constraint: str | None
    reasons: list[dict[str, Any]] = field(default_factory=list)
    volumes: dict[str, VolumeReading] = field(default_factory=dict)
    reserve_bytes: int = 0
    quota_bytes: int = 0
    vault_used_bytes: int = 0
    trash_bytes: int = 0
    projected_peak_bytes: int = 0
    staging_bytes: int = 0
    write_queue_depth: int = 0
    active_reservations: list[Reservation] = field(default_factory=list)
    stale: bool = False
    freshness_seconds: float = 0.0
    recovery: dict[str, Any] = field(default_factory=dict)
    unsupported: list[str] = field(default_factory=list)
    schema: str = SNAPSHOT_SCHEMA

    def pool_available(self) -> dict[str, int]:
        """Available bytes per device pool after reserve and reservations."""
        pools: dict[str, dict[str, int]] = {}
        for reading in self.volumes.values():
            key = _pool_key(reading)
            entry = pools.setdefault(key, {"free": reading.free_bytes, "reserved": 0})
            entry["free"] = min(entry["free"], reading.free_bytes)
        for reservation in self.active_reservations:
            key = _pool_from_device(reservation.device, reservation.key)
            entry = pools.setdefault(key, {"free": 0, "reserved": 0})
            entry["reserved"] += reservation.bytes
        return {
            key: max(0, entry["free"] - self.reserve_bytes - entry["reserved"])
            for key, entry in pools.items()
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "status": self.status,
            "binding_constraint": self.binding_constraint,
            "reasons": self.reasons,
            "volumes": {key: value.to_dict() for key, value in self.volumes.items()},
            "reserve_bytes": self.reserve_bytes,
            "quota_bytes": self.quota_bytes,
            "vault_used_bytes": self.vault_used_bytes,
            "trash_bytes": self.trash_bytes,
            "projected_peak_bytes": self.projected_peak_bytes,
            "staging_bytes": self.staging_bytes,
            "write_queue_depth": self.write_queue_depth,
            "active_reservations": [item.to_dict() for item in self.active_reservations],
            "stale": self.stale,
            "freshness_seconds": round(self.freshness_seconds, 3),
            "recovery": self.recovery,
            "unsupported": self.unsupported,
        }


@dataclass
class AdmissionDecision:
    allowed: bool
    snapshot: StorageSnapshot
    reservations: list[Reservation] = field(default_factory=list)
    reasons: list[dict[str, Any]] = field(default_factory=list)
    fallback: list[dict[str, Any]] = field(default_factory=list)
    read_only_allowed: bool = True
    schema: str = "ucore.storage.admission/1"

    @property
    def binding_constraint(self) -> str | None:
        return self.snapshot.binding_constraint

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "allowed": self.allowed,
            "binding_constraint": self.binding_constraint,
            "reasons": self.reasons,
            "reservations": [item.to_dict() for item in self.reservations],
            "fallback": self.fallback,
            "read_only_allowed": self.read_only_allowed,
            "snapshot": self.snapshot.to_dict(),
        }


def fallback_plan(snapshot: StorageSnapshot) -> list[dict[str, Any]]:
    """Ordered preservation-safe fallback: rebuildable work first, destructive last."""
    if snapshot.status == "ready":
        return []
    plan: list[dict[str, Any]] = [
        {"action": "evict", "target": "vault-history-index", "reason": "rebuildable"},
        {"action": "reduce_batch", "target": "staging"},
        {"action": "defer", "target": "nonurgent"},
    ]
    if snapshot.status == "blocked":
        plan.append(
            {
                "action": "block_destructive",
                "target": "capture,restore,cleanup",
                "reason": snapshot.binding_constraint,
            }
        )
    plan.append(
        {
            "action": "refuse_prune",
            "target": "pinned,unverified-originals,recovery-copies",
            "reason": "preservation",
        }
    )
    return plan

class StorageAdmission:
    """Snapshot and reservation authority shared by surfaces and uFlow."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] | None = None,
        probe: Callable[[Path], tuple[int, int]] | None = None,
        reservations_path: Path | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC).timestamp())
        self._probe = probe or _default_probe
        self._reservations_path = reservations_path
        self._readings: dict[str, VolumeReading] = {}

    # ── configuration resolved at call time (tests monkeypatch settings) ──
    @property
    def reservations_path(self) -> Path:
        if self._reservations_path is not None:
            return self._reservations_path
        return Path(settings.udos_home) / "runtime" / "storage" / "reservations.json"

    @property
    def reserve_bytes(self) -> int:
        return max(0, int(settings.storage_reserve_bytes))

    @property
    def staging_limit_bytes(self) -> int:
        return max(0, int(settings.storage_max_staging_bytes))

    @property
    def max_concurrent(self) -> int:
        return max(1, int(settings.storage_max_concurrent_writes))

    @property
    def metric_ttl(self) -> float:
        return max(0.0, float(settings.storage_metric_ttl_seconds))

    @property
    def reservation_ttl(self) -> float:
        return max(1.0, float(settings.storage_reservation_ttl_seconds))

    # ── volume readings ──────────────────────────────────────────────────
    def read_volume(self, key: str, path: Path | str, *, refresh: bool = True) -> VolumeReading:
        resolved = Path(path).expanduser()
        now = self._clock()
        cached = self._readings.get(key)
        if not refresh and cached is not None and cached.path == str(resolved):
            return cached
        try:
            if not resolved.is_dir():
                reading = VolumeReading(
                    key=key, path=str(resolved), state="unmounted",
                    observed_at=now, error="path missing",
                )
            elif not os.access(resolved, os.W_OK):
                reading = VolumeReading(
                    key=key, path=str(resolved), state="unreadable",
                    observed_at=now, error="path not writable",
                )
            else:
                total, free = self._probe(resolved)
                reading = VolumeReading(
                    key=key, path=str(resolved), state="ok",
                    total_bytes=int(total), free_bytes=int(free),
                    device=resolved.stat().st_dev, observed_at=now,
                )
        except (OSError, ValueError) as exc:
            if cached is not None and cached.path == str(resolved) and cached.state == "ok":
                # Keep the last good reading; its age makes it stale, not valid.
                reading = cached
                log.warning("Capacity probe failed for %s; using cached reading: %s", resolved, exc)
            else:
                reading = VolumeReading(
                    key=key, path=str(resolved), state="unreadable",
                    observed_at=now, error=str(exc),
                )
        self._readings[key] = reading
        return reading

    # ── snapshot ─────────────────────────────────────────────────────────
    def snapshot(
        self,
        *,
        target: Path | str,
        staging: Path | str | None = None,
        projected_peak_bytes: int = 0,
        staging_bytes: int = 0,
        write_queue_depth: int = 0,
        vault_used_bytes: int | None = None,
        trash_path: Path | str | None = None,
        recovery: dict[str, Any] | None = None,
        unsupported: Iterable[str] = (),
        refresh: bool = True,
        now: float | None = None,
    ) -> StorageSnapshot:
        moment = self._clock() if now is None else now
        volumes = {"target": self.read_volume("target", target, refresh=refresh)}
        if staging is not None:
            volumes["staging"] = self.read_volume("staging", staging, refresh=refresh)

        freshness = max(
            (max(0.0, moment - reading.observed_at) for reading in volumes.values()),
            default=0.0,
        )
        stale = any(
            reading.state == "ok" and (moment - reading.observed_at) > self.metric_ttl
            for reading in volumes.values()
        )
        trash_bytes = measure_tree_bytes(Path(trash_path).expanduser()) if trash_path else 0
        snapshot = StorageSnapshot(
            status="ready",
            binding_constraint=None,
            volumes=volumes,
            reserve_bytes=self.reserve_bytes,
            quota_bytes=max(0, int(settings.vault_quota_bytes)),
            vault_used_bytes=int(vault_used_bytes or 0),
            trash_bytes=trash_bytes,
            projected_peak_bytes=max(0, int(projected_peak_bytes)),
            staging_bytes=max(0, int(staging_bytes)),
            write_queue_depth=max(0, int(write_queue_depth)),
            active_reservations=self.active_reservations(now=moment),
            stale=stale,
            freshness_seconds=freshness,
            recovery=dict(recovery or {}),
            unsupported=list(unsupported),
        )
        snapshot.status, snapshot.binding_constraint, snapshot.reasons = self._evaluate(snapshot)
        return snapshot

    def _evaluate(
        self, snapshot: StorageSnapshot
    ) -> tuple[str, str | None, list[dict[str, Any]]]:
        reasons: list[dict[str, Any]] = []

        def block(code: str, detail: str) -> tuple[str, str, list[dict[str, Any]]]:
            reasons.append({"code": code, "detail": detail, "severity": "block"})
            return "blocked", code, reasons

        for reading in snapshot.volumes.values():
            if reading.state != "ok":
                return block(
                    f"{reading.state}:{reading.key}",
                    f"{reading.key} volume {reading.path} is {reading.state}: {reading.error}",
                )

        stale_keys = [
            reading.key
            for reading in snapshot.volumes.values()
            if reading.state == "ok"
            and (self._clock() - reading.observed_at) > self.metric_ttl
        ]
        if stale_keys:
            return block(
                f"stale_metrics:{stale_keys[0]}",
                "capacity metrics are stale for " + ", ".join(sorted(stale_keys)),
            )

        if snapshot.staging_bytes > self.staging_limit_bytes:
            return block(
                "staging_limit",
                f"staging peak {snapshot.staging_bytes} exceeds limit {self.staging_limit_bytes}",
            )

        occupied = snapshot.vault_used_bytes + snapshot.trash_bytes + snapshot.projected_peak_bytes
        if snapshot.quota_bytes and occupied > snapshot.quota_bytes:
            return block(
                "quota",
                f"projected Vault occupancy {occupied} exceeds quota {snapshot.quota_bytes}",
            )

        pools = snapshot.pool_available()
        needed: dict[str, int] = {
            _pool_key(snapshot.volumes["target"]): snapshot.projected_peak_bytes,
        }
        if "staging" in snapshot.volumes:
            staging_pool = _pool_key(snapshot.volumes["staging"])
            needed[staging_pool] = max(needed.get(staging_pool, 0), snapshot.projected_peak_bytes)

        for pool, required in needed.items():
            available = pools.get(pool, 0)
            if available < required:
                reserved = sum(
                    item.bytes
                    for item in snapshot.active_reservations
                    if _pool_from_device(item.device, item.key) == pool
                )
                code = f"reservations:{pool}" if reserved else f"free_space:{pool}"
                return block(
                    code, f"{pool} has {available} bytes available for {required} required"
                )

        margin = max(DEFAULT_MARGIN_BYTES, snapshot.reserve_bytes // 5)
        for pool, required in needed.items():
            if pools.get(pool, 0) - required < margin:
                reasons.append(
                    {
                        "code": f"low_margin:{pool}",
                        "detail": f"{pool} would drop below the safety margin after the write",
                        "severity": "warn",
                    }
                )
                return "constrained", f"low_margin:{pool}", reasons

        return "ready", None, reasons

    # ── reservations ─────────────────────────────────────────────────────
    def active_reservations(self, *, now: float | None = None) -> list[Reservation]:
        moment = self._clock() if now is None else now
        active: list[Reservation] = []
        for raw in self._load_registry():
            try:
                reservation = Reservation.from_dict(raw)
            except (KeyError, TypeError):
                continue
            if reservation.expires_at <= moment or not _pid_alive(reservation.pid):
                continue
            active.append(reservation)
        return active

    def release(self, reservation_id: str) -> bool:
        with self._registry_lock():
            registry = self._load_registry()
            kept = [item for item in registry if item.get("id") != reservation_id]
            if len(kept) == len(registry):
                return False
            self._save_registry(kept)
            return True

    def reap(self) -> int:
        with self._registry_lock():
            now = self._clock()
            registry = self._load_registry()
            kept = [item for item in registry if _alive_raw(item, now)]
            removed = len(registry) - len(kept)
            if removed:
                self._save_registry(kept)
            return removed

    @contextmanager
    def hold(self, **kwargs: Any):
        decision = self.admit(**kwargs)
        if not decision.allowed:
            raise AdmissionBlocked(decision)
        try:
            yield decision
        finally:
            for reservation in decision.reservations:
                self.release(reservation.id)

    def admit(
        self,
        *,
        target: Path | str,
        projected_peak_bytes: int,
        staging: Path | str | None = None,
        staging_bytes: int = 0,
        purpose: str = "",
        vault_used_bytes: int | None = None,
        trash_path: Path | str | None = None,
        recovery: dict[str, Any] | None = None,
        unsupported: Iterable[str] = (),
        reserve: bool = True,
        now: float | None = None,
    ) -> AdmissionDecision:
        moment = self._clock() if now is None else now
        snapshot_args: dict[str, Any] = {
            "target": target,
            "staging": staging,
            "projected_peak_bytes": projected_peak_bytes,
            "staging_bytes": staging_bytes,
            "vault_used_bytes": vault_used_bytes,
            "trash_path": trash_path,
            "recovery": recovery,
            "unsupported": unsupported,
            "now": moment,
        }
        snapshot = self.snapshot(**snapshot_args)
        if snapshot.status == "blocked":
            return self._denied(snapshot)
        if not reserve:
            return AdmissionDecision(allowed=True, snapshot=snapshot, reasons=snapshot.reasons)

        with self._registry_lock():
            fresh = self.snapshot(**snapshot_args)
            if len(fresh.active_reservations) >= self.max_concurrent:
                fresh.status = "blocked"
                fresh.binding_constraint = "concurrency_limit"
                fresh.reasons.append(
                    {
                        "code": "concurrency_limit",
                        "detail": (
                            f"{len(fresh.active_reservations)} write reservations already active"
                        ),
                        "severity": "block",
                    }
                )
                return self._denied(fresh)
            if fresh.status == "blocked":
                return self._denied(fresh)

            target_reading = fresh.volumes["target"]
            target_bytes = projected_peak_bytes - min(staging_bytes, projected_peak_bytes)
            created = [
                self._reserve_locked("target", target_reading, target_bytes, purpose, moment)
            ]
            if "staging" in fresh.volumes:
                staging_reading = fresh.volumes["staging"]
                if staging_reading.device != target_reading.device:
                    created.append(
                        self._reserve_locked(
                            "staging", staging_reading, staging_bytes, purpose, moment
                        )
                    )
            return AdmissionDecision(
                allowed=True,
                snapshot=fresh,
                reservations=created,
                reasons=fresh.reasons,
            )

    def _reserve_locked(
        self,
        key: str,
        reading: VolumeReading,
        bytes_: int,
        purpose: str,
        moment: float,
    ) -> Reservation:
        registry = [item for item in self._load_registry() if _alive_raw(item, moment)]
        reservation = Reservation(
            id=f"res-{int(moment * 1000)}-{os.getpid()}-{key}-{len(registry)}",
            key=key,
            path=reading.path,
            bytes=max(0, int(bytes_)),
            device=reading.device,
            created_at=moment,
            expires_at=moment + self.reservation_ttl,
            pid=os.getpid(),
            purpose=purpose,
        )
        registry.append(reservation.to_dict())
        self._save_registry(registry)
        return reservation

    def _denied(self, snapshot: StorageSnapshot) -> AdmissionDecision:
        return AdmissionDecision(
            allowed=False,
            snapshot=snapshot,
            reasons=list(snapshot.reasons),
            fallback=fallback_plan(snapshot),
        )


    # ── registry persistence ─────────────────────────────────────────────
    def _load_registry(self) -> list[dict[str, Any]]:
        path = self.reservations_path
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Ignoring unreadable reservation registry %s", path)
            return []
        items = data.get("reservations") if isinstance(data, dict) else None
        return items if isinstance(items, list) else []

    def _save_registry(self, items: list[dict[str, Any]]) -> None:
        path = self.reservations_path
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"schema": RESERVATION_SCHEMA, "reservations": items},
            indent=2,
            sort_keys=True,
        )
        temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temp.write_text(payload, encoding="utf-8")
        os.replace(temp, path)

    @contextmanager
    def _registry_lock(self):
        path = str(self.reservations_path)
        with _LOCKS_LOCK:
            lock = _LOCKS.setdefault(path, threading.Lock())
        with lock:
            path_obj = self.reservations_path
            path_obj.parent.mkdir(parents=True, exist_ok=True)
            lock_file = path_obj.with_suffix(".lock")
            handle = lock_file.open("a+")
            try:
                try:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                except (ImportError, OSError):
                    pass
                yield
            finally:
                try:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except (ImportError, OSError):
                    pass
                handle.close()


def _alive_raw(raw: dict[str, Any], now: float) -> bool:
    try:
        expires = float(raw.get("expires_at", 0))
        pid = int(raw.get("pid", 0))
    except (TypeError, ValueError):
        return False
    return expires > now and _pid_alive(pid)
