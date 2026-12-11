"""Opt-in personal interest digest preferences (K01/C13).

User interests/projects become explicit local profile preferences: opt-in
sources (URLs the user typed), a bounded relevance vocabulary, a single
digest cadence, time/storage/network budgets and a "pause all" switch.
Persisted per profile in IdentityStoryStore variables under
``interest_digest`` -- the same store assistant_profile uses, so prefs
are local to the profile and never inferred from activity.

validate_preferences is pure: unknown keys refused by name, budgets
ceiling-bounded, a source enabled only when digest on and not paused.
plan_digest is pure: pause/opt-in gate, relevance, per-run caps.
It opens no network and writes nothing; the API enqueues planned URLs
into the existing ResearchQueue (K02 intake). Nothing crawls or
schedules in the background; cadence is stored intent only.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Callable
from urllib.parse import urlparse

from app.identity.story_store import IdentityStoryStore

PREFERENCE_KEY = "interest_digest"
SCHEMA = "ucore-interest-digest/1"
CADENCES = ("manual", "daily", "weekly")
MIN_RELEVANCE = 0
MAX_RELEVANCE = 100
DEFAULT_RELEVANCE = 50
MAX_SOURCES = 25
MAX_KEYWORDS = 20
MAX_ITEMS_PER_RUN = 10
MAX_TIME_SECONDS_PER_RUN = 300
MAX_STORAGE_BYTES = 10 * 1024 * 1024
MAX_NETWORK_BYTES_PER_RUN = 5 * 1024 * 1024
ESTIMATED_BYTES_PER_ITEM = 64 * 1024
DEFAULTS: dict[str, Any] = {
    "schema": SCHEMA, "enabled": False, "paused": False,
    "cadence": "manual", "relevance_threshold": DEFAULT_RELEVANCE,
    "keywords": [], "sources": [], "binder": "", "vault_layer": "user",
    "budgets": {
        "max_items_per_run": MAX_ITEMS_PER_RUN,
        "max_time_seconds_per_run": MAX_TIME_SECONDS_PER_RUN,
        "max_storage_bytes": MAX_STORAGE_BYTES,
        "max_network_bytes_per_run": MAX_NETWORK_BYTES_PER_RUN,
    },
    "last_run_at": None, "last_run_job_ids": [],
}
_SOURCE_KEYS = {"url", "label", "enabled", "keywords"}
_BUDGET_KEYS = {"max_items_per_run", "max_time_seconds_per_run", "max_storage_bytes", "max_network_bytes_per_run"}
_TOP_KEYS = {"schema", "enabled", "paused", "cadence", "relevance_threshold", "keywords", "sources", "binder", "vault_layer", "budgets", "last_run_at", "last_run_job_ids"}
_VAULT_LAYERS = ("user", "shared")
_TAG_RE = re.compile(r"^#[A-Za-z0-9][A-Za-z0-9_-]*$")

class PreferenceError(ValueError):
    """Invalid interest-digest preferences; message starts with field path."""

def _fail(field: str, message: str) -> None:
    raise PreferenceError(f"{field}: {message}")

def _require_mapping(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(field, "must be an object")
    return value

def _refuse_unknown(mapping: dict[str, Any], allowed: set[str], field: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        _fail(field, f"unknown key(s): {', '.join(unknown)}")

def _require_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        _fail(field, "must be a boolean")
    return value

def _require_int(value: Any, field: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(field, "must be an integer")
    if value < minimum:
        _fail(field, f"must be at least {minimum}")
    if value > maximum:
        _fail(field, f"must not exceed {maximum} in this pass")
    return value

def _clean_keywords(raw: Any, field: str, *, maximum: int) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        _fail(field, "must be a list of #tag strings")
    if len(raw) > maximum:
        _fail(field, f"must list at most {maximum} keywords")
    cleaned: list[str] = []
    for index, value in enumerate(raw):
        if not isinstance(value, str) or not _TAG_RE.match(value.strip()):
            _fail(f"{field}[{index}]", "must be a #tag such as #garden")
        tag = value.strip()
        if tag not in cleaned:
            cleaned.append(tag)
    return cleaned

def _validate_source(raw: Any, index: int) -> dict[str, Any]:
    field = f"sources[{index}]"
    source = _require_mapping(raw, field)
    _refuse_unknown(source, _SOURCE_KEYS, field)
    url = source.get("url")
    if not isinstance(url, str) or not url.strip():
        _fail(f"{field}.url", "must be a non-empty http(s) URL")
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        _fail(f"{field}.url", "must be an http(s) URL with a host")
    if "@" in parsed.netloc:
        _fail(f"{field}.url", "must not embed credentials")
    label = source.get("label", "")
    if not isinstance(label, str) or len(label.strip()) > 120:
        _fail(f"{field}.label", "must be a string of at most 120 characters")
    return {
        "url": url.strip(), "label": label.strip(),
        "enabled": _require_bool(source.get("enabled", True), f"{field}.enabled"),
        "keywords": _clean_keywords(source.get("keywords"), f"{field}.keywords", maximum=MAX_KEYWORDS),
    }

def _validate_budgets(raw: Any) -> dict[str, Any]:
    budgets = _require_mapping(raw if raw is not None else {}, "budgets")
    _refuse_unknown(budgets, _BUDGET_KEYS, "budgets")
    d = DEFAULTS["budgets"]
    return {
        "max_items_per_run": _require_int(budgets.get("max_items_per_run", d["max_items_per_run"]), "budgets.max_items_per_run", minimum=1, maximum=MAX_ITEMS_PER_RUN),
        "max_time_seconds_per_run": _require_int(budgets.get("max_time_seconds_per_run", d["max_time_seconds_per_run"]), "budgets.max_time_seconds_per_run", minimum=1, maximum=MAX_TIME_SECONDS_PER_RUN),
        "max_storage_bytes": _require_int(budgets.get("max_storage_bytes", d["max_storage_bytes"]), "budgets.max_storage_bytes", minimum=1, maximum=MAX_STORAGE_BYTES),
        "max_network_bytes_per_run": _require_int(budgets.get("max_network_bytes_per_run", d["max_network_bytes_per_run"]), "budgets.max_network_bytes_per_run", minimum=1, maximum=MAX_NETWORK_BYTES_PER_RUN),
    }

def validate_preferences(raw: Any) -> dict[str, Any]:
    """Validate/normalize a full payload. Refuses unknown keys by name,
    ceiling-bounds budgets, refuses an enabled source unless digest is
    enabled and not paused."""
    prefs = _require_mapping(raw, "preferences")
    _refuse_unknown(prefs, _TOP_KEYS, "preferences")
    if "schema" in prefs and prefs["schema"] != SCHEMA:
        _fail("schema", f"must be '{SCHEMA}'")
    enabled = _require_bool(prefs.get("enabled", False), "enabled")
    paused = _require_bool(prefs.get("paused", False), "paused")
    cadence = prefs.get("cadence", "manual")
    if cadence not in CADENCES:
        _fail("cadence", f"must be one of {', '.join(CADENCES)}")
    threshold = _require_int(prefs.get("relevance_threshold", DEFAULT_RELEVANCE), "relevance_threshold", minimum=MIN_RELEVANCE, maximum=MAX_RELEVANCE)
    keywords = _clean_keywords(prefs.get("keywords"), "keywords", maximum=MAX_KEYWORDS)
    raw_sources = prefs.get("sources") or []
    if not isinstance(raw_sources, list):
        _fail("sources", "must be a list")
    if len(raw_sources) > MAX_SOURCES:
        _fail("sources", f"must list at most {MAX_SOURCES} sources in this pass")
    sources = [_validate_source(item, i) for i, item in enumerate(raw_sources)]
    seen: set[str] = set()
    for index, source in enumerate(sources):
        if source["url"] in seen:
            _fail(f"sources[{index}].url", "duplicate source URL")
        seen.add(source["url"])
    # A paused digest may store enabled sources: the pause gate is
    # enforced at plan/run time, so "pause all" then resume restores
    # exactly the intent the user set. A disabled digest, however,
    # must not carry enabled sources at all.
    if not enabled:
        for index, source in enumerate(sources):
            if source["enabled"]:
                _fail(f"sources[{index}].enabled", "a source can only be enabled when the digest is enabled")
    binder = prefs.get("binder", "")
    if not isinstance(binder, str) or len(binder.strip()) > 120:
        _fail("binder", "must be a Binder name of at most 120 characters")
    binder = binder.strip()
    if binder and ("/" in binder or chr(92) in binder or ".." in binder):
        _fail("binder", "must be a single Binder name, not a path")
    layer = prefs.get("vault_layer", "user")
    if layer == "public":
        _fail("vault_layer", "'public' is read-only (Layer 0 canon); choose 'user' or 'shared'")
    if layer not in _VAULT_LAYERS:
        _fail("vault_layer", f"must be one of {', '.join(_VAULT_LAYERS)}")
    last_run_at = prefs.get("last_run_at")
    if last_run_at is not None and not isinstance(last_run_at, str):
        _fail("last_run_at", "must be an ISO timestamp or null")
    last_jobs = prefs.get("last_run_job_ids") or []
    if not isinstance(last_jobs, list) or not all(isinstance(j, str) for j in last_jobs):
        _fail("last_run_job_ids", "must be a list of research job IDs")
    if len(last_jobs) > MAX_ITEMS_PER_RUN:
        _fail("last_run_job_ids", f"must list at most {MAX_ITEMS_PER_RUN} job IDs")
    return {
        "schema": SCHEMA, "enabled": enabled, "paused": paused,
        "cadence": cadence, "relevance_threshold": threshold,
        "keywords": keywords, "sources": sources, "binder": binder,
        "vault_layer": layer, "budgets": _validate_budgets(prefs.get("budgets")),
        "last_run_at": last_run_at, "last_run_job_ids": list(last_jobs),
    }

def _defaults() -> dict[str, Any]:
    return {**DEFAULTS, "keywords": [], "sources": [], "budgets": dict(DEFAULTS["budgets"]), "last_run_job_ids": []}

def _coerce_stored(raw: Any) -> dict[str, Any]:
    # Stored values were validated on write; a hand-edited blob fails closed to off.
    if not isinstance(raw, dict):
        return _defaults()
    try:
        return validate_preferences(raw)
    except PreferenceError:
        return _defaults()

def _store(owner: str, store_factory: Callable[[], Any] | None = None) -> Any:
    return (store_factory or (lambda: IdentityStoryStore(profile_id=owner)))()

def load_preferences(owner: str, *, store_factory: Callable[[], Any] | None = None) -> dict[str, Any]:
    return _coerce_stored(_store(owner, store_factory).get_variables().get(PREFERENCE_KEY))

def save_preferences(owner: str, value: Any, *, store_factory: Callable[[], Any] | None = None) -> dict[str, Any]:
    validated = validate_preferences(value)
    _store(owner, store_factory).update_variables({PREFERENCE_KEY: validated})
    return validated

def set_paused(owner: str, paused: bool, *, store_factory: Callable[[], Any] | None = None) -> dict[str, Any]:
    """Flip only the "pause all" switch, preserving sources and budgets.

    Pausing never deletes or disables stored sources: plan_digest
    refuses to run while paused, and resuming restores the exact
    pre-pause intent.
    """
    current = load_preferences(owner, store_factory=store_factory)
    current["paused"] = bool(paused)
    return save_preferences(owner, current, store_factory=store_factory)

def relevance_score(source: dict[str, Any], prefs: dict[str, Any]) -> int:
    """Deterministic 0-100 relevance: per-source keywords outweigh digest-wide."""
    own = {t.casefold() for t in source.get("keywords") or []}
    digest = {t.casefold() for t in prefs.get("keywords") or []}
    if own:
        return min(100, 40 + 20 * len(own & digest) + (20 if digest else 0))
    return 60 if digest else 50

def plan_digest(prefs: dict[str, Any]) -> dict[str, Any]:
    """Plan one bounded run from validated prefs (pure, no I/O)."""
    budgets = dict(prefs.get("budgets") or DEFAULTS["budgets"])
    if not prefs.get("enabled"):
        return {"state": "disabled", "reason": "Interest digest is off", "items": [], "skipped": [], "budgets": budgets}
    if prefs.get("paused"):
        return {"state": "paused", "reason": "Interest digest is paused (pause all)", "items": [], "skipped": [], "budgets": budgets}
    threshold = int(prefs.get("relevance_threshold", DEFAULT_RELEVANCE))
    max_items = int(budgets.get("max_items_per_run", MAX_ITEMS_PER_RUN))
    max_network = int(budgets.get("max_network_bytes_per_run", MAX_NETWORK_BYTES_PER_RUN))
    max_storage = int(budgets.get("max_storage_bytes", MAX_STORAGE_BYTES))
    items: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    network_used = 0
    storage_used = 0
    for source in prefs.get("sources") or []:
        url = source.get("url", "")
        if not source.get("enabled", True):
            skipped.append({"url": url, "reason": "source disabled"})
            continue
        score = relevance_score(source, prefs)
        if score < threshold:
            skipped.append({"url": url, "reason": f"relevance {score} below threshold {threshold}", "relevance": score})
            continue
        if len(items) >= max_items:
            skipped.append({"url": url, "reason": "per-run item budget reached", "relevance": score})
            continue
        if network_used + ESTIMATED_BYTES_PER_ITEM > max_network:
            skipped.append({"url": url, "reason": "per-run network budget reached", "relevance": score})
            continue
        if storage_used + ESTIMATED_BYTES_PER_ITEM > max_storage:
            skipped.append({"url": url, "reason": "storage budget reached", "relevance": score})
            continue
        items.append({"url": url, "label": source.get("label", ""), "relevance": score, "tags": list(source.get("keywords") or prefs.get("keywords") or [])})
        network_used += ESTIMATED_BYTES_PER_ITEM
        storage_used += ESTIMATED_BYTES_PER_ITEM
    items.sort(key=lambda item: -item["relevance"])
    state = "ready" if items else "empty"
    reason = "" if items else "No enabled sources meet the relevance threshold"
    return {"state": state, "reason": reason, "items": items, "skipped": skipped, "budgets": budgets, "estimated_network_bytes": network_used, "estimated_storage_bytes": storage_used}

def record_run(owner: str, job_ids: list[str], *, store_factory: Callable[[], Any] | None = None) -> dict[str, Any]:
    """Record last run timestamp + job IDs on stored prefs."""
    current = load_preferences(owner, store_factory=store_factory)
    current["last_run_at"] = datetime.now(UTC).isoformat()
    current["last_run_job_ids"] = list(job_ids)[:MAX_ITEMS_PER_RUN]
    return save_preferences(owner, current, store_factory=store_factory)
