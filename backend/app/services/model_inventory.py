"""Central model inventory: what models exist, what they cost, and what changed.

uCore owns this record. It refreshes from public provider listings (OpenRouter,
local Ollama and Cline usage-billing) and keeps declared entries alongside them, so
consumers such as uEngineering read one source instead of hard-coding model IDs.
No API key is needed or sent: only public listing endpoints are called.
"""
from __future__ import annotations

import calendar
import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.error import URLError
from urllib.request import urlopen

from app.core.settings import settings

log = logging.getLogger("model_inventory")

OPENROUTER_URL = "https://openrouter.ai/api/v1/models"
CLINE_URL = "https://api.cline.bot/api/v1/models"
REFRESH_SECONDS = 24 * 3600
MAX_CHANGES = 500
_LOCK = threading.Lock()

# Providers that cannot be listed from a public endpoint. Availability is not tracked.
# Muse entries carry official Meta pricing (Ember 1.1: $0.07/$0.35 per
# million input/output tokens, no long-context surcharge); Vercel AI Gateway
# passes the same token prices through with zero markup.
DECLARED = (
    {"id": "cline-pass/glm-5.3-flash", "provider": "cline-pass", "name": "ClinePass: GLM 5.3 Flash"},
    {"id": "cline-pass/deepseek-v4.1-flash", "provider": "cline-pass", "name": "ClinePass: DeepSeek V4.1 Flash"},
    {"id": "copilot", "provider": "copilot", "name": "GitHub Copilot (interactive only)"},
    {"id": "muse-ember-1.1", "provider": "meta", "name": "Meta: Muse Ember 1.1",
     "prompt_per_million": 0.07, "completion_per_million": 0.35},
    {"id": "muse-wonder", "provider": "meta", "name": "Meta: Muse Wonder (planning)"},
    {"id": "meta/muse-ember-1.1", "provider": "vercel", "name": "Vercel AI Gateway: Muse Ember 1.1",
     "prompt_per_million": 0.07, "completion_per_million": 0.35},
    {"id": "meta/muse-wonder", "provider": "vercel", "name": "Vercel AI Gateway: Muse Wonder"},
)


def inventory_path() -> Path:
    return Path(settings.udos_home) / "runtime" / "models" / "inventory.json"


def _fetch_json(url: str) -> Any:
    try:
        with urlopen(url, timeout=15) as response:  # noqa: S310 - fixed public URLs
            return json.load(response)
    except (URLError, TimeoutError, ValueError, OSError) as exc:
        raise RuntimeError(f"{url}: {exc}") from exc


def _per_million(value: Any) -> float | None:
    try:
        price = float(value) * 1_000_000
    except (TypeError, ValueError):
        return None
    # OpenRouter marks routed models with a negative price: the cost is variable.
    return round(price, 6) if price >= 0 else None


def fetch_openrouter() -> list[dict[str, Any]]:
    models = []
    for item in _fetch_json(OPENROUTER_URL).get("data", []):
        identifier = item.get("id")
        if not isinstance(identifier, str) or not identifier:
            continue
        pricing = item.get("pricing") or {}
        prompt, completion = _per_million(pricing.get("prompt")), _per_million(pricing.get("completion"))
        models.append({
            "id": identifier, "provider": "openrouter", "name": item.get("name") or identifier,
            "free": identifier.endswith(":free") or (prompt == 0 and completion == 0),
            "prompt_per_million": prompt, "completion_per_million": completion,
            "context": item.get("context_length"),
            "tools": "tools" in (item.get("supported_parameters") or []),
        })
    return models


def _ollama_show_context_tools(name: str) -> tuple[int | None, bool | None]:
    """Best-effort ``/api/show`` probe: (context_length, supports_tools)."""
    try:
        import json as _json
        from urllib.request import Request
        from urllib.request import urlopen as _urlopen

        body = _json.dumps({"model": name}).encode()
        request = Request(
            f"{settings.ollama_base_url.rstrip('/')}/api/show",
            data=body, headers={"Content-Type": "application/json"}, method="POST",
        )
        with _urlopen(request, timeout=5) as response:  # noqa: S310 - settings loopback
            data = _json.load(response)
    except Exception:  # noqa: BLE001 - unknown beats guessed
        return None, None
    context = data.get("context_length") or (data.get("model_info") or {}).get("llama.context_length")
    try:
        context = int(context) if context else None
    except (TypeError, ValueError):
        context = None
    capabilities = data.get("capabilities") or []
    tools = "tools" in capabilities if isinstance(capabilities, list) else None
    return context, tools


