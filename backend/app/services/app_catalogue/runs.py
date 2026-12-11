"""Durable app-run jobs — SQLite store + single-flight worker (A02/C05 S3).

Mirrors ``RoundtableQueue``/``ModelDownloadQueue``: SQLite under
``$UDOS_HOME/runtime/apps/app-runs.db`` (removal = delete that visible file),
one run at a time, explicit retry only (attempts cap 3), depth cap 20.
Runs execute reviewed catalogue applications in isolated containers via
``runner``; inputs are staged copies hashed into the run dir and mounted
``ro``, outputs land in the run dir only (A03 adopts them later). A restart
never silently re-runs a mutating ``running`` job: leftovers are reaped and
marked ``failed``; ``queued`` jobs resume. ``mission_id`` is explicit-only
(UUID validated at the API), preserved across retry/cancel/restart.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import sqlite3
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.artifact_store import is_within, sha256_file, write_json_atomic
from app.core.settings import settings

log = logging.getLogger("ucore.app_runs")

MAX_ATTEMPTS = 3
QUEUE_DEPTH_CAP = 20
TERMINAL = ("completed", "failed", "cancelled", "timed_out")
ACTIVE = ("queued", "preparing", "running", "cancelling")
RECEIPT_NAME = "receipt.json"
RUNS_SCHEMA = "ucore-app-run/1"

SCHEMA = """
CREATE TABLE IF NOT EXISTS app_runs (
    id TEXT PRIMARY KEY,
    app_id TEXT NOT NULL,
    title TEXT NOT NULL,
    image TEXT NOT NULL,
    entrypoint TEXT NOT NULL,
    mounts TEXT DEFAULT '[]',
    inputs TEXT DEFAULT '[]',
    network TEXT DEFAULT 'none',
    credentials TEXT DEFAULT '[]',
    limits TEXT DEFAULT '{}',
    state TEXT DEFAULT 'queued',
    exit_code INTEGER,
    container_id TEXT,
    container_name TEXT,
    error TEXT,
    attempts INTEGER DEFAULT 0,
    mission_id TEXT,
    created TEXT NOT NULL,
    started TEXT,
    updated TEXT,
    completed TEXT
);
CREATE INDEX IF NOT EXISTS idx_appruns_state ON app_runs(state);
CREATE INDEX IF NOT EXISTS idx_appruns_app ON app_runs(app_id);
CREATE INDEX IF NOT EXISTS idx_appruns_mission ON app_runs(mission_id);
"""


class AppRunRefused(ValueError):
    """Preflight refused a run before any process started (API maps to 409)."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def runs_db_path() -> Path:
    return Path(settings.udos_home) / "runtime" / "apps" / "app-runs.db"


def runs_root() -> Path:
    return Path(settings.udos_home) / "runtime" / "apps" / "runs"


def run_dir(run_id: str) -> Path:
    return runs_root() / run_id


def _ensure_container_writable(directory: Path, *, writable: bool = True) -> None:
    """Ensure a bind-mounted run dir is accessible to the container user.

    Containers run as the host uid (``runner.host_user``) on Linux; on
    restrictive-umask hosts (``umask 077``) the staged dirs get no group/
    other bits by default, so grant them explicitly (and traverse up to the
    runs root). Input mounts stay ``readonly`` at the Docker layer
    regardless of host mode.
    """
    directory.mkdir(parents=True, exist_ok=True)
    root = runs_root()
    for path in (directory, *directory.parents):
        try:
            path.chmod(0o777 if writable and path == directory else 0o755)
        except OSError:
            pass
        if path == root:
            break


