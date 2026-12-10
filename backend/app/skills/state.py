from __future__ import annotations

import json
import time

from app.core.settings import settings

_STATE_DIR = settings.udos_home
_STATE_FILE = _STATE_DIR / "skill-state.json"


def _ensure_dir() -> None:
    _STATE_DIR.mkdir(parents=True, exist_ok=True)


#: Reserved top-level key holding per-skill enable/disable records. Additive:
#: existing readers (health summary, ``GET /api/skills/state``) keep working.
ENABLED_KEY = "_skills_enabled"


def skill_enabled_map() -> dict[str, bool]:
    """Return the persisted ``{skill_id: enabled}`` map; default is enabled."""
    try:
        records = read_state().get(ENABLED_KEY) or {}
    except Exception:
        return {}
    if not isinstance(records, dict):
        return {}
    return {
        str(skill_id): bool(record.get("enabled", True))
        for skill_id, record in records.items()
        if isinstance(record, dict)
    }


def is_skill_enabled(skill_id: str) -> bool:
    """Whether one skill is enabled; skills never toggled default to enabled."""
    return skill_enabled_map().get(skill_id, True)


def read_state() -> dict:
    _ensure_dir()
    if not _STATE_FILE.exists():
        return {}
    try:
        with open(_STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def update_skill_state(skill_key: str, data: dict) -> None:
    """Merge `data` into the stored state for `skill_key` and persist."""
    _ensure_dir()
    s = read_state()
    cur = s.get(skill_key, {})
    cur.update(data)
    cur["last_updated_ts"] = int(time.time())
    s[skill_key] = cur
    try:
        with open(_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2, sort_keys=True)
    except Exception:
        # Best-effort persistence; don't raise in production flows
        pass