def fetch_ollama() -> list[dict[str, Any]]:
    payload = _fetch_json(f"{settings.ollama_base_url}/api/tags")
    rows = []
    for item in payload.get("models", []):
        if not isinstance(item.get("name"), str):
            continue
        context, tools = _ollama_show_context_tools(item["name"])
        rows.append({"id": item["name"], "provider": "ollama", "name": item["name"], "free": True,
                     "prompt_per_million": 0.0, "completion_per_million": 0.0,
                     "context": context, "tools": tools})
    return rows


def fetch_cline() -> list[dict[str, Any]]:
    payload = _fetch_json(CLINE_URL)
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("Cline returned an invalid model catalog")
    models = [
        {"id": item["id"], "provider": "cline", "name": item["id"],
         "free": None, "prompt_per_million": None, "completion_per_million": None,
         "context": None, "tools": None}
        for item in rows
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]
    ]
    if not models:
        raise RuntimeError("Cline returned an empty model catalog")
    return models


SOURCES: dict[str, Callable[[], list[dict[str, Any]]]] = {
    "openrouter": fetch_openrouter, "ollama": fetch_ollama, "cline": fetch_cline,
}
_TRACKED = ("free", "prompt_per_million", "completion_per_million", "context", "tools")


def load() -> dict[str, Any]:
    try:
        data = json.loads(inventory_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {"updated_at": data.get("updated_at"), "models": data.get("models") or {},
            "sources": data.get("sources") or {}, "changes": data.get("changes") or []}


def _save(data: dict[str, Any]) -> None:
    path = inventory_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as stream:
        json.dump(data, stream, indent=1, sort_keys=True)
    os.replace(stream.name, path)


def _declared() -> list[dict[str, Any]]:
    return [{"free": False, "prompt_per_million": None, "completion_per_million": None,
             "context": None, "tools": None, **item} for item in DECLARED]


def refresh(sources: dict[str, Callable[[], list[dict[str, Any]]]] | None = None,
            now: float | None = None) -> dict[str, Any]:
    """Re-list every source and record added, removed and changed models.

    A source that fails keeps its previous entries untouched and reports its error,
    so an outage never reads as every model disappearing.
    """
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now if now is not None else time.time()))
    with _LOCK:
        data = load()
        models, changes = data["models"], data["changes"]
        listings = dict(sources if sources is not None else SOURCES)
        listings["declared"] = _declared
        for name, fetch in listings.items():
            try:
                current = {item["id"]: item for item in fetch()}
            except (RuntimeError, KeyError, TypeError) as exc:
                data["sources"][name] = {"ok": False, "error": str(exc)[:300], "checked_at": stamp}
                continue
            first = not data["sources"].get(name, {}).get("ok")
            for identifier, item in current.items():
                key = f"{item['provider']}:{identifier}"
                known = models.get(key)
                if known is None:
                    models[key] = {**item, "available": True, "first_seen": stamp, "last_seen": stamp}
                    if not first:
                        changes.append({"at": stamp, "model": key, "change": "added"})
                    continue
                if not known.get("available", True):
                    changes.append({"at": stamp, "model": key, "change": "returned"})
                for field in _TRACKED:
                    if known.get(field) != item.get(field):
                        changes.append({"at": stamp, "model": key, "change": f"{field} changed",
                                        "from": known.get(field), "to": item.get(field)})
                known.update({**item, "available": True, "last_seen": stamp})
            for key, known in models.items():
                if known["provider"] == name and known["id"] not in current and known.get("available", True):
                    known["available"] = False
                    changes.append({"at": stamp, "model": key, "change": "unavailable"})
            data["sources"][name] = {"ok": True, "count": len(current), "checked_at": stamp}
        data["updated_at"] = stamp
        data["changes"] = changes[-MAX_CHANGES:]
        _save(data)
        return data


def is_stale(data: dict[str, Any] | None = None, now: float | None = None) -> bool:
    updated = (data or load()).get("updated_at")
    if not updated:
        return True
    try:
        age = (now if now is not None else time.time()) - calendar.timegm(
            time.strptime(updated, "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return True
    return age >= REFRESH_SECONDS


def query(data: dict[str, Any], *, provider: str = "", free: bool | None = None,
          tools: bool | None = None, available: bool | None = True, limit: int = 100) -> list[dict[str, Any]]:
    rows = [{"key": key, **model} for key, model in data["models"].items()]
    rows = [m for m in rows
            if (not provider or m["provider"] == provider)
            and (free is None or m.get("free") is free)
            and (tools is None or bool(m.get("tools")) is tools)
            and (available is None or bool(m.get("available", True)) is available)]
    rows.sort(key=lambda m: (-(m.get("context") or 0), m["id"]))
    return rows[:max(1, min(limit, 1000))]
