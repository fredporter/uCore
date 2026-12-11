"""Resolve the canonical vault roots for the standalone scripts.

Owner: uCore Engineering. This is the scripts-side mirror of
``backend/app/core/settings.py``: the same precedence, the same defaults, and
the same lenient stance towards roots that do not exist yet. Resolution never
creates a directory and never moves content — the old roots stay read-only
during reconciliation, and migration belongs to the migration-preview path,
not to these scripts.

Precedence (highest first):

1. an explicit argument at the call site,
2. environment — ``UDOS_VAULT_ROOT`` / ``UDOS_USER_VAULT_ROOT`` (personal),
   ``UDOS_SHARED_ROOT``, ``UDOS_PUBLIC_ROOT``,
3. the persisted topology in ``$UDOS_HOME/data/vault_paths.json``
   (``user`` / ``shared`` / ``public`` keys, as written by System → Vault
   Paths),
4. the documented defaults: ``~/Documents/Vault``, ``~/Documents/Shared``,
   ``~/Public``.

Global Knowledge is derived from the public root as
``<public>/global-knowledge`` and is read-only installed canon.

The scripts run two ways — ``python3 scripts/x.py`` and ``from scripts
import x`` (the backend tests use both) — so callers import this module with
a sibling-or-package fallback; see any consumer for the idiom.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

#: Documented, unconfigured topology — matches settings._DEFAULT_VAULT_ROOTS.
DEFAULT_VAULT_PATHS: dict[str, Path] = {
    "user": Path.home() / "Documents" / "Vault",
    "shared": Path.home() / "Documents" / "Shared",
    "public": Path.home() / "Public",
}

_ENV_NAMES: dict[str, tuple[str, ...]] = {
    "user": ("UDOS_VAULT_ROOT", "UDOS_USER_VAULT_ROOT"),
    "shared": ("UDOS_SHARED_ROOT",),
    "public": ("UDOS_PUBLIC_ROOT",),
}

#: Pre-remapping roots. Reported by the audit script so legacy content stays
#: visible during reconciliation; never a write target from these scripts.
LEGACY_VAULT_ROOTS: tuple[Path, ...] = (Path.home() / "Vault", Path.home() / "Shared")


def code_root() -> Path:
    """The code workspace root, mirroring settings._udos_code_root."""
    return Path(
        os.environ.get(
            "UDOS_ROOT",
            os.environ.get(
                "ROOT",
                os.environ.get("UDOS_CODE", os.path.expanduser("~/Code")),
            ),
        ),
    ).expanduser()


def udos_home() -> Path:
    """The detachable runtime home, mirroring settings._udos_home."""
    explicit = os.environ.get("UDOS_HOME")
    if explicit:
        return Path(explicit).expanduser()
    return code_root() / ".udos"


def vault_paths_file() -> Path:
    """Return the visible runtime configuration file for vault-root overrides."""
    return udos_home() / "data" / "vault_paths.json"


def _persisted_vault_paths() -> dict[str, str]:
    """Read valid optional vault overrides from the uDOS runtime store.

    Lenient per key, unlike settings.normalize_vault_paths (which validates a
    complete topology when *saving*): a script resolving one root should not
    fail because an unrelated key is malformed. Unusable entries are ignored
    and resolution falls through to the documented default.
    """
    try:
        data = json.loads(vault_paths_file().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    persisted: dict[str, str] = {}
    for key in DEFAULT_VAULT_PATHS:
        raw = data.get(key)
        if isinstance(raw, str) and raw.strip():
            path = Path(raw).expanduser()
            if path.is_absolute():
                persisted[key] = str(path)
    return persisted


def vault_root(key: str, explicit: str | Path | None = None) -> Path:
    """Resolve one vault root: explicit arg > env > persisted > default."""
    if explicit:
        return Path(explicit).expanduser()
    for name in _ENV_NAMES[key]:
        value = os.environ.get(name, "").strip()
        if value:
            return Path(value).expanduser()
    saved = _persisted_vault_paths().get(key)
    if saved:
        return Path(saved).expanduser()
    return DEFAULT_VAULT_PATHS[key]


def vault_paths() -> dict[str, Path]:
    """The canonical three roots, resolved from settings-compatible sources."""
    return {key: vault_root(key) for key in DEFAULT_VAULT_PATHS}


def personal_vault_root(explicit: str | Path | None = None) -> Path:
    """The personal (Layer 2) vault root; private identifiers live here."""
    return vault_root("user", explicit)


def shared_vault_root(explicit: str | Path | None = None) -> Path:
    """The shared (Layer 1) vault root."""
    return vault_root("shared", explicit)


def public_vault_root(explicit: str | Path | None = None) -> Path:
    """The public root that carries installed canon."""
    return vault_root("public", explicit)


def global_knowledge_root(explicit: str | Path | None = None) -> Path:
    """Read-only installed Global Knowledge, derived from the public root."""
    return public_vault_root(explicit) / "global-knowledge"
