"""Bounded shared curation pipeline -- pure deterministic core (K10, ``8707b``).

One explicitly selected batch of vault/shared files is inventoried,
normalized, classified, reconciled and validated with deterministic output.
Pass 1 is **dry-run only**: every stage is a pure function of the selected
refs and the server-resolved roots; nothing is written to Vault, Shared,
seed or canon, and source bytes are never modified.

Batch contract (D6): refs are ``{"root": "user"|"shared", "path": "<relative>"}``
objects resolved server-side under ``settings.vault_paths()``. Absolute
paths, traversal, symlinks, directories, the ``public`` (canon) root and
missing files are refused by name. Caller-supplied filesystem paths are
never accepted.

Determinism: the report (``ucore.curation/1``) is canonical-sorted JSON;
its content digest covers schema + items only -- never timestamps, the job
envelope or the optional-AI block -- so the same batch always produces the
same digest and diff, with an adviser on or off.

Classify labels (D7, the K11 content contract): ``personal`` / ``shared``
are the item's layer; a licence-allowed item is promoted to ``seed``
(shared root) or ``shared`` (user root); ``canon`` is in the vocabulary but
never assigned in pass 1 (canon promotion is K03/K09 territory); an
unknown licence is never guessed -- the item is ``needs-attention``.
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import logging
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Awaitable, Callable

import yaml

from app.core.settings import settings
from app.services.markdown_import_pipeline import (
    RELEASE_LICENCE_IDS,
    check_intake_markdown,
    classify_licence,
    convert_content_to_markdown,
    normalize_source_url,
    payload_sha256,
    render_intake_markdown,
    web_source_uid,
)

REPORT_SCHEMA = "ucore.curation/1"
STAGES = ("inventory", "normalize", "classify", "reconcile", "validate")
CLASSIFY_LABELS = ("personal", "shared", "seed", "canon", "needs-attention")
CURATABLE_ROOTS = ("user", "shared")
MAX_BATCH_ITEMS = 50
MAX_FILE_BYTES = 5 * 1024 * 1024
# Deterministic stamp for items with no recorded capture time: provenance
# the pipeline itself cannot know is never invented from the wall clock.
EPOCH_STAMP = "1970-01-01T00:00:00+00:00"

_FRONTMATTER_RE = re.compile(r"^---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|$)", re.M | re.S)

# An adviser is an optional callable ``adviser(items) -> list[dict]`` whose
# suggestions are recorded as draft-only trace (S4); it never mutates items.
Adviser = Callable[[list[dict[str, Any]]], list[dict[str, Any]]]


class CurationRefused(ValueError):
    """A batch ref or the requested mode was refused before any work ran."""


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _public(item: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in item.items() if not key.startswith("_")}


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str | None]:
    """Best-effort frontmatter read: ``(mapping, error)``; never raises."""
    if not text or text.partition("\n")[0].rstrip() != "---":
        return {}, None
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, "Unclosed Markdown frontmatter"
    try:
        parsed = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return {}, "Invalid Markdown frontmatter"
    if parsed is None:
        return {}, None
    if not isinstance(parsed, dict):
        return {}, "Markdown frontmatter must be a mapping"
    return parsed, None


def _strip_frontmatter(text: str) -> str:
    """Body below any frontmatter block (the stable payload for stamping)."""
    if not text or text.partition("\n")[0].rstrip() != "---":
        return text
    match = _FRONTMATTER_RE.match(text)
    return text[match.end():].lstrip("\r\n") if match else text


def _default_roots() -> dict[str, Path]:
    return settings.vault_paths()


def resolve_refs(refs: Any, roots: dict[str, Path] | None = None) -> list[dict[str, Any]]:
    """Resolve explicit batch refs to internal items, refusing unsafe refs.

    Returns internal items (private ``_text``/``_path`` keys included) sorted
    by canonical ``root:path`` ref with exact duplicates removed. Raises
    :class:`CurationRefused` naming the first offending ref.
    """
    if not isinstance(refs, list) or not refs:
        raise CurationRefused("A curation batch needs at least one explicit item ref.")
    if len(refs) > MAX_BATCH_ITEMS:
        raise CurationRefused(
            f"Curation batch is capped at {MAX_BATCH_ITEMS} items (got {len(refs)})."
        )
    roots = roots or _default_roots()
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for ref in refs:
        if not isinstance(ref, dict):
            raise CurationRefused("Each curation ref must be an object {root, path}.")
        root = str(ref.get("root") or "").strip()
        rel = str(ref.get("path") or "").strip()
        if root == "public":
            raise CurationRefused(
                "The public (canon) root is not curatable in pass 1; "
                "canon promotion is K03/K09 territory."
            )
        if root not in CURATABLE_ROOTS:
            raise CurationRefused(f"Unknown curation root: {root!r} (expected user or shared).")
        if not rel or Path(rel).is_absolute() or rel.startswith(("/", "\\")):
            raise CurationRefused(f"Curation ref path must be relative: {rel!r}")
        parts = [part for part in rel.replace("\\", "/").split("/") if part not in ("", ".")]
        if not parts or any(part == ".." for part in parts):
            raise CurationRefused(f"Path traversal in curation ref: {rel!r}")
        rel_path = "/".join(parts)
        canonical_ref = f"{root}:{rel_path}"
        if canonical_ref in seen:
            continue
        seen.add(canonical_ref)
        base = Path(roots[root]).expanduser().resolve()
        candidate = base
        for part in parts:  # refuse a symlink at any component, like preservation_gate
            candidate = candidate / part
            if candidate.is_symlink():
                raise CurationRefused(f"Symlinked curation ref refused: {canonical_ref}")
        resolved = candidate.resolve()
        try:
            resolved.relative_to(base)
        except ValueError:
            raise CurationRefused(f"Curation ref escapes its root: {canonical_ref}") from None
        if not resolved.is_file():
            raise CurationRefused(f"Curation ref is not an existing file: {canonical_ref}")
        if resolved.stat().st_size > MAX_FILE_BYTES:
            raise CurationRefused(
                f"Curation ref exceeds the {MAX_FILE_BYTES}-byte pass-1 cap: {canonical_ref}"
            )
        items.append({"ref": canonical_ref, "root": root, "rel_path": rel_path, "_path": resolved})
    items.sort(key=lambda item: item["ref"])
    return items


def _load_items(refs: Any, roots: dict[str, Path] | None = None) -> list[dict[str, Any]]:
    """Resolve refs and read each source once (read-only; sources untouched)."""
    items = resolve_refs(refs, roots=roots)
    for item in items:
        path: Path = item["_path"]
        data = path.read_bytes()
        text = data.decode("utf-8", errors="replace")
        frontmatter, fm_error = _parse_frontmatter(text)
        intake_state, intake_issues = check_intake_markdown(text)
        intake = frontmatter.get("intake") if isinstance(frontmatter.get("intake"), dict) else None
        licence_raw = frontmatter.get("licence") or frontmatter.get("license")
        licence, redistribution = classify_licence(
            str(licence_raw) if licence_raw is not None else None
        )
        sha256 = _sha256_bytes(data)
        declared_uid = frontmatter.get("uid")
        source_url = None
        if intake and isinstance(intake.get("source"), str):
            source_url = intake["source"]
        elif isinstance(frontmatter.get("source"), str):
            source_url = frontmatter["source"]
        if isinstance(declared_uid, str) and declared_uid.strip():
            uid = declared_uid.strip()
        elif source_url and source_url.strip().lower().startswith(("http://", "https://")):
            uid = web_source_uid(normalize_source_url(source_url))
        else:
            uid = None
        source_revision = (
            str(intake["payload_sha256"])
            if intake and isinstance(intake.get("payload_sha256"), str)
            else sha256
        )
        item.update({
            "_text": text,
            "_frontmatter": frontmatter,
            "sha256": sha256,
            "size": len(data),
            "uid": uid,
            "source_revision": source_revision,
            "intake": {
                "state": intake_state,
                "issues": intake_issues,
                "digest": _sha256_bytes(_canonical(intake).encode("utf-8")) if intake else None,
            },
            "frontmatter": {
                "licence": licence,
                "redistribution": redistribution,
                **({"title": frontmatter["title"]} if isinstance(frontmatter.get("title"), str) else {}),
                **({"error": fm_error} if fm_error else {}),
            },
        })
    return items


def normalize_text(item: dict[str, Any]) -> str:
    """Render one loaded item through the intake pipeline (in-memory only).

    Byte-stable: normalizing the rendered output again reproduces it
    exactly, because stamping derives from the frontmatter-stripped body
    plus the authored intake fields, never the wall clock.
    """
    text = item["_text"]
    converted = convert_content_to_markdown(text)
    frontmatter = item.get("_frontmatter") or {}
    intake = frontmatter.get("intake") if isinstance(frontmatter.get("intake"), dict) else {}
    source_kind = intake.get("source_kind") if intake.get("source_kind") in ("local", "web", "feed") else "local"
    source = intake.get("source") if isinstance(intake.get("source"), str) and intake["source"].strip() else item["ref"]
    captured_at = intake.get("captured_at") if isinstance(intake.get("captured_at"), str) and intake["captured_at"].strip() else EPOCH_STAMP
    payload = _strip_frontmatter(converted.markdown)
    return render_intake_markdown(
        converted.markdown, {},
        source=source, source_kind=source_kind, captured_at=captured_at,
        payload=payload, preserve_frontmatter=True,
    )


def stage_inventory(refs: Any, roots: dict[str, Path] | None = None) -> list[dict[str, Any]]:
    """Stage 1: hash, size, UID/revision and intake digest per selected item."""
    return [_public(item) for item in _load_items(refs, roots=roots)]


def stage_normalize(refs: Any, roots: dict[str, Path] | None = None) -> list[dict[str, Any]]:
    """Stage 2: intake-pipeline normalization in memory (dry-run diff only)."""
    items = _load_items(refs, roots=roots)
    for item in items:
        try:
            normalized = normalize_text(item)
            normalize_error = None
        except ValueError as exc:
            normalized = item["_text"]
            normalize_error = str(exc)
        item["normalized_sha256"] = _sha256_bytes(normalized.encode("utf-8"))
        item["changed"] = normalized != item["_text"]
        item["diff"] = "".join(difflib.unified_diff(
            item["_text"].splitlines(keepends=True),
            normalized.splitlines(keepends=True),
            fromfile=f"a/{item['ref']}", tofile=f"b/{item['ref']}",
        ))
        if normalize_error:
            item["normalize_error"] = normalize_error
        item["_normalized_text"] = normalized
    return [_public(item) for item in items]


def _classify(item: dict[str, Any]) -> tuple[str, list[str]]:
    licence = item["frontmatter"]["licence"]
    if licence == "unknown":
        return "needs-attention", ["licence_unknown"]
    allowed = licence in RELEASE_LICENCE_IDS
    if allowed and item["root"] == "shared":
        return "seed", ["licence_allowed", "shared_root"]
    if allowed and item["root"] == "user":
        return "shared", ["licence_allowed", "user_root"]
    return ("personal" if item["root"] == "user" else "shared"), ["layer_only"]


def stage_classify(refs: Any, roots: dict[str, Path] | None = None) -> list[dict[str, Any]]:
    """Stage 3: deterministic licence/layer labels (rules only, no guessing)."""
    items = _load_items(refs, roots=roots)
    for item in items:
        label, reasons = _classify(item)
        item["label"] = label
        item["reasons"] = reasons
    return [_public(item) for item in items]


def stage_reconcile(refs: Any, roots: dict[str, Path] | None = None) -> list[dict[str, Any]]:
    """Stage 4: dedupe by content hash and web UID; original IDs preserved."""
    items = _load_items(refs, roots=roots)
    by_hash: dict[str, str] = {}
    by_uid: dict[str, str] = {}
    for item in items:  # already sorted by ref: first occurrence is canonical
        item["content_duplicate_of"] = by_hash.get(item["sha256"])
        item["uid_duplicate_of"] = by_uid.get(item["uid"]) if item["uid"] else None
        item["duplicate"] = item["content_duplicate_of"] is not None
        by_hash.setdefault(item["sha256"], item["ref"])
        if item["uid"]:
            by_uid.setdefault(item["uid"], item["ref"])
    return [_public(item) for item in items]


def _preflight() -> Any:
    from app.services.knowledge_overlay import KnowledgeOverlayResolver

    return KnowledgeOverlayResolver()


def stage_validate(refs: Any, roots: dict[str, Path] | None = None) -> list[dict[str, Any]]:
    """Stage 5: intake + preflight leak/frontmatter/licence checks.

    Credential/home-path leaks, invalid frontmatter and unknown licence are
    errors; untracked intake is a warning. Status is ``error``,
    ``needs-attention`` (classify label) or ``ok``.
    """
    resolver = _preflight()
    items = _load_items(refs, roots=roots)
    for item in items:
        label, reasons = _classify(item)
        item["label"] = label
        item["reasons"] = reasons
        errors: list[str] = []
        warnings: list[str] = []
        if item["frontmatter"].get("error"):
            errors.append(f"frontmatter_invalid: {item['frontmatter']['error']}")
        try:
            normalized = normalize_text(item)
        except ValueError as exc:
            normalized = item["_text"]
            errors.append(f"normalize_failed: {exc}")
        intake_state, intake_issues = check_intake_markdown(normalized)
        if intake_state == "invalid":
            errors.extend(f"intake_invalid: {issue}" for issue in intake_issues)
        elif intake_state == "untracked":
            warnings.append("intake_untracked")
        lint = resolver.lint_preflight(normalized, item["rel_path"])
        errors.extend(f"preflight_error: {error}" for error in lint.get("errors") or [])
        warnings.extend(lint.get("warnings") or [])
        if label == "needs-attention":
            errors.append("licence_unknown")
        item["errors"] = errors
        item["warnings"] = warnings
        item["status"] = "error" if errors else ("needs-attention" if label == "needs-attention" else "ok")
    return [_public(item) for item in items]


_STAGE_FUNCS = {
    "inventory": stage_inventory,
    "normalize": stage_normalize,
    "classify": stage_classify,
    "reconcile": stage_reconcile,
    "validate": stage_validate,
}


def _merge_stage_items(stage_outputs: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Merge cumulative stage outputs into final per-item report rows."""
    merged: dict[str, dict[str, Any]] = {}
    for stage in STAGES:
        for item in stage_outputs.get(stage) or []:
            row = merged.setdefault(item["ref"], {})
            for key, value in item.items():
                if key not in ("diff",) or stage == "normalize":
                    row[key] = value
    return [merged[ref] for ref in sorted(merged)]


