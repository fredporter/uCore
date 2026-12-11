"""Research Job Queue — SQLite-backed async pipeline for BrowserUI research.

Orchestrates: scrape URL → summarise via ChatUI → save to binder.
Jobs tracked in ``$UDOS_HOME/indices/research_queue.db``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import sqlite3
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.core.canon_guard import CanonWriteDenied, assert_writable
from app.core.settings import settings
from app.flow import binder_engine
from app.services.doclang_bridge import extract_frontmatter
from app.services.markdown_import_pipeline import (
    extract_html_metadata,
    normalize_source_url,
    payload_sha256,
    render_intake_markdown,
    web_source_uid,
)

log = logging.getLogger("ucore.research_queue")

DB_PATH = settings.udos_home / "indices" / "research_queue.db"

# Bounded fetch (S3): never buffer an unbounded HTML payload. The cap is on
# bytes read; the evidence section keeps at most RETRIEVED_TEXT_CAP chars.
MAX_FETCH_BYTES = 2_000_000
RETRIEVED_TEXT_CAP = 12_000

VAULT_LAYERS = ("user", "shared")  # ``public`` is Layer 0 canon: refused, never routed.
LAYER_ROOT_ATTR = {"user": "vault_root", "shared": "shared_vault_root"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    binder TEXT NOT NULL,
    tags TEXT DEFAULT '[]',
    mode TEXT DEFAULT 'summarise',
    state TEXT DEFAULT 'pending',
    progress INTEGER DEFAULT 0,
    result TEXT,
    error TEXT,
    created TEXT NOT NULL,
    started TEXT,
    completed TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);
CREATE INDEX IF NOT EXISTS idx_jobs_binder ON jobs(binder);
"""


class ResearchJob:
    """A single research job in the queue."""

    def __init__(self, row: sqlite3.Row):
        self.id = row["id"]
        self.url = row["url"]
        self.binder = row["binder"]
        self.tags = json.loads(row["tags"])
        self.mode = row["mode"]
        self.state = row["state"]
        self.progress = row["progress"]
        self.result = row["result"]
        self.error = row["error"]
        self.created = row["created"]
        self.started = row["started"]
        self.completed = row["completed"]
        self.attempts = row["attempts"]
        self.retry_at = row["retry_at"]
        self.mission_id = row["mission_id"]
        # ``vault_layer`` predates K02 rows migrated below; tolerate its absence.
        self.vault_layer = row["vault_layer"] if "vault_layer" in row.keys() else "user"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "url": self.url,
            "binder": self.binder,
            "tags": self.tags,
            "mode": self.mode,
            "state": self.state,
            "progress": self.progress,
            "result": self.result,
            "error": self.error,
            "created": self.created,
            "started": self.started,
            "completed": self.completed,
            "attempts": self.attempts,
            "retry_at": self.retry_at,
            "mission_id": self.mission_id,
            "vault_layer": self.vault_layer,
        }


