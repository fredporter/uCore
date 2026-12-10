"""Durable Ollama model-download jobs — SQLite store, queue-shaped records.

Ollama owns model bytes: this store records only the *job*, never a copy of a
model. On restart, non-terminal jobs return to ``queued`` and are re-pulled;
Ollama resumes partial blobs server-side, so the job record (not the bytes) is
what is durable. UI copy must say that honestly.

A07 (unified Queue) consumes these records directly::

    kind          -> "model-download"            (job["kind"])
    source_id     -> job["id"]                   (job["source_id"])
    mission_id    -> explicit Mission ID or None (job["mission_id"])
    state         -> "queued"|"pulling"|"verifying"|"completed"|"failed"|"cancelled"
    progress_pct  -> integer percent             (job["progress_pct"])
    title         -> "Download <model_ref>"      (job["title"])

``mission_id`` is explicit-only: recorded at enqueue, preserved across
retry, cancel and restart recovery, never inferred.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import sqlite3
import time
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings

log = logging.getLogger("ucore.model_download_jobs")

MAX_ATTEMPTS = 3
TERMINAL = ("completed", "failed", "cancelled")
ACTIVE = ("queued", "pulling", "verifying")

SCHEMA = """
CREATE TABLE IF NOT EXISTS model_download_jobs (
    id TEXT PRIMARY KEY,
    model_ref TEXT NOT NULL,
    pack_id TEXT,
    state TEXT DEFAULT 'queued',
    progress_pct INTEGER DEFAULT 0,
    bytes_done INTEGER DEFAULT 0,
    bytes_total INTEGER DEFAULT 0,
    digest_after TEXT,
    error TEXT,
    attempts INTEGER DEFAULT 0,
    mission_id TEXT,
    created TEXT NOT NULL,
    started TEXT,
    updated TEXT,
    completed TEXT
);
CREATE INDEX IF NOT EXISTS idx_md_jobs_state ON model_download_jobs(state);
CREATE INDEX IF NOT EXISTS idx_md_jobs_model ON model_download_jobs(model_ref);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def downloads_db_path() -> Path:
    return Path(settings.udos_home) / "runtime" / "ollama" / "downloads.db"


def job_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "source_id": row["id"], "kind": "model-download",
        "model_ref": row["model_ref"], "pack_id": row["pack_id"],
        "title": f"Download {row['model_ref']}",
        "state": row["state"], "progress_pct": row["progress_pct"],
        "bytes_done": row["bytes_done"], "bytes_total": row["bytes_total"],
        "digest_after": row["digest_after"], "error": row["error"],
        "attempts": row["attempts"],
        "mission_id": row["mission_id"] if "mission_id" in row.keys() else None,
        "created": row["created"],
        "started": row["started"], "updated": row["updated"],
        "completed": row["completed"],
    }



