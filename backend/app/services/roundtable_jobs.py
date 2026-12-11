"""Durable roundtable jobs — SQLite store + single-flight worker (A05/C08).

Mirrors ``ModelDownloadQueue``: SQLite under
``$UDOS_HOME/runtime/ollama/roundtable.db`` (removal = delete that visible
file), one job at a time, restart resumes an interrupted job at its first
missing pass, ``MAX_ATTEMPTS`` bounds restarts/retries. One adequate local
model runs Research -> Create -> Review sequentially via
``local_assistant.run_passes``; no loop, no ``tools``, no writes to
Vault/canon — results stay ``personal-proposal`` with ``saved: false`` until
the user saves explicitly through the Editor/download.

``mission_id`` is explicit-only: recorded at enqueue from the API (UUID
validated there), preserved across retry/cancel/restart, never inferred.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings

log = logging.getLogger("ucore.roundtable_jobs")

MAX_ATTEMPTS = 3
QUEUE_DEPTH_CAP = 20
TERMINAL = ("completed", "failed", "cancelled")
ACTIVE = ("queued", "researching", "creating", "reviewing")
PASS_STATES = {"research": "researching", "create": "creating", "review": "reviewing"}
PASS_PROGRESS = {"researching": 33, "creating": 66, "reviewing": 90}
RESEARCH_SOURCE_TEXT_CAP = 6000

SCHEMA = """
CREATE TABLE IF NOT EXISTS roundtable_jobs (
    id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    purpose TEXT NOT NULL,
    model TEXT NOT NULL,
    sources TEXT DEFAULT '[]',
    limits TEXT DEFAULT '{}',
    state TEXT DEFAULT 'queued',
    progress INTEGER DEFAULT 0,
    outputs TEXT DEFAULT '[]',
    final_content TEXT,
    citation_check TEXT,
    grounding TEXT,
    error TEXT,
    attempts INTEGER DEFAULT 0,
    mission_id TEXT,
    created TEXT NOT NULL,
    started TEXT,
    updated TEXT,
    completed TEXT
);
CREATE INDEX IF NOT EXISTS idx_rt_jobs_state ON roundtable_jobs(state);
CREATE INDEX IF NOT EXISTS idx_rt_jobs_mission ON roundtable_jobs(mission_id);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def roundtable_db_path() -> Path:
    return Path(settings.udos_home) / "runtime" / "ollama" / "roundtable.db"


