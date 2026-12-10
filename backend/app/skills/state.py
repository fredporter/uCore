from __future__ import annotations

import json
import time
from pathlib import Path

from app.core.settings import settings


def _state_file() -> Path:
    """Resolve the state file per call, so a changed ``UDOS_HOME`` takes effect."""
    return Path(settings.udos_home) / "skill-state.json"


def _ensure_dir() -> None:
    _state_file().parent.mkdir(parents=True, exist_ok=True)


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
    state_file = _state_file()
    if not state_file.exists():
        return {}
    try:
        with open(state_file, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def update_skill_state(skill_key: str, data: dict) -> dict:
    """Merge `data` into the stored state for `skill_key` and persist.

    Writes go through the shared atomic JSON writer now (A06): a reader never
    sees half a file, and a failed write raises instead of being swallowed —
    an enable/disable toggle the operator was told succeeded must have stuck.
    Returns the merged record.
    """
    from app.core.artifact_store import write_json_atomic

    _ensure_dir()
    state = read_state()
    current = state.get(skill_key)
    cur: dict = dict(current) if isinstance(current, dict) else {}
    cur.update(data)
    cur["last_updated_ts"] = int(time.time())
    state[skill_key] = cur
    write_json_atomic(_state_file(), state)
    return cur


def set_skill_enabled(skill_id: str, enabled: bool) -> dict:
    """Persist one skill's enabled flag under the reserved key (D3)."""
    return update_skill_state(
        ENABLED_KEY, {skill_id: {"enabled": bool(enabled)}}
    )[skill_id]
