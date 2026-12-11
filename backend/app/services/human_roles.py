"""Canonical human roles and the enforced capability matrix (K09, card ``a46e5``).

One authority for the Wizard/Sorcerer/Knight axis. Every surface that used to
compare raw role strings (``owner``/``wizard``/``sorcerer``/``sorceror``/…)
must go through :func:`capabilities_for` / :func:`has_capability` /
:func:`require_capability` here instead.

The matrix is the one published in ``docs/UDOS_DOCUMENTATION.md``
("Target role permission matrix"); K09 flips that wording to enforced.
``sorceror`` is a migration alias only, never a new grant. WordPress role
strings are an integration boundary: they crosswalk for preview/migration,
but a remote WordPress role never auto-becomes a local grant — application
requires a Wizard grant (see ``identity_migration``).

Crypt/Drone/Tomb/Beacon are device profiles (K14), not human roles. A stored
profile string naming one previews to ``knight`` with ``needs_attention``
rather than being refused at load (decision D5).

Pure module: imports nothing from the app, so ``services/identity`` and
``identity/wordpress_rbac`` can both depend on it without cycles.
"""

from __future__ import annotations

HUMAN_ROLES = ("wizard", "sorcerer", "knight")
HUMAN_ROLE_SET = frozenset(HUMAN_ROLES)
DEFAULT_ROLE = "knight"

# Raw stored string -> canonical human role (decision D1). ``owner`` is
# bootstrap-only: first-boot seeding, never a new grant path.
ROLE_ALIASES: dict[str, str] = {
    "sorceror": "sorcerer",
    "owner": "wizard",
    "administrator": "wizard",
    "admin": "wizard",
    "editor": "sorcerer",
    "author": "knight",
    "contributor": "knight",
    "subscriber": "knight",
    "user": "knight",
    "guest": "knight",
    "developer": "knight",
}

DEVICE_PROFILE_STRINGS = frozenset({"crypt", "drone", "tomb", "ghost", "beacon"})

_ALIAS_REASONS: dict[str, str] = {
    "sorceror": "alias-sorceror",
    "owner": "bootstrap-owner",
    "administrator": "wordpress-administrator",
    "admin": "wordpress-administrator",
    "editor": "wordpress-editor",
    "author": "wordpress-knight",
    "contributor": "wordpress-knight",
    "subscriber": "wordpress-knight",
    "user": "legacy-knight",
    "guest": "legacy-knight",
    "developer": "legacy-knight",
}

# The enforced matrix, derived row-for-row from UDOS_DOCUMENTATION.md.
_WIZARD_ONLY = ("manage_models", "system_admin", "open_hood", "curate_canon", "manage_domains", "manage_knowledge_canon", "manage_applications", "grant_revoke")
_CLOUD = ("direct_web_cloud", "direct_cloud_apis", "cloud_models_agents_apis", "publish_cloud", "direct_google")
_EVERYONE = ("missions_binders_personal", "local_ollama", "bitchat_local", "read_global_knowledge", "read_public_tombs", "publish_local", "submit_canon_proposals", "edit_preferences")

def _row(cloud: bool, wizard: bool) -> dict[str, bool]:
    row = {name: True for name in _EVERYONE}
    row.update({name: cloud for name in _CLOUD})
    row.update({name: wizard for name in _WIZARD_ONLY})
    return row

# ``guest`` is not a fourth human role: it is the unauthenticated/denied
# residue of the legacy ``guest`` string. Authenticated guests get local
# reading only (no models, no preference edits beyond offline input);
# unauthenticated callers get nothing at all.
CAPABILITY_MATRIX: dict[str, dict[str, bool]] = {
    "wizard": _row(cloud=True, wizard=True),
    "sorcerer": _row(cloud=True, wizard=False),
    "knight": _row(cloud=False, wizard=False),
    "guest": _row(cloud=False, wizard=False),
}
CAPABILITY_MATRIX["guest"]["local_ollama"] = False
CAPABILITY_MATRIX["guest"]["publish_local"] = False
CAPABILITY_MATRIX["guest"]["edit_preferences"] = False
CAPABILITY_NAMES = tuple(CAPABILITY_MATRIX["knight"].keys())
PUBLISHING_CAPABILITIES = ("manage_domains", "manage_knowledge_canon", "manage_applications", "publish_cloud", "publish_local")


def normalize_raw_role(raw: object) -> str:
    return str(raw or "").strip().casefold()


def canonical_role(raw: object) -> tuple[str, bool, str]:
    """Resolve any stored role string to ``(canonical, needs_attention, reason)``.

    Unknown strings resolve to ``knight`` with needs-attention — never a grant.
    Device-profile strings do the same (D5).
    """
    role = normalize_raw_role(raw)
    if role in HUMAN_ROLE_SET:
        return role, False, "canonical"
    if role in ROLE_ALIASES:
        return ROLE_ALIASES[role], False, _ALIAS_REASONS.get(role, "alias")
    if role in DEVICE_PROFILE_STRINGS:
        return DEFAULT_ROLE, True, "device-profile-string"
    return DEFAULT_ROLE, True, "unknown-role"


def capabilities_for(role: object, *, authenticated: bool = True) -> dict[str, bool]:
    raw = normalize_raw_role(role)
    if raw == "guest":
        base = dict(CAPABILITY_MATRIX["guest"])
        if not authenticated:
            return {name: False for name in CAPABILITY_NAMES}
        return base
    canonical, _needs, _reason = canonical_role(role)
    if not authenticated:
        return {name: False for name in CAPABILITY_NAMES}
    return dict(CAPABILITY_MATRIX[canonical])


def has_capability(role: object, capability: str, *, authenticated: bool = True) -> bool:
    return bool(capabilities_for(role, authenticated=authenticated).get(capability))


def require_capability(role: object, capability: str, *, authenticated: bool = True) -> None:
    if not has_capability(role, capability, authenticated=authenticated):
        raise PermissionError(f"Role {normalize_raw_role(role)!r} lacks capability {capability!r}.")


def is_wizard(role: object, *, authenticated: bool = True) -> bool:
    return bool(authenticated) and canonical_role(role)[0] == "wizard"


def publishing_capabilities_for(role: object, *, authenticated: bool) -> dict[str, bool]:
    caps = capabilities_for(role, authenticated=authenticated)
    return {name: bool(caps.get(name)) for name in PUBLISHING_CAPABILITIES}


def crosswalk_row(subject_id: str, raw_role: object, *, source: str) -> dict[str, object]:
    """One preview row: where a stored role string would land, without writing."""
    raw = normalize_raw_role(raw_role)
    canonical, needs_attention, reason = canonical_role(raw)
    return {
        "subject_id": subject_id,
        "source": source,
        "from": raw,
        "to": canonical,
        "reason": reason,
        "needs_attention": needs_attention,
        "changed": raw != canonical,
    }


def crosswalk_preview(identity_data: object, users_data: object) -> list[dict[str, object]]:
    """Pure preview over decoded ``identity.json`` + ``users.json`` payloads. Writes nothing."""
    rows: list[dict[str, object]] = []
    if isinstance(identity_data, dict):
        profiles = identity_data.get("profiles")
        if isinstance(profiles, list):
            for profile in profiles:
                if isinstance(profile, dict):
                    rows.append(crosswalk_row(str(profile.get("id") or ""), profile.get("role", ""), source="identity"))
    if isinstance(users_data, dict):
        users = users_data.get("users")
        if isinstance(users, dict):
            for user_id, user in users.items():
                if isinstance(user, dict):
                    rows.append(crosswalk_row(str(user_id), user.get("role", ""), source="wordpress_users"))
    return rows
