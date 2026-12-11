"""Unified Queue adapter — read-only projection over existing job stores (A07/C07).

Source workers keep owning execution, IDs, retries and cancellation. This
module only *projects* their records into one receipt shape so the Queue panel
can show workflow, research, model-download, app-install and sync work side by
side without inventing a second queue or fabricating states:

* ``mission_id`` is explicit-only. It is copied from the source record and
  never inferred from a shared Binder, the active mission, or a profile.
  Receipts with ``mission_id=None`` are excluded by ``?mission_id=`` filters.
* ``raw_state`` preserves each source's own vocabulary; ``bucket`` maps it to
  ``queued|executing|needs_attention|completed|cancelled|blocked``.
* ``retry_safe``/``auto_retry`` surface the predicates the sources already
  use (research/model transient-retry bounds, maintenance ``retry_safe`` and
  ``classify_lost``). Mutating steps (research ``saving``, app install, sync
  writes) never report ``auto_retry=True``.
* The adapter performs zero writes and exposes no cancel/retry actions.
"""
from __future__ import annotations

import inspect
import json
import logging
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

log = logging.getLogger("ucore.unified_queue")

KINDS = ("workflow", "research", "model-download", "app", "app-run", "sync", "roundtable", "curation")
BUCKETS = ("queued", "executing", "needs_attention", "completed", "cancelled", "blocked")

WORKFLOW_BUCKETS = {
    "queued": "queued", "pending": "queued",
    "running": "executing", "cancelling": "cancelled",
    "completed": "completed", "success": "completed",
    "cancelled": "cancelled",
    "interrupted": "needs_attention", "timed_out": "needs_attention",
    "failed": "needs_attention", "error": "needs_attention",
}
WORKFLOW_RESUMABLE = frozenset({"interrupted", "cancelled", "timed_out"})

RESEARCH_BUCKETS = {
    "pending": "queued",
    "scraping": "executing", "summarising": "executing", "saving": "executing",
    "completed": "completed", "cancelled": "cancelled",
    "failed": "needs_attention",
}

MODEL_BUCKETS = {
    "queued": "queued",
    "pulling": "executing", "verifying": "executing",
    "completed": "completed", "cancelled": "cancelled",
    "failed": "needs_attention",
}

ROUNDTABLE_BUCKETS = {
    "queued": "queued",
    "researching": "executing", "creating": "executing", "reviewing": "executing",
    "completed": "completed", "cancelled": "cancelled",
    "failed": "needs_attention",
}

CURATION_BUCKETS = {
    "queued": "queued",
    "inventoring": "executing", "normalizing": "executing",
    "classifying": "executing", "reconciling": "executing",
    "validating": "executing",
    "completed": "completed", "cancelled": "cancelled",
    "failed": "needs_attention",
}

APP_ATTEMPT_BUCKETS = {"failed": "needs_attention"}

APP_RUN_BUCKETS = {
    "queued": "queued",
    "preparing": "executing", "running": "executing", "cancelling": "executing",
    "completed": "completed", "cancelled": "cancelled",
    "failed": "needs_attention", "timed_out": "needs_attention",
}

CONNECTION_BUCKETS = {
    "running": "executing",
    "connected": "completed",
    "error": "needs_attention", "conflict": "needs_attention",
    "review_required": "needs_attention", "scope_required": "needs_attention",
    "permission_required": "needs_attention",
    "cancelled": "cancelled",
    "disabled": "blocked", "disconnected": "blocked",
    "setup_required": "blocked", "unsupported_platform": "blocked",
}

MAINTENANCE_BUCKETS = {
    "completed": "completed", "failed": "needs_attention",
    "needs_approval": "needs_attention", "held-uncertain": "blocked",
    "retrying": "queued",
}
MAINTENANCE_LOST_BUCKETS = {
    "reconciled": "completed", "retry-allowed": "queued",
    "held-uncertain": "blocked",
}

MAX_FETCH = 500


