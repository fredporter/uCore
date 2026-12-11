"""Shared owner resolution for the Inbox skills (ac963 S2).

The profile comes from the execution context metadata (server-derived at
admission) - never from a skill parameter. Guest/absent identity and
cross-profile items are refused before any file is touched.
"""
from __future__ import annotations

from typing import Any

from app.api.inbox_api import get_store
from app.services.inbox_store import InboxStore

GUEST_ROLES = {"guest", ""}


def resolve_owner(context: Any) -> tuple[str, str, str | None]:
    """Return ``(owner, role, error)``; error is set when refused."""
    metadata = getattr(context, "metadata", None) or {}
    owner = str(metadata.get("profile") or "").strip()
    role = str(metadata.get("role") or "").lower()
    if not owner or role in GUEST_ROLES:
        # Trusted trigger runs carry the binding owner in metadata; a missing
        # or guest identity is never promoted to a default profile.
        if not owner:
            return "", role, "Inbox access requires an eligible server-resolved profile."
        return "", role, "Guest profiles cannot use the Inbox."
    return owner, role, None


def store() -> InboxStore:
    return get_store()