def build_report(
    stage_outputs: dict[str, list[dict[str, Any]]],
    *,
    adviser: Adviser | None = None,
) -> dict[str, Any]:
    """Assemble the canonical ``ucore.curation/1`` report + content digest.

    The digest excludes the ``ai`` block and summary, so an adviser cannot
    change deterministic stages. Adviser suggestions are trace-only:
    ``applied`` is forced ``False`` and ``output_kind`` forced ``draft``.
    """
    items = _merge_stage_items(stage_outputs)
    ai: dict[str, Any] = {
        "enabled": adviser is not None,
        "status": "not-run" if adviser is None else "ok",
        "applied": False,
        "output_kind": "draft",
        "suggestions": [],
    }
    if adviser is not None:
        suggestions = adviser([dict(item) for item in items]) or []
        cleaned: list[dict[str, Any]] = []
        for suggestion in suggestions:
            if not isinstance(suggestion, dict):
                continue
            cleaned.append({
                **{key: value for key, value in suggestion.items() if key not in ("applied", "output_kind")},
                "applied": False,
                "output_kind": "draft",
            })
        ai["suggestions"] = cleaned
    by_label = {label: 0 for label in CLASSIFY_LABELS}
    for item in items:
        label = item.get("label", "needs-attention")
        by_label[label] = by_label.get(label, 0) + 1
    summary = {
        "items": len(items),
        "ok": sum(1 for item in items if item.get("status") == "ok"),
        "needs_attention": sum(1 for item in items if item.get("status") == "needs-attention"),
        "error": sum(1 for item in items if item.get("status") == "error"),
        "duplicates": sum(1 for item in items if item.get("duplicate")),
        "by_label": by_label,
    }
    core = {"schema": REPORT_SCHEMA, "dry_run": True, "items": items}
    digest = _sha256_bytes(_canonical(core).encode("utf-8"))
    return {"schema": REPORT_SCHEMA, "dry_run": True, "digest": digest,
            "items": items, "summary": summary, "ai": ai}