def _bucket(mapping: dict[str, str], raw: str | None) -> str:
    return mapping.get(str(raw or ""), "needs_attention")


def _receipt(**values: Any) -> dict[str, Any]:
    receipt: dict[str, Any] = {
        "kind": None, "source_id": None, "mission_id": None, "title": "",
        "raw_state": "", "bucket": "needs_attention", "progress_pct": None,
        "error": None, "attempts": None, "retry_safe": False,
        "auto_retry": False, "next_retry_at": None, "result_ref": None,
        "created_at": None, "started_at": None, "updated_at": None,
        "completed_at": None, "detail_url": None,
    }
    receipt.update(values)
    return receipt


def _clean_timestamp(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _attempts(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _workflow_error(steps: Any) -> str | None:
    for step in steps or []:
        if isinstance(step, dict) and not step.get("success") and step.get("error"):
            return str(step["error"])
    return None


def normalize_workflow_run(run: dict[str, Any]) -> dict[str, Any]:
    """Project one ``WorkflowManager.get_all_runs`` row."""
    status = str(run.get("status") or "")
    bucket = _bucket(WORKFLOW_BUCKETS, status)
    finished = _clean_timestamp(run.get("finished_at"))
    started = _clean_timestamp(run.get("started_at"))
    return _receipt(
        kind="workflow", source_id=str(run.get("run_id") or ""),
        mission_id=run.get("mission_id") or None,
        title=str(run.get("workflow_name") or run.get("workflow_id") or ""),
        raw_state=status, bucket=bucket,
        progress_pct=100 if bucket == "completed" else None,
        error=_workflow_error(run.get("steps")), attempts=None,
        retry_safe=status in WORKFLOW_RESUMABLE, auto_retry=False,
        result_ref={"run_id": run.get("run_id"), "workflow_id": run.get("workflow_id")},
        created_at=started, started_at=started,
        updated_at=finished or started, completed_at=finished,
        detail_url="/workflow?tab=queue",
    )


def normalize_research_job(job: dict[str, Any]) -> dict[str, Any]:
    """Project one ``ResearchQueue`` job dict."""
    state = str(job.get("state") or "")
    bucket = _bucket(RESEARCH_BUCKETS, state)
    attempts = _attempts(job.get("attempts"))
    retry_at = _clean_timestamp(job.get("retry_at"))
    result_ref: dict[str, Any] = {"binder": job.get("binder") or None, "job_id": job.get("id")}
    raw_result = job.get("result")
    if raw_result:
        try:
            parsed = json.loads(raw_result) if isinstance(raw_result, str) else raw_result
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            result_ref.update({k: parsed[k] for k in ("binder", "file", "title") if parsed.get(k)})
            if parsed.get("mission_id"):
                result_ref["mission_id"] = parsed["mission_id"]
            # K02/C13: carry dedupe/revision/layer receipts through the projection.
            for key in ("duplicate", "uid", "source_revision", "vault_layer", "content_duplicate_of", "licence"):
                if parsed.get(key) is not None:
                    result_ref[key] = parsed[key]
            if parsed.get("duplicate") is not None:
                result_ref["duplicate"] = bool(parsed["duplicate"])
    # Mutating step (saving the note) never auto-retries; a pending job with a
    # scheduled retry_at is the visible tail of the source's _retry_or_fail.
    auto_retry = state == "pending" and bool(retry_at) and (attempts or 0) < 3
    return _receipt(
        kind="research", source_id=str(job.get("id") or ""),
        mission_id=job.get("mission_id") or None,
        title=str(job.get("url") or ""), raw_state=state, bucket=bucket,
        progress_pct=job.get("progress"), error=job.get("error") or None,
        attempts=attempts,
        retry_safe=state in ("failed", "cancelled") and (attempts or 0) < 3,
        auto_retry=auto_retry, next_retry_at=retry_at if auto_retry else None,
        result_ref=result_ref,
        created_at=_clean_timestamp(job.get("created")),
        started_at=_clean_timestamp(job.get("started")),
        updated_at=_clean_timestamp(job.get("completed")) or _clean_timestamp(job.get("started"))
        or _clean_timestamp(job.get("created")),
        completed_at=_clean_timestamp(job.get("completed")),
        detail_url="/workflow?tab=research",
    )


def normalize_model_download(job: dict[str, Any]) -> dict[str, Any]:
    """Project one ``ModelDownloadQueue`` job dict."""
    state = str(job.get("state") or "")
    bucket = _bucket(MODEL_BUCKETS, state)
    attempts = _attempts(job.get("attempts"))
    result_ref: dict[str, Any] = {"model_ref": job.get("model_ref"), "pack_id": job.get("pack_id")}
    if job.get("digest_after"):
        result_ref["digest"] = job["digest_after"]
    # Re-queued after a transient failure (error retained, awaiting the
    # single-flight worker) is the visible tail of the source's retry bound.
    auto_retry = state == "queued" and bool(job.get("error")) and (attempts or 0) < 3
    return _receipt(
        kind="model-download",
        source_id=str(job.get("id") or job.get("source_id") or ""),
        mission_id=job.get("mission_id") or None,
        title=str(job.get("title") or f"Download {job.get('model_ref') or ''}"),
        raw_state=state, bucket=bucket, progress_pct=job.get("progress_pct"),
        error=job.get("error") or None, attempts=attempts,
        retry_safe=state == "failed" and (attempts or 0) < 3,
        auto_retry=auto_retry, result_ref=result_ref,
        created_at=_clean_timestamp(job.get("created")),
        started_at=_clean_timestamp(job.get("started")),
        updated_at=_clean_timestamp(job.get("updated")) or _clean_timestamp(job.get("created")),
        completed_at=_clean_timestamp(job.get("completed")),
        detail_url="/workflow?tab=queue",
    )


def normalize_roundtable(job: dict[str, Any]) -> dict[str, Any]:
    """Project one ``RoundtableQueue`` job dict (A05).

    ``retry_safe`` mirrors the source bound: failed/cancelled jobs below the
    attempts cap may be retried explicitly; auto-retry is always False — a
    partial roundtable is never silently resumed after a terminal state.
    """
    state = str(job.get("state") or "")
    bucket = _bucket(ROUNDTABLE_BUCKETS, state)
    attempts = _attempts(job.get("attempts"))
    result_ref: dict[str, Any] = {"model": job.get("model"), "purpose": job.get("purpose")}
    if job.get("citation_check"):
        result_ref["citation_check"] = job["citation_check"]
    outputs = job.get("outputs") or []
    if isinstance(outputs, list) and outputs:
        result_ref["passes_completed"] = len(outputs)
    return _receipt(
        kind="roundtable",
        source_id=str(job.get("id") or job.get("source_id") or ""),
        mission_id=job.get("mission_id") or None,
        title=str(job.get("title") or f"Roundtable: {job.get('goal') or ''}"),
        raw_state=state, bucket=bucket,
        progress_pct=job.get("progress_pct", job.get("progress")),
        error=job.get("error") or None, attempts=attempts,
        retry_safe=state in ("failed", "cancelled") and (attempts or 0) < 3,
        auto_retry=False, result_ref=result_ref,
        created_at=_clean_timestamp(job.get("created")),
        started_at=_clean_timestamp(job.get("started")),
        updated_at=_clean_timestamp(job.get("updated")) or _clean_timestamp(job.get("created")),
        completed_at=_clean_timestamp(job.get("completed")),
        detail_url="/system?tab=assistant",
    )


def normalize_curation(job: dict[str, Any]) -> dict[str, Any]:
    """Project one ``CurationQueue`` job dict (K10).

    ``retry_safe`` mirrors the source bound: failed/cancelled jobs below the
    attempts cap may be retried explicitly; auto-retry is always False -- a
    partial curation is never silently resumed after a terminal state.
    ``mission_id`` is copied verbatim; it is never inferred.
    """
    state = str(job.get("state") or "")
    bucket = _bucket(CURATION_BUCKETS, state)
    attempts = _attempts(job.get("attempts"))
    result_ref: dict[str, Any] = {"dry_run": bool(job.get("dry_run", True)), "items": job.get("items")}
    stages = job.get("stages_completed") or []
    if isinstance(stages, list) and stages:
        result_ref["stages_completed"] = len(stages)
    report = job.get("report") if isinstance(job.get("report"), dict) else {}
    if report.get("digest"):
        result_ref["digest"] = report["digest"]
    return _receipt(
        kind="curation",
        source_id=str(job.get("id") or job.get("source_id") or ""),
        mission_id=job.get("mission_id") or None,
        title=str(job.get("title") or "Curation"),
        raw_state=state, bucket=bucket,
        progress_pct=job.get("progress_pct", job.get("progress")),
        error=job.get("error") or None, attempts=attempts,
        retry_safe=state in ("failed", "cancelled") and (attempts or 0) < 3,
        auto_retry=False, result_ref=result_ref,
        created_at=_clean_timestamp(job.get("created")),
        started_at=_clean_timestamp(job.get("started")),
        updated_at=_clean_timestamp(job.get("updated")) or _clean_timestamp(job.get("created")),
        completed_at=_clean_timestamp(job.get("completed")),
        detail_url="/workflow?tab=queue",
    )


def normalize_app_attempt(app_id: str, attempt: dict[str, Any] | None, *, install_root: str | None = None) -> dict[str, Any] | None:
    """Project ``last-attempt.json``; ``None`` when no attempt was recorded.

    Successful installs are application state, not background jobs, so only a
    recorded failed attempt becomes a Queue receipt (needs attention). The
    mission link lives on the attempt only — never on ``active.json``.
    """
    if not attempt:
        return None
    attempted_at = _clean_timestamp(attempt.get("attempted_at"))
    return _receipt(
        kind="app", source_id=str(attempt.get("id") or app_id),
        mission_id=attempt.get("mission_id") or None,
        title=f"Install {app_id}", raw_state="failed",
        bucket=_bucket(APP_ATTEMPT_BUCKETS, "failed"),
        progress_pct=None, error=attempt.get("error") or None, attempts=None,
        retry_safe=False, auto_retry=False,
        result_ref={"app_id": app_id, "install_root": install_root,
                    "failed_step": attempt.get("failed_step")},
        created_at=attempted_at, started_at=None, updated_at=attempted_at,
        completed_at=attempted_at, detail_url=None,
    )


def normalize_app_run(job: dict[str, Any]) -> dict[str, Any]:
    """Project one ``AppRunQueue`` job dict (A02/C05).

    ``retry_safe`` mirrors the source bound: failed/cancelled/timed_out jobs
    below the attempts cap may be retried explicitly. Auto-retry is always
    False — a container run is a mutating step and is never silently re-run.
    ``mission_id`` is copied verbatim; it is never inferred.
    """
    state = str(job.get("state") or "")
    bucket = _bucket(APP_RUN_BUCKETS, state)
    attempts = _attempts(job.get("attempts"))
    result_ref: dict[str, Any] = {
        "app_id": job.get("app_id"),
        "image": job.get("image"),
        "network": job.get("network"),
        "credentials": job.get("credentials") or [],
        "container_name": job.get("container_name"),
        "exit_code": job.get("exit_code"),
    }
    receipt = job.get("receipt") if isinstance(job.get("receipt"), dict) else {}
    if receipt:
        result_ref["log_truncated"] = bool(receipt.get("log_truncated"))
        outputs = receipt.get("outputs") or []
        if isinstance(outputs, list) and outputs:
            result_ref["outputs"] = len(outputs)
    return _receipt(
        kind="app-run",
        source_id=str(job.get("id") or job.get("source_id") or ""),
        mission_id=job.get("mission_id") or None,
        title=str(job.get("title") or f"Run {job.get('app_id') or ''}"),
        raw_state=state, bucket=bucket,
        progress_pct=100 if bucket == "completed" else None,
        error=job.get("error") or None, attempts=attempts,
        retry_safe=state in ("failed", "cancelled", "timed_out") and (attempts or 0) < 3,
        auto_retry=False, result_ref=result_ref,
        created_at=_clean_timestamp(job.get("created")),
        started_at=_clean_timestamp(job.get("started")),
        updated_at=_clean_timestamp(job.get("updated")) or _clean_timestamp(job.get("created")),
        completed_at=_clean_timestamp(job.get("completed")),
        detail_url="/snackbar?tab=apps" if job.get("app_id") else None,
    )


def normalize_connection(connection: dict[str, Any]) -> dict[str, Any]:
    """Project one ``CollectionStore.connections`` row (sync health snapshot).

    No per-run job ID exists for sync, so the connection ID is the source ID
    and ``mission_id`` stays ``None`` — a mission is never inferred from the
    owning profile.
    """
    health = connection.get("health") or {}
    if not isinstance(health, dict):
        health = {}
    state = str(health.get("state") or "")
    next_attempt = _clean_timestamp(health.get("next_attempt"))
    return _receipt(
        kind="sync", source_id=str(connection.get("id") or ""), mission_id=None,
        title=f"Sync {connection.get('provider') or ''} connection".strip(),
        raw_state=state, bucket=_bucket(CONNECTION_BUCKETS, state),
        progress_pct=None, error=health.get("error") or None,
        attempts=_attempts(health.get("failures")),
        retry_safe=bool(next_attempt) or state == "error",
        auto_retry=bool(next_attempt), next_retry_at=next_attempt,
        result_ref={"connection_id": connection.get("id"),
                    "provider": connection.get("provider")},
        created_at=_clean_timestamp(health.get("last_attempt")),
        started_at=_clean_timestamp(health.get("last_attempt")),
        updated_at=_clean_timestamp(health.get("last_attempt"))
        or _clean_timestamp(health.get("last_success")),
        completed_at=_clean_timestamp(health.get("last_success")),
        detail_url=None,
    )


def normalize_maintenance_job(job: dict[str, Any], *, retry_safe: bool = False) -> dict[str, Any] | None:
    """Project one ``MaintenanceScheduler.status()`` job entry.

    Jobs that have never run and were never lost produce no receipt. A
    ``held-uncertain`` lost outcome maps to ``blocked`` — evidence awaiting an
    operator, never an invitation to replay.
    """
    last_result = job.get("last_result") or {}
    if not isinstance(last_result, dict):
        last_result = {}
    lost = job.get("lost") or {}
    if not isinstance(lost, dict):
        lost = {}
    if not last_result and not lost:
        return None
    skill_id = str(job.get("skill_id") or "")
    if last_result:
        raw_state = str(last_result.get("state") or "")
        bucket = _bucket(MAINTENANCE_BUCKETS, raw_state)
        stamp = _clean_timestamp(last_result.get("timestamp"))
        error = last_result.get("error") or None
        next_retry = _clean_timestamp(last_result.get("next_retry"))
        day_key = last_result.get("day_key")
    else:
        raw_state = str(lost.get("outcome") or "")
        bucket = _bucket(MAINTENANCE_LOST_BUCKETS, raw_state)
        stamp = _clean_timestamp(lost.get("at"))
        error = lost.get("reason") or None
        next_retry = None
        day_key = lost.get("day_key")
    attempt = job.get("attempt") or {}
    attempts = attempt.get("count") if isinstance(attempt, dict) else None
    return _receipt(
        kind="sync", source_id=skill_id, mission_id=None, title=skill_id,
        raw_state=raw_state, bucket=bucket,
        progress_pct=100 if bucket == "completed" else None,
        error=error, attempts=attempts if isinstance(attempts, int) else None,
        retry_safe=bool(retry_safe),
        auto_retry=raw_state == "retrying" and bool(retry_safe),
        next_retry_at=next_retry if raw_state == "retrying" else None,
        result_ref={"skill_id": skill_id, "day_key": day_key},
        created_at=stamp, started_at=stamp, updated_at=stamp,
        completed_at=stamp if bucket == "completed" else None, detail_url=None,
    )


_NORMALIZERS: dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]] = {
    "workflow": normalize_workflow_run,
    "research": normalize_research_job,
    "model-download": normalize_model_download,
    "roundtable": normalize_roundtable,
    "curation": normalize_curation,
    "app-run": normalize_app_run,
}

