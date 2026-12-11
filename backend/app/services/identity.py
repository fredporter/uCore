"""Identity Module — uDos Identity System
=======================================
Every running instance needs a unique identity so services, surfaces, and skills
know who they're talking to.

Concepts:
  - User ID: Auto-generated uDos format ID (UDOS-YYYYMMDD-XXXXXX)
    Unique per device, generated once. Stable across restarts.
  - Codeword: Local human-readable name for network identification.
  - Installation ID: Which device/instance, e.g. "macbook-pro-m1"
  - Session ID: Current running session (ephemeral), auto-generated at server start
  - Profiles: Local sovereign profiles to prevent cross-user data leaks

Storage:
  - settings.data_dir / "identity.json" — Machine ID + Profiles + Codeword
  - settings.data_dir / "session.json" — Current session state

Spec: UDN-IDENTITY-API-001
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import socket
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.services.human_roles import capabilities_for as _human_capabilities_for
from app.services.human_roles import canonical_role, publishing_capabilities_for

log = logging.getLogger("ucore.identity")


def _identity_file() -> Path:
    return settings.data_dir / "identity.json"


def _session_file() -> Path:
    return settings.data_dir / "session.json"


def generate_udos_id() -> str:
    """Generate a uDos format User ID:
      UDOS-YYYYMMDD-XXXXXX

    Where XXXXXX is a 6-char hex fingerprint derived from hostname + machine.
    Deterministic for a given device.
    """
    today = datetime.now(UTC).strftime("%Y%m%d")
    hostname = socket.gethostname().lower()
    machine = __import__("platform").machine().lower()
    fingerprint = hashlib.sha256(f"{hostname}-{machine}".encode()).hexdigest()[:6].upper()
    return f"UDOS-{today}-{fingerprint}"


def generate_install_id() -> str:
    """Generate an installation ID from hostname + platform + machine."""
    import platform as _platform

    hostname = socket.gethostname().lower().replace(" ", "-")
    machine = _platform.machine().lower()
    system = _platform.system().lower()
    unique_suffix = uuid.uuid5(uuid.NAMESPACE_DNS, f"{hostname}-{machine}-{system}").hex[:8]
    return f"{hostname}-{machine}-{unique_suffix}"


# ─── Data Classes ───────────────────────────────────────────────────────

class Profile:
    """A distinct local user profile to ensure complete data isolation."""

    def __init__(self, id: str = "default", name: str = "Local User", role: str = "wizard"):
        self.id = id
        self.name = name
        # Reads resolve legacy strings through the alias table (K09 S0/S1);
        # nothing is rewritten on disk until the explicit Wizard-gated
        # migration runs. Unknown strings resolve to knight, never a grant.
        self.role = canonical_role(role)[0]

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "name": self.name, "role": self.role}

    @classmethod
    def from_dict(cls, data: dict) -> Profile:
        return cls(
            id=data.get("id", "default"),
            name=data.get("name", "Local User"),
            role=data.get("role", "wizard"),
        )


class Identity:
    """Persistent identity — User ID + Codeword + Installation ID + Profiles."""

    def __init__(
        self,
        user_id: str = "",
        codeword: str = "",
        install_id: str = "",
        active_profile_id: str = "default",
        profiles: list[Profile] | None = None,
        authenticated: bool = True,
        device_name: str = "",
        meta: dict[str, Any] | None = None,
    ):
        self.user_id = user_id
        self.codeword = codeword
        self.install_id = install_id
        self.device_name = device_name
        self.active_profile_id = active_profile_id
        self.authenticated = authenticated
        self.meta: dict[str, Any] = meta if isinstance(meta, dict) else {}
        if profiles:
            self.profiles = profiles
        else:
            default_name = codeword or "Local User"
            self.profiles = [Profile(id="default", name=default_name, role="wizard")]

    @property
    def active_profile(self) -> Profile | None:
        if not self.authenticated:
            return None
        for p in self.profiles:
            if p.id == self.active_profile_id:
                return p
        return self.profiles[0] if self.profiles else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "codeword": self.codeword,
            "install_id": self.install_id,
            "device_name": self.device_name,
            "active_profile_id": self.active_profile_id,
            "authenticated": self.authenticated,
            "profiles": [p.to_dict() for p in self.profiles],
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Identity:
        raw_profiles = data.get("profiles", [])
        profiles = [Profile.from_dict(p) for p in raw_profiles] if raw_profiles else None
        return cls(
            user_id=data.get("user_id", ""),
            codeword=data.get("codeword", ""),
            install_id=data.get("install_id", ""),
            device_name=data.get("device_name", ""),
            active_profile_id=data.get("active_profile_id", "default"),
            profiles=profiles,
            authenticated=data.get("authenticated", True),
            meta=data.get("meta") if isinstance(data.get("meta"), dict) else {},
        )

    def is_valid(self) -> bool:
        return bool(self.user_id) and bool(self.install_id)


class Session:
    """Ephemeral session — created at server start and tied to active profile."""

    def __init__(
        self,
        session_id: str = "",
        started_at: str = "",
        active_profile_id: str = "default",
        authenticated: bool = True,
    ):
        self.session_id = session_id or str(uuid.uuid4())
        self.started_at = started_at or datetime.now(UTC).isoformat()
        self.active_profile_id = active_profile_id
        self.authenticated = authenticated

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "started_at": self.started_at,
            "active_profile_id": self.active_profile_id,
            "authenticated": self.authenticated,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Session:
        return cls(
            session_id=data.get("session_id", ""),
            started_at=data.get("started_at", ""),
            active_profile_id=data.get("active_profile_id", "default"),
            authenticated=data.get("authenticated", True),
        )


# ─── Load / Save ────────────────────────────────────────────────────────

def _find_legacy_identity_file() -> Path | None:
    """Check for migration from earlier storage locations."""
    candidates = [
        settings.udos_home / "identity.json",
        settings.udos_home / "config" / "identity.json",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def load_identity() -> Identity:
    primary = _identity_file()
    if primary.exists():
        try:
            return Identity.from_dict(json.loads(primary.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError) as exc:
            log.warning("Failed to parse identity file %s: %s", primary, exc)

    legacy = _find_legacy_identity_file()
    if legacy and legacy.exists():
        try:
            ident = Identity.from_dict(json.loads(legacy.read_text(encoding="utf-8")))
            save_identity(ident)
            return ident
        except (json.JSONDecodeError, OSError):
            pass

    return Identity()


def save_identity(identity: Identity) -> bool:
    target = _identity_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    try:
        temp.write_text(json.dumps(identity.to_dict(), indent=2), encoding="utf-8")
        temp.replace(target)
        return True
    except OSError as exc:
        log.error("Failed to save identity: %s", exc)
        if temp.exists():
            temp.unlink(missing_ok=True)
        return False


def load_session() -> Session | None:
    session_file = _session_file()
    if not session_file.exists():
        return None
    try:
        return Session.from_dict(json.loads(session_file.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, OSError):
        return None


def peek_identity_metadata() -> dict[str, str]:
    """Read persisted identity metadata without minting an identity or session."""
    path = _identity_file()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        "install_id": str(data.get("install_id") or ""),
        "active_profile_id": (
            str(data.get("active_profile_id") or "") if data.get("authenticated", True) else ""
        ),
    }


def save_session(session: Session) -> bool:
    session_file = _session_file()
    session_file.parent.mkdir(parents=True, exist_ok=True)
    temp = session_file.with_suffix(".tmp")
    try:
        temp.write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")
        temp.replace(session_file)
        return True
    except OSError as exc:
        log.error("Failed to save session: %s", exc)
        if temp.exists():
            temp.unlink(missing_ok=True)
        return False


def create_session(active_profile_id: str = "default", authenticated: bool = True) -> Session:
    return Session(
        session_id=str(uuid.uuid4()),
        started_at=datetime.now(UTC).isoformat(),
        active_profile_id=active_profile_id,
        authenticated=authenticated,
    )


def get_or_create_session() -> Session:
    session = load_session()
    if not session:
        ident = load_identity()
        session = create_session(
            active_profile_id=ident.active_profile_id or "default",
            authenticated=ident.authenticated,
        )
        save_session(session)
    return session


# ─── Public API ─────────────────────────────────────────────────────────

def publishing_capabilities(role: str, *, authenticated: bool) -> dict[str, bool]:
    """Return the publishing, domain and canon authorities of a local profile.

    Delegates to the K09 matrix in :mod:`app.services.human_roles` (one
    authority). ``manage_knowledge_canon`` is the administrator-only gate for
    installing an edition into a canon destination; ``manage_applications``
    gates catalogue install/verify/rollback.
    """
    return publishing_capabilities_for(role, authenticated=authenticated)


def human_capabilities(role: str, *, authenticated: bool = True) -> dict[str, bool]:
    """Full K09 capability block for a role (exposed beside publishing caps)."""
    return _human_capabilities_for(role, authenticated=authenticated)


def get_full_identity() -> dict[str, Any]:
    """Return the complete identity info for API responses and log tagging."""
    import platform as _platform

    identity = ensure_identity()
    session = get_or_create_session()
    active_profile = identity.active_profile.to_dict() if identity.active_profile else None
    return {
        "user_id": identity.user_id,
        "codeword": identity.codeword,
        "install_id": identity.install_id,
        "device_name": identity.device_name,
        "session_id": session.session_id,
        "started_at": session.started_at,
        "authenticated": identity.authenticated and session.authenticated,
        "active_profile_id": identity.active_profile_id if (identity.authenticated and session.authenticated) else "",
        "active_profile": active_profile,
        "publishing_capabilities": publishing_capabilities(
            active_profile["role"] if active_profile else "",
            authenticated=identity.authenticated and session.authenticated,
        ),
        "human_roles": human_capabilities(
            active_profile["role"] if active_profile else "",
            authenticated=identity.authenticated and session.authenticated,
        ),
        "profiles": [p.to_dict() for p in identity.profiles],
        "hostname": socket.gethostname(),
        "platform": _platform.system().lower(),
        "platform_version": _platform.version(),
        "machine": _platform.machine(),
    }


def has_publishing_capability(name: str) -> bool:
    """Return whether the active profile holds one publishing, domain or canon capability."""
    capabilities = get_full_identity().get("publishing_capabilities") or {}
    return bool(capabilities.get(name))


def ensure_identity() -> Identity:
    """Ensure identity exists, auto-initializing if needed.

    Bootstrap rule (K09 D2): the first identity ever created on an install
    seeds its default profile as ``wizard`` (the verified owner). Every later
    profile defaults to ``knight`` (see :func:`update_profile`).
    """
    identity = load_identity()
    if not identity.is_valid():
        default_codeword = os.environ.get("USER", "uCore")
        identity = Identity(
            user_id=generate_udos_id(),
            codeword=default_codeword,
            install_id=generate_install_id(),
            active_profile_id="default",
            profiles=[Profile(id="default", name=default_codeword, role="wizard")],
            authenticated=True,
        )
        save_identity(identity)
    return identity


def switch_profile(profile_id: str) -> dict[str, Any]:
    """Switch active profile, updating identity and session.

    K09 S2: the target profile must already exist. Switching never creates
    a profile (the old auto-create minted a ``developer`` profile on demand,
    an elevation path for any caller). Host-trusted local switching/login
    is retained for existing profiles; no remote enrollment is claimed.
    """
    identity = ensure_identity()
    matching = [p for p in identity.profiles if p.id == profile_id]
    if not matching:
        raise ValueError(f"Unknown profile: {profile_id}")

    identity.active_profile_id = profile_id
    identity.authenticated = True
    save_identity(identity)

    session = create_session(active_profile_id=profile_id, authenticated=True)
    save_session(session)
    return get_full_identity()


def logout() -> dict[str, Any]:
    """Clear active session and enter unauthenticated state."""
    identity = ensure_identity()
    identity.authenticated = False
    save_identity(identity)

    session = create_session(active_profile_id="", authenticated=False)
    save_session(session)
    return get_full_identity()


def login(profile_id: str = "default") -> dict[str, Any]:
    """Log in to a specified profile."""
    return switch_profile(profile_id)


def update_profile(
    profile_id: str, name: str | None = None, role: str | None = None, *, device_name: str | None = None
) -> dict[str, Any]:
    """Update profile metadata or add a new profile.

    New profiles default to ``knight`` (K09 D2); any supplied role string is
    canonicalised through the alias table. Demoting the last Wizard is
    refused (owner recovery, S3): an install must always retain a verified
    owner path. Role *changes* are Wizard-gated at the API layer; this
    service function is the trusted internal caller.
    """
    identity = ensure_identity()
    target = None
    for p in identity.profiles:
        if p.id == profile_id:
            target = p
            break
    if not target:
        target = Profile(id=profile_id, name=name or profile_id, role=role or "knight")
        identity.profiles.append(target)
    else:
        if name:
            target.name = name
        if role:
            new_role = canonical_role(role)[0]
            if target.role == "wizard" and new_role != "wizard":
                wizards = [p for p in identity.profiles if p.role == "wizard"]
                if len(wizards) <= 1:
                    raise ValueError("Cannot demote the last Wizard profile")
            target.role = new_role
    if device_name is not None:
        identity.device_name = device_name
    if not save_identity(identity):
        raise OSError("Could not persist local identity")
    return get_full_identity()


def record_role_audit(profile_id: str, from_role: str, to_role: str, *, actor: str) -> None:
    """Append a grant/revoke entry to the identity store meta (K09 S3).

    Best-effort audit trail persisted next to the profiles; failures are
    logged, never allowed to break the grant/revoke itself.
    """
    try:
        identity = load_identity()
        if not hasattr(identity, "meta") or not isinstance(identity.meta, dict):
            identity.meta = {}
        audit = identity.meta.setdefault("role_audit", [])
        if not isinstance(audit, list):
            audit = []
            identity.meta["role_audit"] = audit
        audit.append(
            {
                "at": datetime.now(UTC).isoformat(),
                "actor": actor,
                "profile_id": profile_id,
                "from": from_role,
                "to": to_role,
            }
        )
        identity.meta["role_audit"] = audit[-100:]
        save_identity(identity)
    except Exception:  # noqa: BLE001 - audit must never break the operation
        log.warning("Could not record role audit for %s", profile_id, exc_info=True)


def recover_owner(salvaged_identity: dict, *, expected_install_id: str) -> dict[str, Any]:
    """Re-assert Wizard for the salvaged default profile (K09 S3, D3).

    Verification is ``install_id`` match against the known install: a
    mismatched file promotes nobody — its profiles fall to ``knight`` and
    the operator re-grants from an external terminal. No email/token
    recovery exists on a local box.
    """
    salvaged_install = str(salvaged_identity.get("install_id") or "")
    if not expected_install_id or salvaged_install != expected_install_id:
        raise PermissionError("install_id mismatch: owner recovery refused")
    identity = ensure_identity()
    target = next((p for p in identity.profiles if p.id == "default"), None)
    if target is None:
        target = Profile(id="default", name="Local User", role="wizard")
        identity.profiles.append(target)
    previous = target.role
    target.role = "wizard"
    save_identity(identity)
    record_role_audit(target.id, previous, "wizard", actor="owner-recovery")
    return get_full_identity()