def run_pipeline(
    refs: Any,
    roots: dict[str, Path] | None = None,
    *,
    adviser: Adviser | None = None,
) -> dict[str, Any]:
    """Run all five pure stages over ``refs`` and return the report."""
    stage_outputs = {stage: _STAGE_FUNCS[stage](refs, roots=roots) for stage in STAGES}
    return build_report(stage_outputs, adviser=adviser)


# ===========================================================================
# Durable bounded job queue (S2) -- modelled on ``RoundtableQueue``.
#
# SQLite under ``$UDOS_HOME/runtime/curation/curation.db`` (removal = delete
# that visible file), single-flight, per-stage incremental persistence,
# restart resumes at the first missing stage, cooperative cancel between
# stages, attempts 3 / depth 20 / per-job deadline, ``auto_retry`` false.
# Pass 1 is dry-run only: ``dry_run=False`` is refused at enqueue.
# ===========================================================================

log = logging.getLogger("ucore.curation_jobs")

MAX_ATTEMPTS = 3
QUEUE_DEPTH_CAP = 20
JOB_TIMEOUT_SECONDS = 120
TERMINAL = ("completed", "failed", "cancelled")
ACTIVE_STATES = ("queued", "inventoring", "normalizing", "classifying", "reconciling", "validating")
STAGE_STATE = {"inventory": "inventoring", "normalize": "normalizing", "classify": "classifying", "reconcile": "reconciling", "validate": "validating"}
STAGE_PROGRESS = {"inventoring": 20, "normalizing": 40, "classifying": 60, "reconciling": 80, "validating": 95}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS curation_jobs (
    id TEXT PRIMARY KEY,
    refs TEXT DEFAULT '[]',
    title TEXT DEFAULT '',
    dry_run INTEGER DEFAULT 1,
    state TEXT DEFAULT 'queued',
    progress INTEGER DEFAULT 0,
    stage_outputs TEXT DEFAULT '{}',
    report TEXT,
    diff TEXT DEFAULT '',
    error TEXT,
    attempts INTEGER DEFAULT 0,
    mission_id TEXT,
    created TEXT NOT NULL,
    started TEXT,
    updated TEXT,
    completed TEXT
);
CREATE INDEX IF NOT EXISTS idx_cur_jobs_state ON curation_jobs(state);
CREATE INDEX IF NOT EXISTS idx_cur_jobs_mission ON curation_jobs(mission_id);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def curation_db_path() -> Path:
    return Path(settings.udos_home) / "runtime" / "curation" / "curation.db"