Provider = Callable[[int], Iterable[dict[str, Any]] | Awaitable[Iterable[dict[str, Any]]]]


class UnifiedQueue:
    """Aggregate read-only receipts from injectable per-source providers.

    Each provider is ``provider(limit) -> iterable[raw-record]`` (sync or
    async) returning that source's own record shape; normalization and all
    filtering happen here so the explicit-mission rule lives in one place.
    A failing provider is logged and skipped — one source must never hide
    the others.
    """

    def __init__(self, *, providers: dict[str, Provider] | None = None,
                 workflow_provider: Provider | None = None,
                 research_provider: Provider | None = None,
                 model_provider: Provider | None = None,
                 app_provider: Provider | None = None,
                 connection_provider: Provider | None = None,
                 maintenance_provider: Provider | None = None,
                 roundtable_provider: Provider | None = None,
                 curation_provider: Provider | None = None,
                 app_run_provider: Provider | None = None) -> None:
        self._providers: dict[str, Provider] = dict(providers or {})
        for key, provider in (
            ("workflow", workflow_provider), ("research", research_provider),
            ("model-download", model_provider), ("app", app_provider),
            ("app-run", app_run_provider),
            ("sync:connection", connection_provider),
            ("sync:maintenance", maintenance_provider),
            ("roundtable", roundtable_provider),
            ("curation", curation_provider),
        ):
            if provider is not None:
                self._providers[key] = provider

    async def _provide(self, key: str, provider: Provider, limit: int) -> list[dict[str, Any]]:
        try:
            produced = provider(limit)
            if inspect.isawaitable(produced):
                produced = await produced
            return [row for row in (produced or []) if isinstance(row, dict)]
        except Exception:  # noqa: BLE001 - one broken source must not blank the Queue
            log.exception("Unified Queue provider %s failed", key)
            return []

    async def collect(self, *, mission_id: str | None = None, kind: str | None = None,
                      bucket: str | None = None, active_only: bool = False,
                      limit: int = 50) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 50), MAX_FETCH))
        filtering = bool(mission_id or kind or bucket or active_only)
        fetch_limit = MAX_FETCH if filtering else safe_limit
        receipts: list[dict[str, Any]] = []
        for key, provider in self._providers.items():
            for row in await self._provide(key, provider, fetch_limit):
                receipt = self._normalize(key, row)
                if receipt is not None:
                    receipts.append(receipt)
        if mission_id:
            receipts = [r for r in receipts if r["mission_id"] == mission_id]
        if kind:
            receipts = [r for r in receipts if r["kind"] == kind]
        if bucket:
            receipts = [r for r in receipts if r["bucket"] == bucket]
        if active_only:
            receipts = [r for r in receipts if r["bucket"] in ("queued", "executing")]
        receipts.sort(
            key=lambda r: (r.get("updated_at") or r.get("created_at") or "",
                           r.get("source_id") or ""),
            reverse=True,
        )
        return receipts[:safe_limit]

    @staticmethod
    def _normalize(key: str, row: dict[str, Any]) -> dict[str, Any] | None:
        normalizer = _NORMALIZERS.get(key)
        if normalizer is not None:
            return normalizer(row)
        if key == "app":
            # App provider rows are pre-shaped {app_id, attempt, install_root}.
            return normalize_app_attempt(
                str(row.get("app_id") or ""),
                row.get("attempt") if isinstance(row.get("attempt"), dict) else None,
                install_root=row.get("install_root"),
            )
        if key == "sync:connection":
            return normalize_connection(row)
        if key == "sync:maintenance":
            return normalize_maintenance_job(row, retry_safe=bool(row.get("_retry_safe", False)))
        return None