class ModelDownloadQueue:
    """Single-flight durable pulls over ``local_assistant.pull_events``."""

    def __init__(self, db_path: Path | None = None) -> None:
        db_path = db_path or downloads_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        # Additive column for pre-A07 databases (research_queue.py pattern).
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(model_download_jobs)")}
        if "mission_id" not in columns:
            self._conn.execute("ALTER TABLE model_download_jobs ADD COLUMN mission_id TEXT")
        self._conn.commit()
        self._wake = asyncio.Event()
        self._worker: asyncio.Task | None = None
        self._active_task: asyncio.Task | None = None
        self._active_job: str | None = None
        self._last_persist: dict[str, tuple[int, float]] = {}

    def disk_floor_refusal(self) -> str | None:
        """Reuse scripts/ollama_models.py policy semantics (floor from policy JSON)."""
        from app.services import local_assistant as service

        floor_gb = float(service.model_policy().get("min_free_disk_gb") or 20)
        free = service.free_disk_bytes()
        if free is not None and free < floor_gb * 1024**3:
            return (
                f"Only {free / 1024**3:.1f} GB free is below the "
                f"{floor_gb:.0f} GB floor in config/model-policy.json; "
                "free space or lower the floor before downloading."
            )
        return None

    def storage_admission_refusal(self, *, bytes_needed: int = 0) -> str | None:
        from app.services.storage_admission import StorageAdmission

        try:
            snapshot = StorageAdmission().snapshot(
                target=Path(settings.udos_home), projected_peak_bytes=max(0, bytes_needed)
            )
        except Exception:  # noqa: BLE001 - admission problems are advisory here
            return None
        if snapshot.status == "blocked":
            return f"Storage admission refused ({snapshot.binding_constraint or 'capacity'})"
        return None

    async def start(self):
        if self._worker and not self._worker.done():
            return
        self._conn.execute(
            "UPDATE model_download_jobs SET state='queued', updated=? "
            "WHERE state IN ('pulling','verifying')",
            (_now(),),
        )
        self._conn.commit()
        self._worker = asyncio.create_task(self._run(), name="model-download-worker")

    async def stop(self):
        if self._worker:
            self._worker.cancel()
            with suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None
        if self._active_task:
            self._active_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._active_task
            self._active_task = None
        self._conn.close()

    async def _run(self):
        while True:
            self._wake.clear()
            try:
                if await self.process_next() is not None:
                    continue
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Model download worker cycle failed")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=30)
            except TimeoutError:
                pass

    async def enqueue(
        self, model_ref: str, *, pack_id: str | None = None, mission_id: str | None = None
    ) -> dict:
        from app.services import local_assistant as service

        service.validate_model_reference(model_ref)
        floor = self.disk_floor_refusal()
        if floor:
            raise ValueError(floor)
        row = self._conn.execute(
            "SELECT id FROM model_download_jobs WHERE model_ref=? AND state IN ('queued','pulling','verifying') ORDER BY created LIMIT 1",
            (model_ref,),
        ).fetchone()
        if row:
            raise ValueError(
                f"A download job for {model_ref} is already active ({row['id']}); "
                "the single-flight queue will not duplicate it."
            )
        job_id = str(uuid.uuid4())
        now = _now()
        self._conn.execute(
            "INSERT INTO model_download_jobs "
            "(id,model_ref,pack_id,state,progress_pct,mission_id,created,updated) "
            "VALUES (?,?,?,'queued',0,?,?,?)",
            (job_id, model_ref, pack_id, mission_id, now, now),
        )
        self._conn.commit()
        self._wake.set()
        return self.get(job_id)

    def get(self, job_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM model_download_jobs WHERE id=?", (job_id,)
        ).fetchone()
        return job_dict(row) if row else None

    def list_jobs(
        self, *, active_only: bool = False, limit: int = 50, mission_id: str | None = None
    ) -> list[dict]:
        states = "('queued','pulling','verifying')" if active_only else "('queued','pulling','verifying','completed','failed','cancelled')"
        query = f"SELECT * FROM model_download_jobs WHERE state IN {states}"
        params: list[Any] = []
        if mission_id:
            query += " AND mission_id = ?"
            params.append(mission_id)
        query += " ORDER BY created DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(query, params).fetchall()
        return [job_dict(r) for r in rows]

    def _set(self, job_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated"] = _now()
        assignments = ", ".join(f"{k}=?" for k in fields)
        self._conn.execute(
            f"UPDATE model_download_jobs SET {assignments} WHERE id=?",  # noqa: S608 - keys are internal constants
            (*fields.values(), job_id),
        )
        self._conn.commit()

    async def cancel(self, job_id: str) -> dict:
        job = self.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if job["state"] in TERMINAL:
            return job
        self._set(job_id, state="cancelled", error="Cancelled", completed=_now())
        if self._active_job == job_id and self._active_task:
            self._active_task.cancel()
        self._wake.set()
        return self.get(job_id)

    async def process_next(self) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM model_download_jobs WHERE state='queued' ORDER BY created ASC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        return await self.process_job(row["id"])


    async def process_job(self, job_id: str) -> dict | None:
        self._active_job = job_id
        claim = self._conn.execute(
            "UPDATE model_download_jobs SET state='pulling', attempts=attempts+1, "
            "started=COALESCE(started,?), error=NULL, updated=? WHERE id=? AND state='queued'",
            (_now(), _now(), job_id),
        )
        self._conn.commit()
        if not claim.rowcount:
            self._active_job = None
            return self.get(job_id)
        self._active_task = asyncio.current_task()
        try:
            await self._pull(job_id)
        except asyncio.CancelledError:
            current = self.get(job_id)
            if current and current["state"] == "cancelled":
                return current
            if not asyncio.current_task().cancelling():
                raise
            return self.get(job_id)
        finally:
            self._active_job = None
            self._active_task = None
        return self.get(job_id)

    async def _pull(self, job_id: str) -> None:
        from app.services import local_assistant as service

        job = self.get(job_id)
        model_ref = job["model_ref"]
        self._last_persist[job_id] = (0, 0.0)
        ok = False
        try:
            async for line in service.pull_events(model_ref):
                try:
                    event = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if event.get("error"):
                    raise ValueError(str(event["error"]))
                if event.get("status") == "success":
                    ok = True
                completed, total = event.get("completed"), event.get("total")
                if isinstance(completed, (int, float)) and isinstance(total, (int, float)) and total > 0:
                    pct = min(100, int(100 * completed / total))
                    last_pct, last_at = self._last_persist.get(job_id, (0, 0.0))
                    now_t = time.monotonic()
                    if pct - last_pct >= 1 or now_t - last_at >= 2:
                        self._set(job_id, progress_pct=pct, bytes_done=int(completed), bytes_total=int(total))
                        self._last_persist[job_id] = (pct, now_t)
        except ValueError as exc:
            await self._retry_or_fail(job_id, str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - transient transport failures retry
            await self._retry_or_fail(job_id, str(exc), retryable=True)
            return
        if not ok:
            await self._retry_or_fail(
                job_id, "Ollama ended the pull without a success status", retryable=True
            )
            return
        current = self.get(job_id)
        if current is None or current["state"] == "cancelled":
            return
        self._set(job_id, state="verifying")
        digest = await self._verify(model_ref)
        if digest is None:
            await self._retry_or_fail(
                job_id, f"{model_ref} did not appear in Ollama after pull", retryable=True
            )
            return
        self._set(
            job_id, state="completed", progress_pct=100, digest_after=digest, completed=_now(), error=None
        )

    async def _verify(self, model_ref: str) -> str | None:
        from app.services import local_assistant as service

        try:
            state = await service.inventory()
        except Exception:  # noqa: BLE001
            return None
        for model in state.get("models", []):
            if model.get("name") == model_ref and model.get("digest"):
                return str(model["digest"])
        return None

    async def _retry_or_fail(self, job_id: str, error: str, *, retryable: bool = False) -> None:
        row = self._conn.execute(
            "SELECT attempts FROM model_download_jobs WHERE id=?", (job_id,)
        ).fetchone()
        attempts = row[0] if row else 0
        if retryable and attempts < MAX_ATTEMPTS:
            delay = min(30 * 2 ** max(0, attempts - 1) + random.uniform(0, 10), 5)  # noqa: S311 - jitter
            self._set(job_id, state="queued", error=error)
            await asyncio.sleep(delay)
        else:
            self._set(job_id, state="failed", error=error, completed=_now())


_queue: ModelDownloadQueue | None = None


def get_queue(db_path: Path | None = None) -> ModelDownloadQueue:
    global _queue
    if db_path is not None:
        return ModelDownloadQueue(db_path)
    if _queue is None:
        _queue = ModelDownloadQueue()
    return _queue


async def model_download_queue_ctx(app):
    """Own the durable download worker for the uCore service lifecycle."""
    global _queue
    queue = get_queue()
    await queue.start()
    try:
        yield
    finally:
        await queue.stop()
        _queue = None