class ResearchQueue:
    """Enqueue and track BrowserUI research jobs."""

    def __init__(self, db_path: Path | None = None) -> None:
        db_path = db_path or DB_PATH
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(jobs)")}
        for name, definition in (
            ("attempts", "INTEGER DEFAULT 0"),
            ("retry_at", "TEXT"),
            ("mission_id", "TEXT"),
            ("vault_layer", "TEXT DEFAULT 'user'"),
        ):
            if name not in columns:
                self._conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
        self._conn.commit()
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._worker: asyncio.Task | None = None
        self._active_job: str | None = None
        self._active_task: asyncio.Task | None = None

    async def start(self):
        if self._worker and not self._worker.done():
            return
        # A single worker belongs to the existing uCore process. Recover work
        # interrupted before a terminal result; attempts cap restart loops.
        self._conn.execute(
            "UPDATE jobs SET state=CASE WHEN attempts >= 3 THEN 'failed' ELSE 'pending' END, error='Interrupted by service restart' WHERE state IN ('scraping','summarising','saving')"
        )
        self._conn.commit()
        self._worker = asyncio.create_task(self._run(), name="research-worker")

    async def stop(self):
        if self._worker:
            self._worker.cancel()
            with suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None
        self._conn.close()

    async def _run(self):
        while True:
            self._wake.clear()
            try:
                if await self.process_next() is not None:
                    continue
            except Exception:
                log.exception("Research worker cycle failed")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=30)
            except TimeoutError:
                pass

    def summary(self):
        counts = {
            row[0]: row[1]
            for row in self._conn.execute("SELECT state, count(*) FROM jobs GROUP BY state")
        }
        return {
            "running": bool(self._worker and not self._worker.done()),
            "concurrency": 1,
            "queue_limit": 100,
            "states": counts,
        }

    async def enqueue(self, url, binder=None, tags=None, mode="summarise", mission_id=None, vault_layer="user"):
        """Enqueue a new research job. Returns job ID.

        ``binder`` is optional at enqueue time: research discovery can begin before
        a result Binder is chosen. The destination is resolved when the result is
        saved, never inferred from a shared Binder.

        ``vault_layer`` is ``user`` (default) or ``shared``; ``public`` (Layer 0
        canon) is refused here and again at write time by ``canon_guard``.
        """
        layer = str(vault_layer or "user").strip().lower()
        if layer == "public":
            raise CanonWriteDenied("Research cannot write to Layer 0 canon (public vault)")
        if layer not in VAULT_LAYERS:
            raise ValueError(f"Unknown vault_layer: {vault_layer}")
        if binder:
            vault = ResearchQueue._layer_root(layer).resolve()
            destination = (vault / binder).resolve()
            if not destination.is_relative_to(vault) or destination == vault:
                raise ValueError("Choose a binder within your vault")
        count = self._conn.execute(
            "SELECT count(*) FROM jobs WHERE state NOT IN ('completed','failed','cancelled')"
        ).fetchone()[0]
        if count >= 100:
            raise ValueError("Research queue is full. Wait for existing jobs to finish.")
        job_id = str(uuid.uuid4())
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            "INSERT INTO jobs (id,url,binder,tags,mode,state,progress,created,mission_id,vault_layer) "
            "VALUES (?,?,?,?,?,'pending',0,?,?,?)",
            (job_id, url, binder or "", json.dumps(tags or []), mode, now, mission_id, layer),
        )
        self._conn.commit()
        self._wake.set()
        log.info(
            "Enqueued job %s: %s → %s (mission=%s, layer=%s)",
            job_id, url, binder or "", mission_id or "", layer,
        )
        return job_id

    async def status(self, job_id):
        """Get job status by ID."""
        row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return ResearchJob(row).to_dict() if row else None

    async def update_state(self, job_id, state, progress=0, result=None, error=None):
        """Update job state and progress."""
        now = datetime.now(UTC).isoformat()
        updates = ["state = ?", "progress = ?", "started = COALESCE(started, ?)"]
        params: list = [state, progress, now]
        if result is not None:
            updates.append("result = ?")
            params.append(result)
        if error is not None:
            updates.append("error = ?")
            params.append(error)
        if state in ("completed", "failed", "cancelled"):
            updates.append("completed = ?")
            params.append(now)
        params.append(job_id)
        self._conn.execute(f"UPDATE jobs SET {', '.join(updates)} WHERE id = ?", params)
        self._conn.commit()

    async def list_jobs(self, state=None, binder=None, mission_id=None, limit=50):
        """List jobs, optionally filtered."""
        query = "SELECT * FROM jobs WHERE 1=1"
        params: list = []
        if state:
            query += " AND state = ?"
            params.append(state)
        if binder:
            query += " AND binder = ?"
            params.append(binder)
        if mission_id:
            query += " AND mission_id = ?"
            params.append(mission_id)
        query += " ORDER BY created DESC LIMIT ?"
        params.append(limit)
        return [ResearchJob(r).to_dict() for r in self._conn.execute(query, params).fetchall()]

    async def process_next(self) -> dict | None:
        """Process next pending job: scrape → summarise → save to binder."""
        row = self._conn.execute(
            "SELECT * FROM jobs WHERE state='pending' AND (retry_at IS NULL OR retry_at <= ?) ORDER BY created ASC LIMIT 1",
            (datetime.now(UTC).isoformat(),),
        ).fetchone()
        if row is None:
            return None
        return await self.process_job(row["id"])

    async def process_job(self, job_id: str) -> dict | None:
        """Serialize manual runs and the background worker through one lane."""
        async with self._lock:
            self._active_job = job_id
            self._active_task = asyncio.create_task(self._process_job(job_id))
            try:
                return await asyncio.wait_for(self._active_task, timeout=180)
            except asyncio.CancelledError:
                status = self._refetch(job_id)
                if (
                    status
                    and status["state"] == "cancelled"
                    and not asyncio.current_task().cancelling()
                ):
                    return status
                raise
            except TimeoutError:
                await self._retry_or_fail(job_id, "Research timed out", retryable=True)
                return self._refetch(job_id)
            except Exception as exc:
                log.exception("Research job failed: %s", job_id)
                await self._retry_or_fail(job_id, str(exc))
                return self._refetch(job_id)
            finally:
                self._active_job = None
                self._active_task = None

    async def cancel(self, job_id):
        status = self._refetch(job_id)
        if not status:
            raise KeyError(job_id)
        if status["state"] == "saving":
            raise ValueError("The note is already being saved. Wait for completion.")
        if status["state"] in ("completed", "failed", "cancelled"):
            return status
        await self.update_state(job_id, "cancelled", error="Cancelled")
        if self._active_job == job_id and self._active_task:
            self._active_task.cancel()
        return self._refetch(job_id)

    async def retry(self, job_id):
        status = self._refetch(job_id)
        if not status:
            raise KeyError(job_id)
        if status["state"] not in ("failed", "cancelled"):
            raise ValueError("Only failed or cancelled jobs can be retried")
        self._conn.execute(
            "UPDATE jobs SET state='pending', attempts=0, retry_at=NULL, progress=0, error=NULL, started=NULL, completed=NULL WHERE id=?",
            (job_id,),
        )
        self._conn.commit()
        self._wake.set()
        return self._refetch(job_id)

    async def _retry_or_fail(self, job_id, error, *, retryable=False):
        row = self._conn.execute("SELECT attempts FROM jobs WHERE id=?", (job_id,)).fetchone()
        if retryable and row and row[0] < 3:
            retry_at = (
                datetime.now(UTC)
                + timedelta(seconds=30 * 2 ** max(0, row[0] - 1) + random.uniform(0, 10))
            ).isoformat()
            self._conn.execute(
                "UPDATE jobs SET state='pending', error=?, retry_at=? WHERE id=?",
                (error, retry_at, job_id),
            )
            self._conn.commit()
        else:
            await self.update_state(job_id, "failed", error=error)

    async def _process_job(self, job_id):
        row = self._conn.execute(
            "SELECT * FROM jobs WHERE id=? AND state='pending' AND (retry_at IS NULL OR retry_at <= ?)",
            (job_id, datetime.now(UTC).isoformat()),
        ).fetchone()
        if row is None:
            return self._refetch(job_id)
        claimed = self._conn.execute(
            "UPDATE jobs SET state='scraping', attempts=attempts+1, error=NULL, retry_at=NULL WHERE id=? AND state='pending'",
            (job_id,),
        )
        self._conn.commit()
        if not claimed.rowcount:
            return self._refetch(job_id)
        job = ResearchJob(row)
        await self.update_state(job.id, "scraping", progress=10)

        # Phase 1: Scrape URL (bounded read — never buffer an unbounded body)
        try:
            import aiohttp

            timeout = aiohttp.ClientTimeout(total=15)
            headers = {"User-Agent": "Mozilla/5.0 (compatible; uCore-Scraper/1.0)"}
            async with aiohttp.ClientSession(timeout=timeout, headers=headers) as sess:
                async with sess.get(job.url) as resp:
                    if not resp.ok:
                        await self._retry_or_fail(
                            job.id,
                            f"Source returned HTTP {resp.status}",
                            retryable=resp.status in (408, 429) or resp.status >= 500,
                        )
                        return self._refetch(job.id)
                    raw = await resp.content.read(MAX_FETCH_BYTES + 1)
                    if len(raw) > MAX_FETCH_BYTES:
                        log.warning("Research job %s payload exceeded %s-byte cap; truncating", job.id, MAX_FETCH_BYTES)
                    encoding = resp.charset or "utf-8"
                    html = raw[:MAX_FETCH_BYTES].decode(encoding, errors="replace")
                    final_url = str(resp.url)
                    captured_at = datetime.now(UTC).isoformat()
            from app.api.chat import _html_body_text, _html_desc, _html_title

            title = _html_title(html, job.url)
            description = _html_desc(html)
            text = _html_body_text(html)
            page_meta = extract_html_metadata(html)
            source_uid = web_source_uid(final_url)
            source_revision = payload_sha256(html)
            await self.update_state(job.id, "summarising", progress=40)
        except Exception as e:
            await self._retry_or_fail(
                job.id,
                str(e),
                retryable=isinstance(e, (TimeoutError, aiohttp.ClientConnectionError)),
            )
            return self._refetch(job.id)

        # Dedupe before summarising: exact source+payload already saved in the
        # destination Binder completes with zero writes, no model call, no new
        # citation line. Same payload under a different URL still saves below
        # (provenance differs) and is flagged via ``content_duplicate_of``.
        prior = await asyncio.to_thread(
            self._find_existing_capture, job, final_url, source_uid, source_revision,
        )
        if prior and prior.get("duplicate"):
            result = {**prior, "title": title}
            # Mirror _save_document: the duplicate receipt carries the job's
            # explicit mission link; a shared-Binder duplicate with no job
            # mission still records none.
            mission_id = getattr(job, "mission_id", None)
            if mission_id:
                result["mission_id"] = mission_id
            await self.update_state(job.id, "completed", progress=100, result=json.dumps(result))
            return self._refetch(job.id)

        # Phase 2: Summarise via ChatUI (machine-generated, labelled unverified
        # in the saved document — never presented as a verified fact).
        warning = None
        summary = ""
        try:
            from app.api.chat import get_router

            router = get_router()
            prompt = (
                f"Summarise concisely. Include key points, main argument, "
                f"and 3-5 suggested tags with # prefix. Use markdown.\n\n"
                f"Title: {title}\n\n{text[:4000]}"
            )
            # ``settings.ollama_default_model`` is the bare model name; the
            # provider router strips the ``ollama/`` prefix when present.
            model_setting = str(getattr(settings, "ollama_default_model", "") or "").strip()
            model = model_setting if "/" in model_setting else f"ollama/{model_setting or 'qwen2.5-coder:3b'}"
            sr = await asyncio.wait_for(
                router.chat(
                    messages=[{"role": "user", "content": prompt}],
                    model=model,
                    temperature=0.3,
                ),
                timeout=120,
            )
            summary = sr.get("content", description)
            await self.update_state(job.id, "saving", progress=70)
        except Exception:
            warning = "Saved the source without a summary because the local model was unavailable."
            summary = f"## {title}\n\n{description}\n\n*Source: [{job.url}]({job.url})*"

        # Phase 3: Save to vault binder
        try:
            result = await asyncio.to_thread(
                self._save_document, job, title, description, summary,
                payload=html, captured_at=captured_at, final_url=final_url,
                retrieved_text=text, page_meta=page_meta,
                content_duplicate_of=(prior or {}).get("content_duplicate_of"),
            )
            if warning:
                result["warning"] = warning
            # Auto-score: token count + source quality → 0-5
            auto_score = min(5, round((len(summary) / 500) + (1 if description else 0), 1))
            result["score"] = auto_score
            result = json.dumps(result)
            await self.update_state(job.id, "completed", progress=100, result=result)
        except Exception as e:
            await self.update_state(job.id, "failed", error=f"Save error: {e}")

        return self._refetch(job.id)

    @staticmethod
    def _destination_dir(job, binder: str, layer: str) -> Path:
        """Resolve the Binder documents dir on the chosen layer.

        User-layer existing Binders keep `binder_engine` resolution (docs/
        layout); the shared layer is a plain folder under the shared vault
        root (D2) — ``binder_engine`` stays user-only.
        """
        normalised = str(layer or "user").strip().lower() or "user"
        if normalised == "public":
            # Fail closed even when the canon root does not exist on disk.
            raise CanonWriteDenied("Research cannot write to Layer 0 canon (public vault)")
        layer_root = ResearchQueue._layer_root(layer).resolve()
        folder = (layer_root / binder).resolve()
        if layer != "shared" and "/" not in binder and "\\" not in binder:
            try:
                resolved = binder_engine.get_binder_documents_dir(binder)
            except Exception:
                resolved = None
            if resolved is not None:
                docs = Path(resolved).resolve()
                # Existing-Binder docs win whenever they live under a
                # writable (non-canon) root: tests point ``binder_engine``
                # at a tmp vault while ``settings`` still names the real
                # vault, and production keeps both in agreement.
                try:
                    assert_writable(docs)
                except Exception:
                    docs = None
                if docs is not None:
                    return docs
        if not folder.is_relative_to(layer_root) or folder == layer_root:
            raise ValueError("Binder must be within your vault")
        return folder

    @staticmethod
    def _find_existing_capture(job, final_url=None, source_uid=None, source_revision=None):
        """Lookup prior captures in the destination Binder (read-only).

        Returns an exact-duplicate receipt (``duplicate: true``) when uid +
        revision already exist, a ``content_duplicate_of`` hint when only the
        payload matches under another URL, else ``None``.
        """
        binder = ResearchQueue._resolve_binder(job)
        layer = str(getattr(job, "vault_layer", "user") or "user").strip().lower()
        vault_dir = ResearchQueue._destination_dir(job, binder, layer)
        if not vault_dir.is_dir():
            return None
        uid = source_uid or web_source_uid(final_url or getattr(job, "url", "") or "")
        revision = source_revision
        content_match: dict[str, Any] | None = None
        for path in sorted(vault_dir.glob("*.md")):
            if path.name == "CITATIONS.md":
                continue
            try:
                front, _body = extract_frontmatter(path.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            if not isinstance(front, dict) or not front:
                continue
            intake = front.get("intake") if isinstance(front.get("intake"), dict) else {}
            existing_uid = front.get("uid")
            existing_revision = front.get("source_revision") or intake.get("payload_sha256")
            if existing_uid == uid and revision and existing_revision == revision:
                return {
                    "file": str(path), "title": front.get("title") or path.stem,
                    "binder": binder, "vault_layer": layer,
                    "duplicate": True, "uid": uid, "source_revision": revision,
                }
            if content_match is None and revision and existing_revision == revision and existing_uid != uid:
                content_match = {"file": str(path), "uid": existing_uid, "source_revision": existing_revision}
        if content_match is not None:
            return {"content_duplicate_of": content_match["file"]}
        return None

    @staticmethod
    def _layer_root(layer: str | None) -> Path:
        """Resolve a writable vault layer root; ``public`` never resolves."""
        normalised = str(layer or "user").strip().lower() or "user"
        if normalised == "public":
            # Fail closed: even a missing canon root is never a writable layer.
            raise CanonWriteDenied("Research cannot write to Layer 0 canon (public vault)")
        if normalised not in LAYER_ROOT_ATTR:
            raise ValueError(f"Unknown vault_layer: {layer}")
        return Path(getattr(settings, LAYER_ROOT_ATTR[normalised]))

    @staticmethod
    def _resolve_binder(job) -> str:
        """Resolve the result Binder at save time, never from a shared Binder."""
        binder = getattr(job, "binder", None)
        if binder:
            return binder
        mission_id = getattr(job, "mission_id", None)
        if mission_id:
            from app.services.workflow_manager import WorkflowManager

            mission = WorkflowManager().get_mission(mission_id)
            if mission and mission.get("binder"):
                return mission["binder"]
        return "research"

    @staticmethod
    def _save_document(job, title, description, summary, *, payload=None, captured_at=None, final_url=None,
                       retrieved_text=None, page_meta=None, content_duplicate_of=None):
        """Keep filesystem work off the event loop; preserve existing notes.

        K02 shape: stable ``web:`` uid + ``source_revision`` (payload hash),
        feed-style filename ``{slug}-{identity[:12]}-{revision[:12]}.md``,
        ``## Retrieved text`` evidence separate from the labelled unverified
        ``## Summary``, declared-only author/published/licence metadata, and
        Personal/Shared layer routing with a canon guard at write time.
        Legacy calls without ``payload`` keep the job-id filename and uid so
        recovered-job idempotency (same job, same file) still holds.
        """
        binder = ResearchQueue._resolve_binder(job)
        layer = str(getattr(job, "vault_layer", "user") or "user").strip().lower() or "user"
        vault_dir = ResearchQueue._destination_dir(job, binder, layer)
        vault_dir.mkdir(parents=True, exist_ok=True)
        # Defence in depth: the final path must never be Layer 0 canon, even
        # for a forged DB row that bypassed the API/enqueue refusal.
        assert_writable(vault_dir)
        safe = "".join(c for c in title if c.isalnum() or c in " _-")[:80]
        safe = safe.strip().replace(" ", "-") or "untitled"
        payload_text = payload if payload is not None else summary
        revision = payload_sha256(payload_text)
        source_url = final_url or job.url
        uid = web_source_uid(source_url) if payload is not None else job.id
        identity = uid.removeprefix("web:")
        filename = f"{safe}-{identity[:12]}-{revision[:12]}.md" if payload is not None else f"{safe}-{job.id}.md"
        fp = vault_dir / filename
        temporary = fp.with_suffix(".md.tmp")
        metadata: dict[str, Any] = {
            "title": title, "uid": uid, "tags": job.tags, "binder": binder,
            "requested_url": job.url, "vault_layer": layer,
            "source_revision": revision,
        }
        if payload is not None and final_url:
            metadata["source_url"] = normalize_source_url(final_url)
        # Explicit Mission -> result link, recorded only when the job carried
        # one at enqueue; a shared Binder never attributes a result to a Mission.
        mission_id = getattr(job, "mission_id", None)
        if mission_id:
            metadata["mission_id"] = mission_id
        meta = dict(page_meta or {})
        if payload is not None and not meta:
            try:
                meta = extract_html_metadata(str(payload_text))
            except Exception:
                meta = {}
        if meta.get("author"):
            metadata["author"] = meta["author"]
        if meta.get("published"):
            metadata["published"] = meta["published"]
        metadata["licence"] = meta.get("licence") or "unknown"
        metadata["redistribution"] = meta.get("redistribution") or "unknown"
        if content_duplicate_of:
            metadata["content_duplicate_of"] = content_duplicate_of
        evidence = (retrieved_text or "").strip()
        if payload is not None and evidence:
            body = (
                f"# {title}\n\n> Source: [{job.url}]({job.url})\n\n"
                f"## Retrieved text\n\n{evidence[:RETRIEVED_TEXT_CAP]}\n\n"
                f"## Summary\n\n"
                f"> Machine-generated summary — unverified. Treat as a draft, "
                f"not a verified fact; check against the retrieved text above.\n\n"
                f"{summary}"
            )
        elif payload is not None:
            body = (
                f"# {title}\n\n> Source: [{job.url}]({job.url})\n\n"
                f"## Summary\n\n"
                f"> Machine-generated summary — unverified. Treat as a draft, "
                f"not a verified fact.\n\n{summary}"
            )
        else:
            body = f"# {title}\n\n> Source: [{job.url}]({job.url})\n\n{summary}"
        temporary.write_text(
            render_intake_markdown(
                body,
                metadata,
                source=final_url or job.url,
                source_kind="web",
                captured_at=captured_at or datetime.now(UTC).isoformat(),
                payload=payload_text,
            ),
            encoding="utf-8",
        )
        if not fp.exists():
            temporary.replace(fp)
        else:
            temporary.unlink(missing_ok=True)
        cp = vault_dir / "CITATIONS.md"
        cit = f"- [{title}]({job.url}) — job {job.id}\n"
        # Append rather than replacing the user's citation file. A recovered job
        # has the same ID, so it cannot add the same citation again.
        existing = cp.read_text(encoding="utf-8") if cp.exists() else ""
        if cit not in existing:
            with cp.open("a", encoding="utf-8") as stream:
                stream.write(("# Citations\n\n" if not existing else "") + cit)
        result: dict[str, Any] = {
            "file": str(fp), "title": title, "binder": binder,
            "vault_layer": layer, "uid": uid, "source_revision": revision,
            "duplicate": False,
        }
        if payload is not None:
            result["licence"] = metadata["licence"]
        if content_duplicate_of:
            result["content_duplicate_of"] = content_duplicate_of
        if mission_id:
            result["mission_id"] = mission_id
        return result

    def _refetch(self, job_id):
        row = self._conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return ResearchJob(row).to_dict() if row else None
