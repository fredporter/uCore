"""K14 distribution-profile tests (contract, Tomb adapter, Crypt envelope).

Each rule has a passing fixture and a failing fixture that names the
offending field, mirroring ``test_editions_manifest.py``. All runtime proof
uses disposable tmp roots; no live Vault/Public/canon writes.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from app.core.settings import settings
from app.knowledge.editions import (
    EDITION_SCHEMA,
    EditionVerificationFailed,
    manifest_digest,
    status,
)
from app.knowledge.profiles import (
    PROFILE_SCHEMA,
    CryptEnvelopeError,
    ProfileError,
    describe_profile,
    install_tomb,
    open_crypt_envelope,
    profile_digest,
    public_metadata,
    seal_crypt_envelope,
    tomb_descriptor_from_edition,
    validate_profile,
)

ARTICLES = {
    "survival/water-purification.md": b"# Water purification\n\nBoil water.\n",
    "survival/fire.md": b"# Fire\n\nDry tinder first.\n",
}
RECOVERY_KEY = b"fixture-recovery-key-for-tests-only-32b!"


@pytest.fixture(autouse=True)
def udos_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "udos_home"
    monkeypatch.setattr(settings, "udos_home", home)
    return home


def _edition_ref() -> dict:
    return {
        "edition_id": "core-2026-12",
        "version": "1.0.0",
        "manifest_digest": "a" * 64,
        "reader_compatibility": {"modern": ">=1.0", "teletext": ">=1.0"},
    }


def _lifecycle() -> dict:
    return {
        "offline_operation": True,
        "update": "staged edition activation with rollback",
        "recovery": "rollback to the retained previous edition",
        "decommission": "remove the installed edition tree and active pointer",
    }


def _tomb(**overrides) -> dict:
    base: dict = {
        "schema": PROFILE_SCHEMA,
        "profile_id": "tomb-core",
        "kind": "tomb",
        "hardware_tier": "apple-silicon-macos",
        "sealed": True,
        "writable": False,
        "principal": {"kind": "device", "id": "tomb-core"},
        "edition": _edition_ref(),
        "lifecycle": _lifecycle(),
    }
    base.update(overrides)
    return base


def _crypt_section() -> dict:
    return {
        "algorithm": "AES-256-GCM",
        "key_wrapping": "owner-recovery-key",
        "wrapped_key_digest": "b" * 64,
        "recovery": {"method": "owner-recovery-key", "custody": "secret store (0600 key file)"},
        "lost_recovery": "unrecoverable",
    }


def _drone_section() -> dict:
    return {
        "provider": "google",
        "owner": "owner-profile",
        "scopes": ["tasks.preview"],
        "budgets": {"expiry_seconds": 900, "max_requests_per_minute": 1, "max_records": 100},
        "revocation": {"owner_revoke": True, "on_disconnect_revoke": True},
    }
def test_tomb_crypt_and_drone_fixtures_pass():
    tomb = validate_profile(_tomb())
    assert tomb["kind"] == "tomb"
    assert tomb["sealed"] is True and tomb["writable"] is False
    assert tomb["digest"] == profile_digest(_tomb())

    crypt = validate_profile(
        _tomb(profile_id="crypt-core", kind="crypt", crypt=_crypt_section())
    )
    assert crypt["kind"] == "crypt"
    assert crypt["crypt"]["recovery"]["method"] == "owner-recovery-key"
    assert crypt["crypt"]["lost_recovery"] == "unrecoverable"

    drone_raw = _tomb(
        profile_id="drone-local", kind="drone",
        principal={"kind": "service", "id": "drone-local"}, drone=_drone_section(),
    )
    del drone_raw["edition"]
    drone = validate_profile(drone_raw)
    assert drone["kind"] == "drone"
    assert drone["drone"]["scopes"] == ["tasks.preview"]
    assert "edition" not in drone


def test_human_role_strings_are_refused_by_name():
    for role in ("wizard", "sorcerer", "sorceror", "knight", "Wizard", "Crypt "):
        raw = _tomb(kind=role)
        if role.strip().lower() == "crypt":
            continue  # valid kind after normalisation; covered elsewhere
        with pytest.raises(ProfileError, match=r"^kind:"):
            validate_profile(raw)


def test_tampered_digest_is_refused_by_name():
    raw = _tomb()
    good = profile_digest(raw)
    assert validate_profile(raw, expected_digest=good)["digest"] == good
    with pytest.raises(ProfileError, match=r"^digest:"):
        validate_profile(raw, expected_digest="c" * 64)


def test_signature_declaration_is_refused_digest_only():
    raw = _tomb(signature="ed25519:deadbeef")
    with pytest.raises(ProfileError, match=r"^signature:"):
        validate_profile(raw)


def test_crypt_without_recovery_is_refused_by_name():
    missing = _tomb(kind="crypt", profile_id="crypt-core")
    with pytest.raises(ProfileError, match=r"^crypt:"):
        validate_profile(missing)

    bad = _crypt_section()
    bad["recovery"]["method"] = "passphrase"
    with pytest.raises(ProfileError, match=r"^crypt\.recovery\.method:"):
        validate_profile(_tomb(kind="crypt", crypt=bad))

    bad_lost = _crypt_section()
    bad_lost["lost_recovery"] = "owner-can-reset"
    with pytest.raises(ProfileError, match=r"^crypt\.lost_recovery:"):
        validate_profile(_tomb(kind="crypt", crypt=bad_lost))


def test_drone_requires_scopes_budgets_expiry_owner_revocation():
    no_section = _tomb(kind="drone", profile_id="drone-local")
    del no_section["edition"]
    with pytest.raises(ProfileError, match=r"^drone:"):
        validate_profile(no_section)

    bad_scope = _drone_section()
    bad_scope["scopes"] = ["gmail.send"]
    raw = _tomb(kind="drone", profile_id="drone-local", drone=bad_scope)
    del raw["edition"]
    with pytest.raises(ProfileError, match=r"^drone\.scopes\[0\]:"):
        validate_profile(raw)

    long_expiry = _drone_section()
    long_expiry["budgets"]["expiry_seconds"] = 90000
    raw = _tomb(kind="drone", profile_id="drone-local", drone=long_expiry)
    del raw["edition"]
    with pytest.raises(ProfileError, match=r"^drone\.budgets\.expiry_seconds:"):
        validate_profile(raw)

    no_revoke = _drone_section()
    no_revoke["revocation"]["owner_revoke"] = False
    raw = _tomb(kind="drone", profile_id="drone-local", drone=no_revoke)
    del raw["edition"]
    with pytest.raises(ProfileError, match=r"^drone\.revocation\.owner_revoke:"):
        validate_profile(raw)


def test_kind_sections_do_not_leak_across_kinds():
    with pytest.raises(ProfileError, match=r"^crypt:"):
        validate_profile(_tomb(crypt=_crypt_section()))
    with pytest.raises(ProfileError, match=r"^drone:"):
        validate_profile(_tomb(drone=_drone_section()))


def test_sealed_profile_cannot_be_writable():
    with pytest.raises(ProfileError, match=r"^writable:"):
        validate_profile(_tomb(writable=True))


def test_public_metadata_excludes_private_material():
    crypt = validate_profile(_tomb(kind="crypt", profile_id="crypt-core", crypt=_crypt_section()))
    meta = public_metadata(crypt)
    assert meta["kind"] == "crypt"
    assert meta["edition_digest"] == "a" * 64
    blob = json.dumps(meta)
    assert "wrapped_key" not in blob
    assert "owner-recovery-key" not in blob
    assert "scopes" not in blob
    described = describe_profile(crypt)
    assert described["profile_id"] == "crypt-core"
    assert described["edition"]["manifest_digest"] == "a" * 64



def _manifest(articles: dict[str, bytes], *, edition_id: str = "core-2026-12", version: str = "1.0.0") -> dict:
    files = [
        {
            "path": rel,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "licence": "CC0-1.0",
            "source": "uCore-Publish",
            "review_status": "reviewed",
        }
        for rel, data in articles.items()
    ]
    total = sum(entry["bytes"] for entry in files)
    return {
        "schema": EDITION_SCHEMA,
        "edition_id": edition_id,
        "edition": "core",
        "version": version,
        "released_at": "2026-12-01T00:00:00Z",
        "schema_version": 1,
        "reader_compatibility": {"modern": ">=1.0", "teletext": ">=1.0"},
        "mapping": {"topics": [{"id": "survival", "title": "Survival", "path": "survival/water-purification.md"}]},
        "packs": [
            {
                "pack_id": "core-base",
                "edition": "core",
                "depends_on": [],
                "download_bytes": total,
                "installed_bytes": total,
                "licences": [{"id": "CC0-1.0", "redistribution": "allowed", "attribution": "Not required"}],
                "files": files,
            }
        ],
    }


def _write_fixture(tmp_path: Path, articles: dict[str, bytes], stem: str) -> tuple[Path, Path]:
    payload = tmp_path / f"{stem}-payload"
    for rel, data in articles.items():
        target = payload / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    manifest_path = tmp_path / f"{stem}.json"
    manifest_path.write_text(json.dumps(_manifest(articles, edition_id=stem)), encoding="utf-8")
    return manifest_path, payload


def test_tomb_adapter_installs_via_edition_installer(tmp_path: Path):
    manifest_path, payload = _write_fixture(tmp_path, ARTICLES, "core-one")
    destination = tmp_path / "installed" / "tomb"
    result = install_tomb(manifest_path, payload, destination, profile_id="tomb-core")

    descriptor = result["profile"]
    assert descriptor["kind"] == "tomb"
    assert descriptor["edition"]["manifest_digest"] == result["active"]["digest"]
    assert descriptor["edition"]["manifest_digest"] == manifest_digest(
        json.loads(manifest_path.read_text(encoding="utf-8"))
    )
    assert result["staged"]["staging_root"]
    assert result["verified"]["verified"] is True
    assert status(destination)["verified"] is True
    assert (destination / "survival" / "fire.md").read_bytes() == ARTICLES["survival/fire.md"]

    # The adapter builds the same descriptor from the raw manifest, digest-bound.
    built = tomb_descriptor_from_edition(
        json.loads(manifest_path.read_text(encoding="utf-8")), profile_id="tomb-core"
    )
    assert built["digest"] == descriptor["digest"]


def test_tomb_adapter_refuses_tampered_payload_before_activation(tmp_path: Path):
    manifest_path, payload = _write_fixture(tmp_path, ARTICLES, "core-one")
    (payload / "survival" / "fire.md").write_bytes(b"# Fire\n\nTampered.\n")
    destination = tmp_path / "installed" / "tomb"
    with pytest.raises(EditionVerificationFailed, match=r"survival/fire\.md"):
        install_tomb(manifest_path, payload, destination, profile_id="tomb-core")
    assert not (destination / "active.json").exists()


def test_crypt_envelope_round_trip_and_failures():
    files = {
        "private/secret-plan.md": b"# Secret plan\n\nDo not publish.\n",
        "private/notes.md": b"private notes\n",
    }
    envelope = seal_crypt_envelope(files, recovery_key=RECOVERY_KEY, profile_id="crypt-core")

    assert open_crypt_envelope(envelope, recovery_key=RECOVERY_KEY) == files

    # Public header: opaque ids, digests — no filenames, titles or key material.
    header_blob = json.dumps(envelope["header"])
    assert "secret-plan" not in header_blob
    assert "notes.md" not in header_blob
    assert "private/" not in header_blob
    assert envelope["header"]["algorithm"] == "AES-256-GCM"
    assert [entry["id"] for entry in envelope["header"]["entries"]] == ["entry-0000", "entry-0001"]

    # Wrong recovery key fails; no plaintext fallback.
    with pytest.raises(CryptEnvelopeError, match=r"^wrapped_key:"):
        open_crypt_envelope(envelope, recovery_key=b"wrong-recovery-key-for-tests-only!!")

    # One flipped ciphertext byte fails GCM authentication.
    tampered = copy.deepcopy(envelope)
    entry = next(iter(tampered["entries"].values()))
    raw = bytearray(bytes.fromhex(entry["ciphertext"]))
    raw[0] ^= 0x01
    entry["ciphertext"] = raw.hex()
    with pytest.raises(CryptEnvelopeError, match=r"failed authentication"):
        open_crypt_envelope(tampered, recovery_key=RECOVERY_KEY)

    # Tampered wrapping fails the header digest binding.
    tampered_wrap = copy.deepcopy(envelope)
    raw_wrap = bytearray(bytes.fromhex(tampered_wrap["wrapped_key"]))
    raw_wrap[-1] ^= 0x01
    tampered_wrap["wrapped_key"] = raw_wrap.hex()
    with pytest.raises(CryptEnvelopeError, match=r"^header\.wrapped_key_digest:"):
        open_crypt_envelope(tampered_wrap, recovery_key=RECOVERY_KEY)

