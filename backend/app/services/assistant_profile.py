"""Preferences and assistant capabilities derived from the active uDOS profile."""

from app.identity.story_store import IdentityStoryStore
from app.services.human_roles import has_capability

PREFERENCE_KEY = "ok_assistant"
# Kept for import compatibility; the sets are evaluated through the K09
# matrix (canonical roles), so legacy aliases resolve identically.
MODEL_ROLES = {"wizard", "sorcerer", "knight"}


def assistant_capabilities(identity: dict) -> dict[str, bool]:
    signed_in = bool(identity.get("authenticated") and identity.get("active_profile_id"))
    role = str((identity.get("active_profile") or {}).get("role", ""))
    return {
        "local_input": True,
        "edit_preferences": signed_in and has_capability(role, "edit_preferences", authenticated=True),
        "local_models": signed_in and has_capability(role, "local_ollama", authenticated=True),
        "manage_models": signed_in and has_capability(role, "manage_models", authenticated=True),
    }


def preferences(owner: str) -> dict:
    value = IdentityStoryStore(profile_id=owner).get_variables().get(PREFERENCE_KEY)
    value = value if isinstance(value, dict) else {}
    return {
        "verbose": value.get("verbose") is True,
        "chat_mode": "ollama" if value.get("chat_mode") == "ollama" else "offline",
        "model": value["model"] if isinstance(value.get("model"), str) else "",
    }


def save_preferences(owner: str, value: dict) -> None:
    IdentityStoryStore(profile_id=owner).update_variables({PREFERENCE_KEY: value})
