"""Ollama Model Management API — List models, get stats, manage downloads."""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import httpx

from app.core.settings import settings

log = logging.getLogger(__name__)


async def get_ollama_status() -> dict:
    """Get Ollama instance status and model list (delegates to the one read model)."""
    try:
        from app.services.local_assistant import inventory

        state = await inventory()
        models = state["models"]
        return {
            "online": True,
            "base_url": settings.ollama_base_url,
            "models": [
                {
                    "name": m.get("name", ""),
                    "size_gb": round(m.get("size", 0) / 1e9, 2),
                    "modified_at": m.get("modified_at", "unknown"),
                    "digest": m.get("digest", ""),
                    "running": bool(m.get("running")),
                    "calls": m.get("calls"),
                    "last_used": m.get("last_used"),
                    "details": m.get("details") or {},
                    "context_length": m.get("context_length"),
                    "capabilities": m.get("capabilities") or [],
                }
                for m in models
            ],
            "model_count": len(models),
            "storage": state.get("storage"),
            "policy": state.get("policy"),
        }
    except Exception as e:
        log.error(f"Failed to get Ollama status: {e}")
        return {
            "online": False,
            "error": str(e),
            "models": [],
        }


async def get_ollama_model_performance() -> dict:
    """Get performance statistics for each model from the activity spool.
    """
    try:
        from app.services.spool_reader import read_spool

        # The 24h window the period label promises (previously computed and discarded).
        cutoff = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
        entries = [e.to_dict() for e in read_spool(max_entries=1000, since=cutoff)]

        # Aggregate stats by model
        model_stats: dict[str, dict] = {}

        for entry in entries:
            if entry.get("type") != "skill_execution":
                continue

            metadata = entry.get("metadata", {})
            model = metadata.get("model")
            if not model:
                continue

            if model not in model_stats:
                model_stats[model] = {
                    "uses": 0,
                    "success": 0,
                    "error": 0,
                    "total_latency_ms": 0,
                    "last_used": None,
                }

            stats = model_stats[model]
            stats["uses"] += 1
            stats["last_used"] = entry.get("timestamp")

            if metadata.get("error"):
                stats["error"] += 1
            else:
                stats["success"] += 1
                latency = metadata.get("latency_ms", 0)
                if isinstance(latency, (int, float)):
                    stats["total_latency_ms"] += latency

        # Calculate averages
        return {
            "period": "last_24h",
            "models": {
                model: {
                    "uses": s["uses"],
                    "success_rate": round(100 * s["success"] / s["uses"], 1),
                    "error_count": s["error"],
                    "avg_latency_ms": round(s["total_latency_ms"] / s["success"], 1)
                    if s["success"] > 0
                    else 0,
                    "last_used": s["last_used"],
                }
                for model, s in model_stats.items()
            },
        }
    except Exception as e:
        log.error(f"Failed to get model performance: {e}")
        return {"period": "last_24h", "models": {}, "error": str(e)}


async def get_available_models() -> dict:
    """Reviewed packs plus what is installed — no embedded shopping list (delegation to S0+S3)."""
    from app.services.local_assistant import inventory

    state = await inventory()
    return {
        "recommended": state.get("library", []),
        "packs": state.get("library", []),
        "installed": state["models"],
        "note": "Model capabilities are discovered locally. Offline application packs supply reviewed model requirements; no developer model recommendation list is embedded.",
    }