def _loads(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback
    return parsed


def job_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Full job record for the API/Queue projection (never source bodies)."""
    report = _loads(row["report"], None)
    if not isinstance(report, dict):
        report = None
    outputs = _loads(row["stage_outputs"], {})
    stages_done = [s for s in STAGES if isinstance(outputs, dict) and s in outputs]
    ref_count = len(_loads(row["refs"], []))
    return {
        "id": row["id"], "source_id": row["id"], "kind": "curation",
        "title": row["title"] or f"Curation: {ref_count} item(s)",
        "state": row["state"], "progress": row["progress"],
        "progress_pct": row["progress"], "dry_run": bool(row["dry_run"]),
        "items": ref_count, "stages_completed": stages_done,
        "report": report, "diff": row["diff"] or "",
        "error": row["error"], "attempts": row["attempts"],
        "saved": False, "knowledge_layer": "personal-proposal",
        "mission_id": row["mission_id"] if "mission_id" in row.keys() else None,
        "created": row["created"], "started": row["started"],
        "updated": row["updated"], "completed": row["completed"],
    }


class CurationQueue:
    """Single-flight durable dry-run curation jobs over the pure core."""

    def __init__(self, db_path: Path | None = None, *, roots: dict[str, Path] | None = None,
                 stage_delay: float = 0.0,
                 stage_hook: Callable[[str, str], Awaitable[None] | None] | None = None) -> None:
        db_path = db_path or curation_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._roots = roots
        self.roots = roots  # public seam for tests/diagnostics
        self._stage_delay = float(stage_delay or 0.0)
        self._stage_hook = stage_hook
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()
        self._wake = asyncio.Event()
        self._worker: asyncio.Task | None = None
        self._active_task: asyncio.Task | None = None
        self._active_job: str | None = None

    @contextmanager
    def _write_lock(self):
        yield

    async def start(self):
        if self._worker and not self._worker.done():
            return
        # Restart recovery: interrupted jobs requeue at their first missing
        # stage (persisted stage outputs stand); attempts cap bounds the loop.
        active = "','".join(ACTIVE_STATES)
        self._conn.execute(
            f"UPDATE curation_jobs SET state='queued', error='Interrupted by service restart', updated=? "
            f"WHERE state IN ('{active}') AND attempts < ?", (_now(), MAX_ATTEMPTS))
        self._conn.execute(
            f"UPDATE curation_jobs SET state='failed', error='Interrupted by service restart', completed=?, updated=? "
            f"WHERE state IN ('{active}') AND attempts >= ?", (_now(), _now(), MAX_ATTEMPTS))
        self._conn.commit()
        self._worker = asyncio.create_task(self._run(), name="curation-worker")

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
                log.exception("Curation worker cycle failed")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=30)
            except TimeoutError:
                pass

    async def enqueue(self, refs: Any, *, mission_id: str | None = None,
                      dry_run: bool = True, title: str = "") -> dict:
        """Validate refs against the roots and queue a dry-run job."""
        if dry_run is not True:
            raise CurationRefused(
                "Curation pass 1 is dry-run only; refusing a non-dry-run enqueue. "
                "Apply/write legs are deferred (K03/K09)."
            )
        if mission_id is not None:
            mission_id = str(mission_id).strip()
            try:
                uuid.UUID(mission_id)
            except ValueError:
                raise ValueError("Invalid mission ID") from None
        # Fail fast on unsafe refs before anything is persisted.
        resolve_refs(refs, roots=self._roots)
        placeholders = ",".join("?" for _ in ACTIVE_STATES)
        active = self._conn.execute(
            f"SELECT count(*) FROM curation_jobs WHERE state IN ({placeholders})",
            ACTIVE_STATES).fetchone()[0]
        if active >= QUEUE_DEPTH_CAP:
            raise ValueError(
                f"Curation queue is full ({QUEUE_DEPTH_CAP} active jobs). "
                "Wait for existing jobs to finish.")
        job_id = str(uuid.uuid4())
        now = _now()
        safe_title = str(title or "")[:200]
        self._conn.execute(
            "INSERT INTO curation_jobs (id,refs,title,dry_run,mission_id,created,updated) "
            "VALUES (?,?,?,?,?,?,?)",
            (job_id, json.dumps(refs), safe_title, 1, mission_id, now, now))
        self._conn.commit()
        self._wake.set()
        return self.get(job_id)

    def get(self, job_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM curation_jobs WHERE id=?", (job_id,)).fetchone()
        return job_dict(row) if row else None

    def list_jobs(self, *, active_only: bool = False, limit: int = 50,
                  mission_id: str | None = None) -> list[dict]:
        states = ACTIVE_STATES if active_only else (*ACTIVE_STATES, *TERMINAL)
        placeholders = ",".join("?" for _ in states)
        query = f"SELECT * FROM curation_jobs WHERE state IN ({placeholders})"
        params: list[Any] = list(states)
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
        self._conn.execute(f"UPDATE curation_jobs SET {assignments} WHERE id=?", (*fields.values(), job_id))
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
            raise ValueError("Only failed or cancelled curation jobs can be retried")
        if job["attempts"] >= MAX_ATTEMPTS:
            raise ValueError("Curation job has reached the attempts cap")
        self._set(job_id, state="queued", error=None, completed=None)
        self._wake.set()
        return self.get(job_id)

    async def process_next(self) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM curation_jobs WHERE state='queued' ORDER BY created ASC LIMIT 1").fetchone()
        if row is None:
            return None
        return await self.process_job(row["id"])

    async def process_job(self, job_id: str) -> dict | None:
        self._active_job = job_id
        claim = self._conn.execute(
            "UPDATE curation_jobs SET attempts=attempts+1, started=COALESCE(started,?), "
            "updated=? WHERE id=? AND state='queued' AND attempts < ?",
            (_now(), _now(), job_id, MAX_ATTEMPTS))
        self._conn.commit()
        if not claim.rowcount:
            current = self._conn.execute("SELECT state, attempts FROM curation_jobs WHERE id=?", (job_id,)).fetchone()
            if current and current[0] == "queued" and current[1] >= MAX_ATTEMPTS:
                self._set(job_id, state="failed", error="Curation attempts cap reached", completed=_now())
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
        row = self._conn.execute("SELECT * FROM curation_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            return
        job = job_dict(row)
        if job["state"] == "cancelled":
            return
        refs = _loads(row["refs"], [])
        outputs: dict[str, Any] = _loads(row["stage_outputs"], {})
        if not isinstance(outputs, dict):
            outputs = {}
        deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
        try:
            # Re-validate refs at execution: roots may have moved since enqueue.
            resolve_refs(refs, roots=self._roots)
        except CurationRefused as exc:
            self._set(job_id, state="failed", error=str(exc), completed=_now())
            return
        for stage in STAGES:
            if stage in outputs:
                continue  # resume at first missing stage; never redo persisted stages
            current = self.get(job_id)
            if current is None or current["state"] == "cancelled":
                return
            if time.monotonic() >= deadline:
                self._set(job_id, state="failed", error="Curation job deadline exceeded", completed=_now())
                return
            if self._stage_delay:
                await asyncio.sleep(self._stage_delay)
            if self._stage_hook is not None:
                hooked = self._stage_hook(stage, job_id)
                if asyncio.iscoroutine(hooked):
                    await hooked
            current = self.get(job_id)
            if current is None or current["state"] == "cancelled":
                return  # cooperative cancel between stages keeps partials
            self._set(job_id, state=STAGE_STATE[stage], progress=STAGE_PROGRESS[STAGE_STATE[stage]])
            try:
                outputs[stage] = _STAGE_FUNCS[stage](refs, roots=self._roots)
            except Exception as exc:  # noqa: BLE001 - record honestly, keep partials
                self._set(job_id, state="failed", error=str(exc), completed=_now())
                return
            self._set(job_id, stage_outputs=json.dumps(outputs))
        current = self.get(job_id)
        if current is None or current["state"] == "cancelled":
            return
        report = build_report(outputs)
        diff = "\n".join(item.get("diff", "") for item in report["items"] if item.get("diff"))
        self._set(job_id, state="completed", progress=100, report=json.dumps(report),
                  diff=diff, error=None, completed=_now())


_queue: CurationQueue | None = None


def get_curation_queue(db_path: Path | None = None, **kwargs: Any) -> CurationQueue:
    global _queue
    if db_path is not None or kwargs:
        return CurationQueue(db_path, **kwargs)
    if _queue is None:
        _queue = CurationQueue()
    return _queue


async def curation_queue_ctx(app):
    """Own the durable curation worker for the uCore service lifecycle."""
    global _queue
    queue = get_curation_queue()
    await queue.start()
    try:
        yield
    finally:
        await queue.stop()
        _queue = None