def _loads(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback
    return parsed


def job_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Full run record for the API/panel (secret names only, never values)."""
    keys = row.keys()
    receipt = None
    try:
        receipt_path = run_dir(row["id"]) / RECEIPT_NAME
        if receipt_path.is_file():
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        receipt = None
    return {
        "id": row["id"], "source_id": row["id"], "kind": "app-run",
        "app_id": row["app_id"], "title": row["title"],
        "image": row["image"], "entrypoint": _loads(row["entrypoint"], []),
        "mounts": _loads(row["mounts"], []), "inputs": _loads(row["inputs"], []),
        "network": row["network"], "credentials": _loads(row["credentials"], []),
        "limits": _loads(row["limits"], {}),
        "state": row["state"], "exit_code": row["exit_code"] if "exit_code" in keys else None,
        "container_id": row["container_id"] if "container_id" in keys else None,
        "container_name": row["container_name"] if "container_name" in keys else None,
        "error": row["error"], "attempts": row["attempts"],
        "mission_id": row["mission_id"] if "mission_id" in keys else None,
        "created": row["created"], "started": row["started"],
        "updated": row["updated"], "completed": row["completed"],
        "receipt": receipt,
        "outputs": (receipt or {}).get("outputs", []),
    }

def _hash_tree(directory: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not directory.is_dir():
        return rows
    for path in sorted(directory.rglob("*")):
        if path.is_file() and not path.is_symlink():
            rows.append({"path": str(path.relative_to(directory)), "sha256": sha256_file(path), "bytes": path.stat().st_size})
    return rows


def _guarded_input_roots() -> list[tuple[str, Path]]:
    guarded: list[tuple[str, Path]] = [
        ("the repository", Path(__file__).resolve().parents[4]),
    ]
    try:
        from app.core.canon_guard import canon_roots

        for index, root in enumerate(canon_roots()):
            guarded.append((f"Layer 0 canon #{index + 1}", Path(root).expanduser()))
    except Exception:  # noqa: BLE001 - canon roots are best-effort defence in depth
        pass
    guarded.append(("the secrets directory", Path(settings.secrets_dir).expanduser()))
    guarded.append(("the home directory", Path.home()))
    return guarded


def resolve_allowed_input_roots() -> list[Path]:
    roots = [x.expanduser() for x in (Path(settings.vault_root), Path(settings.shared_vault_root), runs_root())]
    return roots


def validate_input_path(raw: Any, *, app_id: str) -> Path:
    """Resolve one caller-named input file inside an allowed root."""
    if not isinstance(raw, str) or not raw.strip():
        raise AppRunRefused(f"{app_id}: each input must be a non-empty path string")
    raw_path = Path(raw).expanduser()
    if raw_path.is_symlink():
        raise AppRunRefused(f"{app_id}: input {raw_path} is a symlink; refusing to follow it")
    candidate = raw_path.resolve()
    if candidate.is_symlink():
        raise AppRunRefused(f"{app_id}: input {candidate} is a symlink; refusing to follow it")
    for label, root in _guarded_input_roots():
        if is_within(candidate, root) and not any(is_within(candidate, allowed) for allowed in resolve_allowed_input_roots()):
            raise AppRunRefused(f"{app_id}: input {candidate} is inside {label}; inputs must live in Vault, Shared, or run staging")
    allowed = resolve_allowed_input_roots()
    if not any(is_within(candidate, root) for root in allowed):
        allowed_text = ", ".join(str(r) for r in allowed)
        raise AppRunRefused(f"{app_id}: input {candidate} is outside the allowed roots ({allowed_text})")
    if not candidate.is_file():
        raise AppRunRefused(f"{app_id}: input {candidate} is not a readable file")
    return candidate


def _stage_inputs(run_id: str, inputs: list[dict[str, Any]]) -> Path:
    """Copy inputs into <run>/input/<mount>, hashing what was staged."""
    staging = run_dir(run_id) / "input"
    _ensure_container_writable(staging, writable=False)
    # Every declared mount gets its host dir even with no files, so Docker
    # never sees a missing bind source (Docker would create one as root).
    for item in inputs:
        source = Path(item["source"])
        mount_name = str(item["mount"])
        target_dir = staging / mount_name
        _ensure_container_writable(target_dir, writable=False)
        destination = target_dir / source.name
        data = source.read_bytes()
        destination.write_bytes(data)
        item["staged_path"] = str(destination)
        item["staged_sha256"] = hashlib.sha256(data).hexdigest()
        item["staged_bytes"] = len(data)
    return staging


def _tree_bytes(directory: Path) -> int:
    if not directory.is_dir():
        return 0
    total = 0
    for path in directory.rglob("*"):
        if path.is_file():
            total += path.stat().st_size
    return total


def _receipt(run: dict[str, Any], *, state: str, exit_code: int | None,
             outputs: list[dict[str, Any]], error: str | None,
             container_id: str | None, log_truncated: bool) -> dict[str, Any]:
    return {
        "schema": RUNS_SCHEMA,
        "run_id": run["id"],
        "app_id": run["app_id"],
        "title": run["title"],
        "image": run["image"],
        "entrypoint": run["entrypoint"],
        "network": run["network"],
        "credentials": list(run["credentials"]),
        "limits": dict(run["limits"]),
        "inputs": [
            {
                "mount": item.get("mount"),
                "source": item.get("source"),
                "staged_sha256": item.get("staged_sha256"),
                "staged_bytes": item.get("staged_bytes"),
            }
            for item in run["inputs"]
        ],
        "state": state,
        "exit_code": exit_code,
        "container_id": container_id,
        "container_name": run.get("container_name"),
        "outputs": outputs,
        "error": error,
        "log_truncated": log_truncated,
        "mission_id": run.get("mission_id"),
        "created": run["created"],
        "started": run.get("started"),
        "completed": _now(),
    }


class AppRunQueue:
    """Single-flight durable app runs over the Docker runner seam."""

    def __init__(self, db_path: Path | None = None, *, runner: Any = None,
                 secret_store: Any = None, entry_provider: Any = None,
                 verify_provider: Any = None) -> None:
        db_path = db_path or runs_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._runner = runner
        self._secret_store = secret_store
        self._entry_provider = entry_provider
        self._verify_provider = verify_provider
        self._wake = asyncio.Event()
        self._worker: asyncio.Task | None = None
        self._active_task: asyncio.Task | None = None
        self._active_job: str | None = None
        self._container_id: str | None = None
        self._cancel_requested: set[str] = set()

    def _get_runner(self) -> Any:
        if self._runner is None:
            from app.services.app_catalogue.runner import SubprocessDockerRunner

            self._runner = SubprocessDockerRunner()
        return self._runner

    def _get_secret_store(self) -> Any:
        if self._secret_store is None:
            from app.secret.store import get_store

            self._secret_store = get_store()
        return self._secret_store

    def _entry_for(self, app_id: str) -> dict[str, Any]:
        if self._entry_provider is not None:
            entry = self._entry_provider(app_id)
        else:
            from app.api.catalogue_api import _entry as catalogue_entry

            entry = catalogue_entry(app_id)
        if entry is None:
            raise AppRunRefused(f"{app_id}: not in the reviewed app catalogue")
        return entry

    def _verify_installed(self, entry: dict[str, Any]) -> None:
        if self._verify_provider is not None:
            self._verify_provider(entry)
            return
        from app.services.app_catalogue import installer

        installer.verify(entry)

    async def _resolve_credentials(self, names: list[str], app_id: str) -> dict[str, str]:
        store = self._get_secret_store()
        resolved: dict[str, str] = {}
        for name in names:
            value = store.get(name, actor=f"app-run:{app_id}")
            if value is None or value == "":
                raise AppRunRefused(f"{app_id}: credential '{name}' is not available in the secret store; no run was started")
            resolved[name] = str(value)
        return resolved

    def _preflight_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        app_id = str(entry.get("id") or "")
        if entry.get("type") != "application":
            raise AppRunRefused(f"{app_id}: only a reviewed catalogue application can be run; skills and models are never executed here")
        if entry.get("review_status") != "reviewed":
            raise AppRunRefused(f"{app_id}: discovered-unqualified entries are never runnable")
        execution = entry.get("execution")
        if not isinstance(execution, dict) or not execution.get("image"):
            raise AppRunRefused(f"{app_id}: no execution contract is declared; this entry is not runnable")
        from app.services.app_catalogue.manifest import validate_entry

        return validate_entry(entry)["execution"]

    def _normalize_inputs(self, entry: dict[str, Any], raw_inputs: Any) -> list[dict[str, Any]]:
        app_id = str(entry.get("id") or "")
        execution = entry.get("execution") or {}
        input_mounts = {m["name"]: m for m in execution.get("mounts", []) if m.get("kind") == "input"}
        if raw_inputs is None:
            raw_inputs = []
        if not isinstance(raw_inputs, list):
            raise AppRunRefused(f"{app_id}: inputs must be a list of {{mount, path}} objects")
        normalized: list[dict[str, Any]] = []
        seen_names: set[str] = set()
        for index, item in enumerate(raw_inputs):
            if not isinstance(item, dict):
                raise AppRunRefused(f"{app_id}: inputs[{index}] must be an object with mount and path")
            mount_name = item.get("mount")
            if not isinstance(mount_name, str) or mount_name not in input_mounts:
                raise AppRunRefused(f"{app_id}: inputs[{index}].mount '{mount_name}' is not a declared input mount")
            source = validate_input_path(item.get("path"), app_id=app_id)
            if source.name in seen_names:
                raise AppRunRefused(f"{app_id}: inputs[{index}] duplicates staged file name '{source.name}'")
            seen_names.add(source.name)
            normalized.append({"mount": mount_name, "source": str(source), "path": str(source)})
        for name in input_mounts:
            if not any(item["mount"] == name for item in normalized):
                raise AppRunRefused(f"{app_id}: input mount '{name}' requires at least one input file")
        return normalized

    async def enqueue(self, app_id: str, *, inputs: Any = None, mission_id: str | None = None) -> dict[str, Any]:
        """Preflight (fail-closed, before any process starts) and queue; 202-shaped."""
        from app.services.app_catalogue import installer
        from app.services.app_catalogue.runner import container_name

        entry = self._entry_for(app_id)
        execution = self._preflight_entry(entry)
        try:
            self._verify_installed(entry)
        except Exception as exc:  # noqa: BLE001 - any verify failure refuses the run
            raise AppRunRefused(f"{app_id}: installed payload does not verify: {exc}") from exc
        state = installer.status(entry).get("state") if self._verify_provider is None else "ready"
        if state != "ready":
            raise AppRunRefused(f"{app_id}: not ready to run (installed state '{state}'); install and verify first")
        normalized_inputs = self._normalize_inputs(entry, inputs)
        active = self._conn.execute("SELECT count(*) FROM app_runs WHERE state IN ('queued','preparing','running','cancelling')").fetchone()[0]
        if active >= QUEUE_DEPTH_CAP:
            raise AppRunRefused(f"App run queue is full ({QUEUE_DEPTH_CAP} active runs). Wait for existing runs to finish.")
        runner = self._get_runner()
        if not await runner.daemon_ok():
            raise AppRunRefused(f"{app_id}: Docker daemon is not reachable; runs are refused (core reading and uCode do not require Docker)")
        if not await runner.image_present(str(execution["image"])):
            raise AppRunRefused(f"{app_id}: pinned image {execution['image']} is not present locally; the executor never pulls")
        await self._resolve_credentials(list(execution.get("credentials") or []), app_id)
        run_id = str(uuid.uuid4())
        now = _now()
        self._conn.execute(
            "INSERT INTO app_runs (id,app_id,title,image,entrypoint,mounts,inputs,network,credentials,limits,state,container_name,mission_id,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?, 'queued', ?, ?, ?, ?)",
            (run_id, app_id, f"Run {entry.get('name') or app_id}", execution["image"], json.dumps(execution["entrypoint"]), json.dumps(execution.get("mounts") or []), json.dumps(normalized_inputs), execution.get("network") or "none", json.dumps(execution.get("credentials") or []), json.dumps(execution.get("limits") or {}), container_name(run_id), mission_id, now, now),
        )
        self._conn.commit()
        run_dir(run_id).mkdir(parents=True, exist_ok=True)
        (run_dir(run_id) / "output").mkdir(parents=True, exist_ok=True)
        self._wake.set()
        return self.get(run_id)  # type: ignore[return-value]

    def get(self, run_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM app_runs WHERE id=?", (run_id,)).fetchone()
        return job_dict(row) if row else None

    def list_jobs(self, *, app_id: str | None = None, active_only: bool = False, limit: int = 50, mission_id: str | None = None) -> list[dict[str, Any]]:
        states = "('queued','preparing','running','cancelling')" if active_only else "('queued','preparing','running','cancelling','completed','failed','cancelled','timed_out')"
        query = f"SELECT * FROM app_runs WHERE state IN {states}"
        params: list[Any] = []
        if app_id:
            query += " AND app_id=?"
            params.append(app_id)
        if mission_id:
            query += " AND mission_id=?"
            params.append(mission_id)
        query += " ORDER BY created DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(query, params).fetchall()
        return [job_dict(r) for r in rows]

    def _set(self, run_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated"] = _now()
        assignments = ", ".join(f"{k}=?" for k in fields)
        self._conn.execute(f"UPDATE app_runs SET {assignments} WHERE id=?", (*fields.values(), run_id))
        self._conn.commit()

    def read_logs(self, run_id: str, *, tail: int = 200) -> dict[str, Any]:
        job = self.get(run_id)
        if job is None:
            raise KeyError(run_id)
        log_path = run_dir(run_id) / "logs.txt"
        text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
        lines = text.splitlines()
        safe_tail = max(1, min(int(tail or 200), 2000))
        receipt = job.get("receipt") or {}
        return {"run_id": run_id, "app_id": job["app_id"], "state": job["state"], "lines": lines[-safe_tail:], "total_lines": len(lines), "truncated": bool(receipt.get("log_truncated")), "path": str(log_path)}

    async def cancel(self, run_id: str) -> dict[str, Any]:
        job = self.get(run_id)
        if job is None:
            raise KeyError(run_id)
        if job["state"] in TERMINAL:
            return job
        self._cancel_requested.add(run_id)
        self._set(run_id, state="cancelling", error="Cancellation requested")
        if self._active_job == run_id and self._container_id:
            with contextlib.suppress(Exception):
                await self._get_runner().kill(self._container_id)
        if self._active_job == run_id and self._active_task:
            self._active_task.cancel()
        self._wake.set()
        return self.get(run_id)  # type: ignore[return-value]

    async def retry(self, run_id: str) -> dict[str, Any]:
        job = self.get(run_id)
        if job is None:
            raise KeyError(run_id)
        if job["state"] not in ("failed", "cancelled", "timed_out"):
            raise ValueError("Only failed, cancelled, or timed-out app runs can be retried")
        if job["attempts"] >= MAX_ATTEMPTS:
            raise ValueError("App run has reached the attempts cap")
        self._set(run_id, state="queued", error=None, completed=None, exit_code=None)
        self._wake.set()
        return self.get(run_id)  # type: ignore[return-value]

    async def start(self) -> None:
        if self._worker and not self._worker.done():
            return
        runner = self._get_runner()
        with contextlib.suppress(Exception):
            leftovers = await runner.list_run_containers()
            by_name = {name: cid for cid, name in leftovers}
            interrupted = self._conn.execute("SELECT id, container_name FROM app_runs WHERE state IN ('preparing','running','cancelling')").fetchall()
            for row in interrupted:
                name = row["container_name"]
                container_id = by_name.get(name) or row["id"]
                with contextlib.suppress(Exception):
                    await runner.remove(container_id)
                self._set(row["id"], state="failed", error="Interrupted by service restart", completed=_now())
                with contextlib.suppress(Exception):
                    self._write_receipt(row["id"], state="failed", exit_code=None, outputs=[], error="Interrupted by service restart", container_id=None, log_truncated=False)
        self._worker = asyncio.create_task(self._run(), name="app-run-worker")

    async def stop(self) -> None:
        if self._worker:
            self._worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None
        if self._active_task and self._active_task is not asyncio.current_task():
            self._active_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._active_task
            self._active_task = None
        self._conn.close()

    async def _run(self) -> None:
        while True:
            self._wake.clear()
            try:
                if await self.process_next() is not None:
                    continue
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("App run worker cycle failed")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=30)
            except TimeoutError:
                pass

    async def process_next(self) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM app_runs WHERE state='queued' ORDER BY created ASC LIMIT 1").fetchone()
        if row is None:
            return None
        return await self.process_job(row["id"])

    async def process_job(self, run_id: str) -> dict[str, Any] | None:
        self._active_job = run_id
        claim = self._conn.execute("UPDATE app_runs SET state='preparing', attempts=attempts+1, started=COALESCE(started,?), updated=? WHERE id=? AND state='queued' AND attempts < ?", (_now(), _now(), run_id, MAX_ATTEMPTS))
        self._conn.commit()
        if not claim.rowcount:
            current = self._conn.execute("SELECT state, attempts FROM app_runs WHERE id=?", (run_id,)).fetchone()
            if current and current[0] == "queued" and current[1] >= MAX_ATTEMPTS:
                self._set(run_id, state="failed", error="App run attempts cap reached", completed=_now())
            self._active_job = None
            return self.get(run_id)
        self._active_task = asyncio.current_task()
        try:
            await self._execute(run_id)
        except asyncio.CancelledError:
            current = self.get(run_id)
            if current and current["state"] in ("cancelled", "cancelling"):
                # cancel() already recorded the request; _execute's finally
                # finished the run as cancelled. Never re-raise into the
                # supervisor loop for a user-requested stop.
                return self.get(run_id)
            if not asyncio.current_task().cancelling():
                raise
            return self.get(run_id)
        finally:
            self._active_job = None
            self._active_task = None
            self._container_id = None
        return self.get(run_id)

    def _write_receipt(self, run_id: str, *, state: str, exit_code: int | None, outputs: list[dict[str, Any]], error: str | None, container_id: str | None, log_truncated: bool) -> None:
        job = self.get(run_id)
        if job is None:
            return
        directory = run_dir(run_id)
        directory.mkdir(parents=True, exist_ok=True)
        payload = _receipt(job, state=state, exit_code=exit_code, outputs=outputs, error=error, container_id=container_id, log_truncated=log_truncated)
        with contextlib.suppress(OSError):
            write_json_atomic(directory / RECEIPT_NAME, payload)

    def _finish(self, run_id: str, *, state: str, exit_code: int | None, error: str | None, container_id: str | None, log_truncated: bool, outputs: list[dict[str, Any]] | None = None) -> None:
        if outputs is None:
            outputs = _hash_tree(run_dir(run_id) / "output")
        done_at = _now()
        self._set(run_id, state=state, exit_code=exit_code, error=error, container_id=container_id, completed=done_at)
        self._write_receipt(run_id, state=state, exit_code=exit_code, outputs=outputs, error=error, container_id=container_id, log_truncated=log_truncated)

    async def _execute(self, run_id: str) -> None:
        from app.services.app_catalogue.runner import RunSpec, scrub_secrets

        job = self.get(run_id)
        if job is None:
            return
        limits: dict[str, Any] = job["limits"] or {}
        output_cap = int(limits.get("output_bytes") or 0)
        log_cap = int(limits.get("log_bytes") or 0)
        timeout_seconds = float(limits.get("timeout_seconds") or 600)
        runner = self._get_runner()
        secrets: dict[str, str] = {}
        env_file: Path | None = None
        container_id: str | None = None
        log_truncated = False
        log_bytes_written = 0
        terminal_state = "failed"
        terminal_error: str | None = None
        exit_code: int | None = None
        try:
            secrets = await self._resolve_credentials(list(job["credentials"]), job["app_id"])
        except AppRunRefused as exc:
            self._finish(run_id, state="failed", exit_code=None, error=str(exc), container_id=None, log_truncated=False, outputs=[])
            return
        secret_values = list(secrets.values())
        try:
            _stage_inputs(run_id, job["inputs"])
            _ensure_container_writable(run_dir(run_id) / "input", writable=False)
            _ensure_container_writable(run_dir(run_id) / "output", writable=True)
            self._set(run_id, state="running", started=_now())
            if secrets:
                env_file = run_dir(run_id) / "env.list"
                env_file.write_text("".join(f"{k}={v}\n" for k, v in secrets.items()), encoding="utf-8")
                env_file.chmod(0o600)
            mount_specs: list[dict[str, Any]] = []
            for mount in job["mounts"]:
                base = run_dir(run_id) / "output" if mount["kind"] == "output" else run_dir(run_id) / "input" / str(mount["name"])
                host_dir = base
                _ensure_container_writable(host_dir, writable=mount["kind"] == "output")
                mount_specs.append({"name": mount["name"], "kind": mount["kind"], "target": mount["target"], "access": mount["access"], "host": str(host_dir)})
            spec = RunSpec(run_id=run_id, app_id=job["app_id"], image=job["image"], entrypoint=list(job["entrypoint"]), mounts=mount_specs, network=job["network"], limits=limits, env_file=env_file)
            container_id = await runner.create(spec)
            if env_file is not None:
                env_file.unlink(missing_ok=True)
                env_file = None
            self._container_id = container_id
            self._set(run_id, container_id=container_id)
            await runner.start(container_id)
            deadline = time.monotonic() + timeout_seconds
            log_path = run_dir(run_id) / "logs.txt"
            log_handle = log_path.open("w", encoding="utf-8")
            timed_out = False
            output_breached = False
            cancelled = False
            async def _collect() -> None:
                nonlocal log_truncated, log_bytes_written
                async for chunk in runner.logs(container_id):  # type: ignore[misc]
                    text = scrub_secrets(str(chunk), secret_values)
                    encoded = text.encode("utf-8", errors="replace")
                    if log_cap and log_bytes_written >= log_cap:
                        log_truncated = True
                        continue
                    if log_cap and log_bytes_written + len(encoded) > log_cap:
                        room = max(0, log_cap - log_bytes_written)
                        log_handle.write(encoded[:room].decode("utf-8", errors="ignore"))
                        log_bytes_written = log_cap
                        log_truncated = True
                        continue
                    log_handle.write(text)
                    log_bytes_written += len(encoded)
            collect_task = asyncio.create_task(_collect())
            wait_task = asyncio.create_task(runner.wait(container_id))
            exit_code = None
            while not wait_task.done():
                await asyncio.sleep(0.05)
                current = self.get(run_id)
                if current is not None and current["state"] == "cancelling":
                    cancelled = True
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                if output_cap and _tree_bytes(run_dir(run_id) / "output") > output_cap:
                    output_breached = True
                    break
            if timed_out or output_breached or cancelled:
                with contextlib.suppress(Exception):
                    await runner.kill(container_id)
                try:
                    await asyncio.wait_for(asyncio.shield(wait_task), timeout=5)
                except Exception:
                    with contextlib.suppress(Exception):
                        await runner.kill(container_id, force=True)
            if not wait_task.done():
                exit_code = await wait_task
            else:
                exit_code = wait_task.result()
            collect_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await collect_task
            log_handle.close()
            if cancelled or run_id in self._cancel_requested:
                terminal_state, terminal_error = "cancelled", "Cancelled"
            elif timed_out:
                terminal_state, terminal_error = "timed_out", f"Timed out after {timeout_seconds:g} seconds"
            elif output_breached:
                terminal_state, terminal_error = "failed", f"Output exceeded the {output_cap}-byte cap"
            elif exit_code != 0:
                terminal_state, terminal_error = "failed", f"Container exited with code {exit_code}"
            else:
                terminal_state, terminal_error = "completed", None
        except asyncio.CancelledError:
            if container_id:
                with contextlib.suppress(Exception):
                    await runner.kill(container_id)
            terminal_state = "cancelled" if run_id in self._cancel_requested else "failed"
            terminal_error = "Cancelled" if terminal_state == "cancelled" else "Cancelled by service shutdown"
            raise
        except Exception as exc:  # noqa: BLE001 - record honestly, always finish
            terminal_state, terminal_error = "failed", scrub_secrets(str(exc), secret_values)
        finally:
            if env_file is not None:
                env_file.unlink(missing_ok=True)
            if container_id:
                with contextlib.suppress(Exception):
                    await runner.remove(container_id)
            self._finish(run_id, state=terminal_state, exit_code=exit_code, error=terminal_error, container_id=container_id, log_truncated=log_truncated)


_queue: AppRunQueue | None = None


def get_app_run_queue(db_path: Path | None = None, **kwargs: Any) -> AppRunQueue:
    global _queue
    if db_path is not None or kwargs:
        return AppRunQueue(db_path, **kwargs)
    if _queue is None:
        _queue = AppRunQueue()
    return _queue


async def app_run_queue_ctx(app):
    """Own the durable app-run worker for the uCore service lifecycle."""
    global _queue
    queue = get_app_run_queue()
    await queue.start()
    try:
        yield
    finally:
        await queue.stop()
        _queue = None
