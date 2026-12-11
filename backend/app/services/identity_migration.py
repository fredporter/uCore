"""Explicit identity migration: preview -> apply -> rollback (K09 S1).

Two stores exist side by side:

- ``identity.json`` (local profiles, ``services/identity``) — canonicalised
  in place on apply: every profile ``role`` becomes its canonical human role.
- ``users.json`` (WordPress-compatible store, ``identity/wordpress_rbac``) —
  the stored WordPress role string is *kept* as boundary data, but the
  user gains a ``human_role`` field (the crosswalk result) plus the
  ``human_roles`` capability block. The WordPress ``role`` itself is never
  rewritten, because a remote ``administrator`` must never auto-become a
  local Wizard grant; the local profile store is the only grant authority,
  and migrating it still requires a Wizard (API layer enforces that).

Apply is atomic per file (tmp + replace), idempotent, and writes a receipt
beside the stores (``identity-migration-receipt.json`` in the identity data
dir) holding byte-exact backups of both files. Rollback restores those
bytes. Preview performs zero writes.

No silent rewrites on boot: ``load_identity()`` reads legacy strings through
the alias table only; persisting canonical roles requires this explicit,
Wizard-gated migration.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.services.human_roles import (
    capabilities_for,
    canonical_role,
    crosswalk_preview,
)

RECEIPT_NAME = "identity-migration-receipt.json"


def _identity_path() -> Path:
    return settings.data_dir / "identity.json"


def _users_path() -> Path:
    return settings.udos_home / "identity" / "users.json"


def _receipt_path() -> Path:
    return settings.data_dir / RECEIPT_NAME


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(payload)
    temp.replace(path)


def _read_sources(
    identity_path: Path | None = None, users_path: Path | None = None
) -> tuple[Path, Path, dict[str, Any] | None, dict[str, Any] | None]:
    id_path = identity_path or _identity_path()
    us_path = users_path or _users_path()
    return id_path, us_path, _read_json(id_path), _read_json(us_path)


def preview_migration(
    identity_path: Path | None = None, users_path: Path | None = None
) -> dict[str, Any]:
    """Zero-write crosswalk preview over both stores."""
    _id_path, _us_path, identity_data, users_data = _read_sources(identity_path, users_path)
    rows = crosswalk_preview(identity_data, users_data)
    return {
        "rows": rows,
        "changed": sum(1 for r in rows if r["changed"]),
        "needs_attention": [r for r in rows if r["needs_attention"]],
        "total": len(rows),
    }


def _migrated_identity_bytes(data: dict[str, Any]) -> bytes:
    profiles = data.get("profiles")
    if isinstance(profiles, list):
        for profile in profiles:
            if isinstance(profile, dict):
                canonical, _needs, _reason = canonical_role(profile.get("role", ""))
                profile["role"] = canonical
    return json.dumps(data, indent=2).encode("utf-8")


def _migrated_users_bytes(data: dict[str, Any]) -> bytes:
    users = data.get("users")
    if isinstance(users, dict):
        for user in users.values():
            if isinstance(user, dict):
                canonical, needs, _reason = canonical_role(user.get("role", ""))
                user["human_role"] = canonical
                user["human_roles"] = capabilities_for(canonical, authenticated=True)
                if needs:
                    meta = user.get("meta") if isinstance(user.get("meta"), dict) else {}
                    meta["udos_role_needs_attention"] = True
                    user["meta"] = meta
    return json.dumps(data, indent=2).encode("utf-8")


def apply_migration(
    identity_path: Path | None = None,
    users_path: Path | None = None,
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    """Persist canonical roles in both stores; write a receipt with backups.

    Idempotent: a second apply rewrites identical canonical content and a
    fresh receipt. Returns the preview-shaped summary plus ``applied_at``.
    """
    id_path, us_path, identity_data, users_data = _read_sources(identity_path, users_path)
    receipt = receipt_path or _receipt_path()
    preview = preview_migration(id_path, us_path)
    backups: dict[str, str | None] = {}
    applied_at = datetime.now(UTC).isoformat()
    if identity_data is not None:
        backups["identity"] = id_path.read_bytes().decode("utf-8") if id_path.exists() else None
        _atomic_write(id_path, _migrated_identity_bytes(json.loads(json.dumps(identity_data))))
    if users_data is not None:
        backups["users"] = us_path.read_bytes().decode("utf-8") if us_path.exists() else None
        _atomic_write(us_path, _migrated_users_bytes(json.loads(json.dumps(users_data))))
    receipt_payload = {
        "schema": "ucore-identity-migration/1",
        "applied_at": applied_at,
        "rows": preview["rows"],
        "backups": backups,
        "identity_path": str(id_path),
        "users_path": str(us_path),
    }
    _atomic_write(receipt, json.dumps(receipt_payload, indent=2).encode("utf-8"))
    return {**preview, "applied_at": applied_at, "receipt_path": str(receipt)}


def rollback_migration(
    identity_path: Path | None = None,
    users_path: Path | None = None,
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    """Restore byte-identical store contents from the last apply receipt."""
    id_path = identity_path or _identity_path()
    us_path = users_path or _users_path()
    receipt = receipt_path or _receipt_path()
    payload = _read_json(receipt)
    if payload is None or not isinstance(payload.get("backups"), dict):
        raise FileNotFoundError("No identity migration receipt to roll back")
    backups = payload["backups"]
    restored: list[str] = []
    for key, path in (("identity", id_path), ("users", us_path)):
        original = backups.get(key)
        if original is None:
            continue
        _atomic_write(path, str(original).encode("utf-8"))
        restored.append(key)
    return {"restored": restored, "from_receipt": str(receipt), "applied_at": payload.get("applied_at", "")}