def job_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Full job record for the API/panel (never includes source texts)."""
    def _loads(value: Any, fallback: Any) -> Any:
        try:
            parsed = json.loads(value) if value else fallback
        except (TypeError, ValueError):
            return fallback
        return parsed

    sources = _loads(row["sources"], [])
    return {
        "id": row["id"], "source_id": row["id"], "kind": "roundtable",
        "goal": row["goal"], "purpose": row["purpose"], "model": row["model"],
        "title": f"Roundtable: {row['goal'][:60]}",
        "sources": [
            {k: v for k, v in s.items() if k != "text"} if isinstance(s, dict) else s
            for s in sources
        ],
        "limits": _loads(row["limits"], {}),
        "state": row["state"], "progress": row["progress"],
        "progress_pct": row["progress"],
        "outputs": _loads(row["outputs"], []),
        "content": row["final_content"],
        "final_content": row["final_content"],
        "citation_check": _loads(row["citation_check"], None),
        "grounding": _loads(row["grounding"], None),
        "error": row["error"], "attempts": row["attempts"],
        "tokens": [o.get("tokens") for o in _loads(row["outputs"], [])
                   if isinstance(o, dict)],
        "saved": False, "knowledge_layer": "personal-proposal",
        "state_label": "preview" if row["state"] == "completed" else row["state"],
        "mission_id": row["mission_id"] if "mission_id" in row.keys() else None,
        "created": row["created"], "started": row["started"],
        "updated": row["updated"], "completed": row["completed"],
    }


async def _resolve_research_sources(research_job_ids: list[str]) -> list[dict]:
    """Read completed ResearchQueue captures server-side (D3c).

    Only ``{label, uid, source_revision, url, file, licence}`` receipts are
    taken from the research job record; the text itself is read from the
    saved capture file bounded by ``RESEARCH_SOURCE_TEXT_CAP``. No arbitrary
    filesystem paths are accepted from the caller, and web retrieval stays
    explicit in ResearchQueue — Roundtable never scrapes.
    """
    from app.api.research_api import get_queue as research_get_queue

    sources: list[dict] = []
    queue = research_get_queue()
    for job_id in research_job_ids:
        job = await queue.status(job_id)
        if job is None:
            raise ValueError(f"Research job not found: {job_id}")
        if job.get("state") != "completed":
            raise ValueError(f"Research job {job_id} is not completed ({job.get('state')})")
        result: dict[str, Any] = {}
        if job.get("result"):
            try:
                parsed = json.loads(job["result"]) if isinstance(job["result"], str) else job["result"]
            except (TypeError, ValueError):
                parsed = {}
            result = parsed if isinstance(parsed, dict) else {}
        capture = result.get("file")
        if not capture:
            raise ValueError(f"Research job {job_id} has no saved capture to cite")
        path = Path(str(capture))
        text = path.read_text(encoding="utf-8", errors="ignore")[:RESEARCH_SOURCE_TEXT_CAP]
        truncated = path.exists() and path.stat().st_size > RESEARCH_SOURCE_TEXT_CAP
        label = str(result.get("title") or job.get("url") or job_id)[:200]
        source = {
            "label": label, "text": text, "kind": "research",
            "url": job.get("url") or result.get("source_url"),
            "uid": result.get("uid"), "source_revision": result.get("source_revision"),
            "licence": result.get("licence"), "research_job_id": job_id,
        }
        if truncated:
            source["truncated"] = True
        sources.append(source)
    return sources


class RoundtableQueue:
    """Single-flight durable roundtable jobs over ``run_passes``."""

    def __init__(self, db_path: Path | None = None) -> None:
        db_path = db_path or roundtable_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._wake = asyncio.Event()
        self._worker: asyncio.Task | None = None
        self._active_task: asyncio.Task | None = None
        self._active_job: str | None = None

    async def start(self):
        if self._worker and not self._worker.done():
            return
        # Restart recovery: interrupted jobs requeue at their first missing
        # pass (outputs already persisted); attempts cap bounds the loop.
        self._conn.execute(
            "UPDATE roundtable_jobs SET state='queued', error='Interrupted by service restart', updated=? "
            "WHERE state IN ('researching','creating','reviewing') AND attempts < ?",
            (_now(), MAX_ATTEMPTS),
        )
        self._conn.execute(
            "UPDATE roundtable_jobs SET state='failed', error='Interrupted by service restart', completed=?, updated=? "
            "WHERE state IN ('researching','creating','reviewing') AND attempts >= ?",
            (_now(), _now(), MAX_ATTEMPTS),
        )
        self._conn.commit()
        self._worker = asyncio.create_task(self._run(), name="roundtable-worker")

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
                log.exception("Roundtable worker cycle failed")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=30)
            except TimeoutError:
                pass

    async def enqueue(self, *, goal: str, purpose: str = "project", model: str = "",
                      material: str = "", sources: list | None = None,
                      research_job_ids: list | None = None,
                      mission_id: str | None = None,
                      limits_override: dict | None = None) -> dict:
        """Validate, resolve+snapshot the model, and queue the job (D4/D5)."""
        from app.services import local_assistant as service

        resolved_sources = list(sources or [])
        if research_job_ids:
            resolved_sources += await _resolve_research_sources(list(research_job_ids))
        normalised = service.validate_roundtable_inputs(
            goal, purpose, sources=resolved_sources, material=material,
        )
        resolved_model = await service.resolve_roundtable_model(model, purpose)
        limits = {**service.ROUNDTABLE_LIMITS, **(limits_override or {})}
        active = self._conn.execute(
            "SELECT count(*) FROM roundtable_jobs "
            "WHERE state NOT IN ('completed','failed','cancelled')"
        ).fetchone()[0]
        if active >= QUEUE_DEPTH_CAP:
            raise ValueError(
                f"Roundtable queue is full ({QUEUE_DEPTH_CAP} active jobs). "
                "Wait for existing jobs to finish."
            )
        job_id = str(uuid.uuid4())
        now = _now()
        self._conn.execute(
            "INSERT INTO roundtable_jobs "
            "(id,goal,purpose,model,sources,limits,mission_id,created,updated) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (job_id, goal, purpose, resolved_model,
             json.dumps(normalised), json.dumps(limits), mission_id, now, now),
        )
        self._conn.commit()
        self._wake.set()
        return self.get(job_id)

    def get(self, job_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM roundtable_jobs WHERE id=?", (job_id,)
        ).fetchone()
        return job_dict(row) if row else None

    def list_jobs(self, *, active_only: bool = False, limit: int = 50,
                  mission_id: str | None = None) -> list[dict]:
        states = "('queued','researching','creating','reviewing')" if active_only else \
            "('queued','researching','creating','reviewing','completed','failed','cancelled')"
        query = f"SELECT * FROM roundtable_jobs WHERE state IN {states}"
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
            f"UPDATE roundtable_jobs SET {assignments} WHERE id=?",  # noqa: S608 - keys are internal constants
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

    async def retry(self, job_id: str) -> dict:
        job = self.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if job["state"] not in ("failed", "cancelled"):
            raise ValueError("Only failed or cancelled roundtable jobs can be retried")
        if job["attempts"] >= MAX_ATTEMPTS:
            raise ValueError("Roundtable job has reached the attempts cap")
        self._set(job_id, state="queued", error=None, completed=None)
        self._wake.set()
        return self.get(job_id)

    async def process_next(self) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM roundtable_jobs WHERE state='queued' ORDER BY created ASC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        return await self.process_job(row["id"])

    async def process_job(self, job_id: str) -> dict | None:
        self._active_job = job_id
        claim = self._conn.execute(
            "UPDATE roundtable_jobs SET attempts=attempts+1, started=COALESCE(started,?), "
            "updated=? WHERE id=? AND state='queued' AND attempts < ?",
            (_now(), _now(), job_id, MAX_ATTEMPTS),
        )
        self._conn.commit()
        if not claim.rowcount:
            current = self._conn.execute(
                "SELECT state, attempts FROM roundtable_jobs WHERE id=?", (job_id,)
            ).fetchone()
            if current and current[0] == "queued" and current[1] >= MAX_ATTEMPTS:
                self._set(job_id, state="failed", error="Roundtable attempts cap reached",
                          completed=_now())
            self._active_job = None
            return self.get(job_id)
        self._active_task = asyncio.current_task()
        try:
            await self._execute(job_id)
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

    async def _execute(self, job_id: str) -> None:
        from app.services import local_assistant as service

        row = self._conn.execute(
            "SELECT * FROM roundtable_jobs WHERE id=?", (job_id,)
        ).fetchone()
        if row is None:
            return
        job = job_dict(row)
        if job["state"] == "cancelled":
            return
        sources: list[dict] = json.loads(row["sources"] or "[]")
        limits: dict = json.loads(row["limits"] or "{}")
        outputs: list[dict] = json.loads(row["outputs"] or "[]")
        # Honest resume failure: the snapshotted model may be gone.
        try:
            await service.resolve_roundtable_model(job["model"], job["purpose"])
        except ValueError as exc:
            self._set(job_id, state="failed", error=str(exc), completed=_now())
            return
        deadline = time.monotonic() + float(limits.get("timeout_seconds", 240))

        async def on_pass(output: dict) -> None:
            outputs.append(output)
            current = self.get(job_id)
            if current and current["state"] == "cancelled":
                return
            state = PASS_STATES.get(output["role"], "creating")
            self._set(job_id, state=state, progress=PASS_PROGRESS.get(state, 0),
                      outputs=json.dumps(outputs))

        try:
            final_outputs, receipt = await service.run_passes(
                goal=job["goal"], purpose=job["purpose"], model=job["model"],
                sources=sources, limits=limits, existing_outputs=outputs,
                on_pass=on_pass, deadline=deadline,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - record honestly, keep partials
            self._set(job_id, state="failed", error=str(exc), completed=_now())
            return
        current = self.get(job_id)
        if current is None or current["state"] == "cancelled":
            return
        self._set(
            job_id, state="completed", progress=100,
            outputs=json.dumps(final_outputs),
            final_content=receipt["final_content"],
            citation_check=json.dumps(receipt["citation_check"]),
            grounding=json.dumps(receipt["grounding"]),
            error=None, completed=_now(),
        )


_queue: RoundtableQueue | None = None


def get_queue(db_path: Path | None = None) -> RoundtableQueue:
    global _queue
    if db_path is not None:
        return RoundtableQueue(db_path)
    if _queue is None:
        _queue = RoundtableQueue()
    return _queue


async def roundtable_queue_ctx(app):
    """Own the durable roundtable worker for the uCore service lifecycle."""
    global _queue
    queue = get_queue()
    await queue.start()
    try:
        yield
    finally:
        await queue.stop()
        _queue = None