def default_providers(*, owner: str, profile: str, model_queue: Any = None,
                      research_queue: Any = None, catalogue_path: Any = None,
                      roundtable_queue: Any = None,
                      app_run_queue: Any = None,
                      curation_queue: Any = None) -> dict[str, Provider]:
    """Wire the live source stores behind the per-source authority guards.

    The caller (``queue_api``) resolves ``owner``/``profile`` through each
    source's own guard before calling this; research keeps its current
    local-trust behaviour (its store has no owner column).
    """

    def workflow_provider(limit: int) -> list[dict[str, Any]]:
        from app.services.workflow_manager import WorkflowManager

        return WorkflowManager().get_all_runs(limit=limit, owner=owner)

    def research_provider(limit: int) -> Awaitable[list[dict[str, Any]]]:
        queue = research_queue
        if queue is None:
            from app.api.research_api import get_queue

            queue = get_queue()
        return queue.list_jobs(limit=limit)

    def model_provider(limit: int) -> list[dict[str, Any]]:
        queue = model_queue
        if queue is None:
            from app.services.model_download_jobs import get_queue

            queue = get_queue()
        return queue.list_jobs(limit=limit)

    def app_provider(limit: int) -> list[dict[str, Any]]:
        # Read last-attempt pointers directly: installer.status() re-hashes
        # every payload file and must never run per-entry here.
        from app.services.app_catalogue import installer
        from app.services.app_catalogue.manifest import catalogue_path as _catalogue_path
        from app.services.app_catalogue.manifest import load_catalogue

        catalogue = load_catalogue(catalogue_path if catalogue_path is not None else _catalogue_path())
        rows: list[dict[str, Any]] = []
        for entry in catalogue.get("entries", [])[:limit]:
            app_id = str(entry.get("id") or "")
            if not app_id:
                continue
            root = installer.install_root(entry)
            attempt = installer.read_last_attempt(root)
            if attempt is None:
                continue
            rows.append({"app_id": app_id, "attempt": attempt, "install_root": str(root)})
        return rows

    def connection_provider(limit: int) -> list[dict[str, Any]]:
        from app.services.connections.store import CollectionStore

        return CollectionStore().connections(profile=profile)[:limit]

    def maintenance_provider(limit: int) -> list[dict[str, Any]]:
        from app.services.maintenance_scheduler import DEFAULT_JOBS, get_maintenance_scheduler

        scheduler = get_maintenance_scheduler()
        if scheduler is None:
            return []
        retry_safe = {job.skill_id: job.retry_safe for job in DEFAULT_JOBS}
        return [
            {**job, "_retry_safe": retry_safe.get(job.get("skill_id", ""), False)}
            for job in scheduler.status().get("jobs", [])[:limit]
        ]

    def roundtable_provider(limit: int) -> list[dict[str, Any]]:
        queue = roundtable_queue
        if queue is None:
            from app.services.roundtable_jobs import get_queue

            queue = get_queue()
        return queue.list_jobs(limit=limit)

    def curation_provider(limit: int) -> list[dict[str, Any]]:
        queue = curation_queue
        if queue is None:
            from app.services.curation_pipeline import get_curation_queue

            queue = get_curation_queue()
        return queue.list_jobs(limit=limit)

    def app_run_provider(limit: int) -> list[dict[str, Any]]:
        queue = app_run_queue
        if queue is None:
            from app.services.app_catalogue.runs import get_app_run_queue

            queue = get_app_run_queue()
        return queue.list_jobs(limit=limit)

    return {
        "workflow": workflow_provider,
        "research": research_provider,
        "model-download": model_provider,
        "app": app_provider,
        "app-run": app_run_provider,
        "sync:connection": connection_provider,
        "sync:maintenance": maintenance_provider,
        "roundtable": roundtable_provider,
        "curation": curation_provider,
    }
