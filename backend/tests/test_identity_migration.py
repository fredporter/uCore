"""K09 S1: explicit identity migration — preview (zero-write), apply
(idempotent, receipt), rollback (byte-identical)."""

from __future__ import annotations

import json
from pathlib import Path

from app.services import identity_migration as migration


def _seed(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    identity_path = data_dir / "identity.json"
    identity_path.write_text(
        json.dumps(
            {
                "user_id": "UDOS-1",
                "install_id": "install-1",
                "active_profile_id": "default",
                "authenticated": True,
                "profiles": [
                    {"id": "default", "name": "Boss", "role": "owner"},
                    {"id": "ed", "name": "Ed", "role": "editor"},
                    {"id": "dev", "name": "Dev", "role": "developer"},
                    {"id": "ghosty", "name": "G", "role": "ghost"},
                ],
            }
        ),
        encoding="utf-8",
    )
    users_path = tmp_path / "identity" / "users.json"
    users_path.parent.mkdir(parents=True)
    users_path.write_text(
        json.dumps(
            {
                "users": {
                    "u-admin": {"id": "u-admin", "role": "administrator"},
                    "u-author": {"id": "u-author", "role": "author"},
                    "u-novice": {"id": "u-novice", "role": "subscriber"},
                }
            }
        ),
        encoding="utf-8",
    )
    return data_dir, identity_path, users_path


def test_preview_zero_writes(tmp_path: Path):
    _dir, identity_path, users_path = _seed(tmp_path)
    before = (identity_path.read_bytes(), users_path.read_bytes())
    preview = migration.preview_migration(identity_path, users_path)
    assert (identity_path.read_bytes(), users_path.read_bytes()) == before
    by_id = {r["subject_id"]: r for r in preview["rows"]}
    assert by_id["default"]["to"] == "wizard"
    assert by_id["ed"]["to"] == "sorcerer"
    assert by_id["dev"]["to"] == "knight"
    assert by_id["u-admin"]["to"] == "wizard"
    assert by_id["u-author"]["to"] == "knight"
    assert by_id["ghosty"]["needs_attention"] is True


def test_apply_then_rollback_byte_identical(tmp_path: Path):
    data_dir, identity_path, users_path = _seed(tmp_path)
    original_identity = identity_path.read_bytes()
    original_users = users_path.read_bytes()
    receipt = data_dir / migration.RECEIPT_NAME

    result = migration.apply_migration(identity_path, users_path, receipt)
    assert result["applied_at"]
    assert receipt.exists()

    identity_data = json.loads(identity_path.read_text(encoding="utf-8"))
    roles = {p["id"]: p["role"] for p in identity_data["profiles"]}
    assert roles == {"default": "wizard", "ed": "sorcerer", "dev": "knight", "ghosty": "knight"}

    users_data = json.loads(users_path.read_text(encoding="utf-8"))
    assert users_data["users"]["u-admin"]["role"] == "administrator"  # WP string kept
    assert users_data["users"]["u-admin"]["human_role"] == "wizard"
    assert users_data["users"]["u-admin"]["human_roles"]["grant_revoke"] is True
    assert users_data["users"]["u-author"]["human_roles"]["publish_cloud"] is False

    # Idempotent: second apply leaves canonical content stable (its receipt
    # backs up the already-canonical bytes, so use a scratch receipt here to
    # keep the original rollback receipt intact for the assertion below).
    scratch = data_dir / "scratch-receipt.json"
    migration.apply_migration(identity_path, users_path, scratch)
    assert json.loads(identity_path.read_text(encoding="utf-8"))["profiles"][0]["role"] == "wizard"

    restored = migration.rollback_migration(identity_path, users_path, receipt)
    assert set(restored["restored"]) == {"identity", "users"}
    assert identity_path.read_bytes() == original_identity
    assert users_path.read_bytes() == original_users
