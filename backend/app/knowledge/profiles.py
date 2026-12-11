"""Crypt/Drone/Tomb distribution-profile descriptor contract (K14, card ``2c647``).

A distribution profile describes how a *selected package* (a K03 knowledge
edition, validated by :mod:`app.knowledge.editions`) is carried to a device or
principal. It is deliberately separate from the human role axis: ``tomb``,
``crypt`` and ``drone`` are device/distribution profiles, never human
permission levels, and a descriptor naming a human role (``wizard``,
``sorcerer``, ``knight`` or a legacy alias) as its kind is refused by name.
Role migration itself belongs to K09; this module never rewrites identities.

Kinds (target definitions in ``docs/UDOS_DOCUMENTATION.md``):

- ``tomb``  — public resource: a selected edition, its digest and offline
  reader compatibility. A Tomb is sealed, not writable.
- ``crypt`` — an encrypted Tomb: the same edition reference plus an explicit
  encryption and recovery declaration. A Crypt without a declared recovery
  method is refused by name; there is no plaintext fallback.
- ``drone`` — network access: an enrolled gateway descriptor naming owner,
  scopes, budgets, expiry and revocation. This pass is local and
  Google-Tasks-only (the shipped gateway in
  ``app.services.connections.drone``); remote enrollment is deferred.

Integrity is **digest-only** in this pass: a declared ``signature`` is
refused until an operator chooses the signing trust root (plan decision
D2). ``public_metadata()`` is the only projection safe to advertise (for
example in a Beacon): identity, kind, edition reference and digest — never
payload paths, titles or key material.

This module validates descriptors only. It installs nothing (the edition
installer in :mod:`app.knowledge.editions` owns stage/verify/activate/
rollback), opens no network connection and writes no files.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets as pysecrets
from datetime import datetime
from typing import Any

log_name = "ucore.knowledge.profiles"

PROFILE_SCHEMA = "ucore-distribution-profile/1"
CRYPT_ENVELOPE_SCHEMA = "ucore-crypt-envelope/1"
PROFILE_KINDS = ("tomb", "crypt", "drone")

# Human roles are K09's axis, not distribution kinds. Historical spellings
# (``sorceror``) and WordPress-style roles are refused too: a stored legacy
# profile string must surface as an error here, never as a silent grant.
HUMAN_ROLES = frozenset(
    {
        "wizard",
        "sorcerer",
        "sorceror",
        "knight",
        "ghost",
        "administrator",
        "admin",
        "editor",
        "author",
        "subscriber",
    }
)

HARDWARE_TIERS = frozenset({"apple-silicon-macos", "pc-x86_64", "intel-mac", "arm-sbc"})
PRINCIPAL_KINDS = frozenset({"device", "service"})

# This pass: the shipped local gateway only (plan decision D4).
DRONE_PROVIDERS = frozenset({"google"})
DRONE_OPERATIONS = frozenset({"tasks.preview"})

CRYPT_ALGORITHM = "AES-256-GCM"
CRYPT_KEY_WRAPPING = "owner-recovery-key"
CRYPT_RECOVERY_METHOD = "owner-recovery-key"
CRYPT_LOST_RECOVERY = "unrecoverable"

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DERIVED_KEYS = frozenset({"digest"})

AESGCM: Any
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM as _AESGCM

    AESGCM = _AESGCM
except ImportError:  # pragma: no cover - exercised only without cryptography
    AESGCM = None


class ProfileError(ValueError):
    """Raised when a distribution-profile descriptor is invalid.

    The message always begins with the offending field path, for example
    ``crypt.recovery: ...``, mirroring ``EditionManifestError``.
    """


class CryptEnvelopeError(ValueError):
    """Raised when a Crypt envelope cannot be sealed or opened.

    The message always begins with the offending field path. There is no
    plaintext fallback: a wrong recovery key or a tampered ciphertext is an
    error, never a best-effort decode.
    """


def _fail(field: str, message: str) -> None:
    raise ProfileError(f"{field}: {message}")


def _cfail(field: str, message: str) -> None:
    raise CryptEnvelopeError(f"{field}: {message}")


def _require_mapping(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(field, "must be an object")
    return value


def _require_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        _fail(field, "must be a list")
    return value


def _require_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(field, "must be a non-empty string")
    return value.strip()


def _require_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        _fail(field, "must be a boolean")
    return value


def _require_int(value: Any, field: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(field, "must be an integer")
    if minimum is not None and value < minimum:
        _fail(field, f"must be at least {minimum}")
    return value


def _require_slug(value: Any, field: str) -> str:
    text = _require_text(value, field)
    if not _SLUG_RE.match(text):
        _fail(field, "must be a lowercase identifier of letters, digits, dot, dash or underscore")
    return text


def _require_timestamp(value: Any, field: str) -> str:
    text = _require_text(value, field)
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        _fail(field, "must be an ISO-8601 timestamp")
    return text


def _require_sha256(value: Any, field: str) -> str:
    digest = _require_text(value, field).lower()
    if not _SHA256_RE.match(digest):
        _fail(field, "must be 64 hexadecimal characters")
    return digest


def profile_digest(descriptor: dict[str, Any]) -> str:
    """Return the sha256 of the canonical descriptor JSON (derived keys removed)."""
    if not isinstance(descriptor, dict):
        raise ProfileError("profile: must be a JSON object")
    payload = {key: value for key, value in descriptor.items() if key not in _DERIVED_KEYS}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_edition_ref(raw: Any) -> dict[str, Any]:
    edition = _require_mapping(raw, "edition")
    compatibility = _require_mapping(
        edition.get("reader_compatibility"), "edition.reader_compatibility"
    )
    if not compatibility:
        _fail("edition.reader_compatibility", "must declare at least one reader")
    normalized_compat: dict[str, Any] = {}
    for reader, value in compatibility.items():
        _require_text(reader, "edition.reader_compatibility")
        normalized_compat[str(reader)] = _require_text(
            value, f"edition.reader_compatibility.{reader}"
        )
    return {
        "edition_id": _require_slug(edition.get("edition_id"), "edition.edition_id"),
        "version": _require_text(edition.get("version"), "edition.version"),
        "manifest_digest": _require_sha256(
            edition.get("manifest_digest"), "edition.manifest_digest"
        ),
        "reader_compatibility": normalized_compat,
    }


def _validate_crypt_section(raw: Any) -> dict[str, Any]:
    crypt = _require_mapping(raw, "crypt")
    algorithm = _require_text(crypt.get("algorithm"), "crypt.algorithm")
    if algorithm != CRYPT_ALGORITHM:
        _fail("crypt.algorithm", f"must be '{CRYPT_ALGORITHM}'")
    recovery = _require_mapping(crypt.get("recovery"), "crypt.recovery")
    method = _require_text(recovery.get("method"), "crypt.recovery.method")
    if method != CRYPT_RECOVERY_METHOD:
        _fail(
            "crypt.recovery.method",
            f"must be '{CRYPT_RECOVERY_METHOD}'; a Crypt without a declared recovery method is refused",
        )
    key_wrapping = _require_text(crypt.get("key_wrapping"), "crypt.key_wrapping")
    if key_wrapping != CRYPT_KEY_WRAPPING:
        _fail("crypt.key_wrapping", f"must be '{CRYPT_KEY_WRAPPING}'")
    lost = _require_text(crypt.get("lost_recovery"), "crypt.lost_recovery")
    if lost != CRYPT_LOST_RECOVERY:
        _fail(
            "crypt.lost_recovery",
            f"must be '{CRYPT_LOST_RECOVERY}'; lost recovery is stated plainly, never silently bypassed",
        )
    return {
        "algorithm": algorithm,
        "key_wrapping": key_wrapping,
        "wrapped_key_digest": _require_sha256(
            crypt.get("wrapped_key_digest"), "crypt.wrapped_key_digest"
        ),
        "recovery": {
            "method": method,
            "custody": _require_text(recovery.get("custody"), "crypt.recovery.custody"),
        },
        "lost_recovery": lost,
    }


def _validate_drone_section(raw: Any) -> dict[str, Any]:
    drone = _require_mapping(raw, "drone")
    provider = _require_text(drone.get("provider"), "drone.provider")
    if provider not in DRONE_PROVIDERS:
        _fail(
            "drone.provider",
            f"'{provider}' is not qualified in this pass; expected one of {', '.join(sorted(DRONE_PROVIDERS))}",
        )
    budgets = _require_mapping(drone.get("budgets"), "drone.budgets")
    expiry_seconds = _require_int(
        budgets.get("expiry_seconds"), "drone.budgets.expiry_seconds", minimum=1
    )
    if expiry_seconds > 24 * 60 * 60:
        _fail("drone.budgets.expiry_seconds", "must not exceed 86400 (24 hours)")
    per_minute = _require_int(
        budgets.get("max_requests_per_minute"), "drone.budgets.max_requests_per_minute", minimum=1
    )
    if per_minute > 60:
        _fail("drone.budgets.max_requests_per_minute", "must not exceed 60 in this pass")
    raw_scopes = _require_list(drone.get("scopes"), "drone.scopes")
    if not raw_scopes:
        _fail("drone.scopes", "must list at least one scope")
    scopes: list[str] = []
    for index, value in enumerate(raw_scopes):
        scope = _require_text(value, f"drone.scopes[{index}]")
        if scope not in DRONE_OPERATIONS:
            _fail(
                f"drone.scopes[{index}]",
                f"'{scope}' is not a qualified Drone operation; expected one of {', '.join(sorted(DRONE_OPERATIONS))}",
            )
        if scope not in scopes:
            scopes.append(scope)
    revocation = _require_mapping(drone.get("revocation"), "drone.revocation")
    owner_revoke = _require_bool(revocation.get("owner_revoke"), "drone.revocation.owner_revoke")
    if not owner_revoke:
        _fail("drone.revocation.owner_revoke", "must be true; owner revoke must always be available")
    return {
        "provider": provider,
        "owner": _require_text(drone.get("owner"), "drone.owner"),
        "scopes": scopes,
        "budgets": {
            "expiry_seconds": expiry_seconds,
            "max_requests_per_minute": per_minute,
            "max_records": _require_int(
                budgets.get("max_records"), "drone.budgets.max_records", minimum=1
            ),
        },
        "revocation": {
            "owner_revoke": owner_revoke,
            "on_disconnect_revoke": _require_bool(
                revocation.get("on_disconnect_revoke"), "drone.revocation.on_disconnect_revoke"
            ),
        },
    }


def _validate_lifecycle(raw: Any) -> dict[str, Any]:
    lifecycle = _require_mapping(raw, "lifecycle")
    return {
        "offline_operation": _require_bool(
            lifecycle.get("offline_operation"), "lifecycle.offline_operation"
        ),
        "update": _require_text(lifecycle.get("update"), "lifecycle.update"),
        "recovery": _require_text(lifecycle.get("recovery"), "lifecycle.recovery"),
        "decommission": _require_text(lifecycle.get("decommission"), "lifecycle.decommission"),
    }
def validate_profile(descriptor: Any, *, expected_digest: str | None = None) -> dict[str, Any]:
    """Validate a distribution-profile descriptor and return it with its digest."""
    profile = _require_mapping(descriptor, "profile")
    if _require_text(profile.get("schema"), "schema") != PROFILE_SCHEMA:
        _fail("schema", f"must be '{PROFILE_SCHEMA}'")
    if "signature" in profile:
        _fail(
            "signature",
            "declared signatures are refused in this pass (digest-only); "
            "signing needs an operator-chosen trust root (D2)",
        )
    kind_raw = _require_text(profile.get("kind"), "kind")
    kind = kind_raw.lower()
    if kind in HUMAN_ROLES:
        _fail(
            "kind",
            f"'{kind_raw}' is a human role, not a distribution profile; "
            "human/device separation belongs to K09 and is never inherited here",
        )
    if kind not in PROFILE_KINDS:
        _fail("kind", f"must be one of {', '.join(PROFILE_KINDS)}")
    hardware_tier = _require_text(profile.get("hardware_tier"), "hardware_tier")
    if hardware_tier not in HARDWARE_TIERS:
        _fail("hardware_tier", f"must be one of {', '.join(sorted(HARDWARE_TIERS))}")
    sealed = _require_bool(profile.get("sealed"), "sealed")
    writable = _require_bool(profile.get("writable"), "writable")
    if sealed and writable:
        _fail("writable", "a sealed profile cannot be writable")
    principal = _require_mapping(profile.get("principal"), "principal")
    principal_kind = _require_text(principal.get("kind"), "principal.kind")
    if principal_kind not in PRINCIPAL_KINDS:
        _fail("principal.kind", f"must be one of {', '.join(sorted(PRINCIPAL_KINDS))}")
    normalized: dict[str, Any] = {
        "schema": PROFILE_SCHEMA,
        "profile_id": _require_slug(profile.get("profile_id"), "profile_id"),
        "kind": kind,
        "hardware_tier": hardware_tier,
        "sealed": sealed,
        "writable": writable,
        "principal": {
            "kind": principal_kind,
            "id": _require_text(principal.get("id"), "principal.id"),
        },
        "lifecycle": _validate_lifecycle(profile.get("lifecycle")),
    }
    if "edition" in profile:
        normalized["edition"] = _validate_edition_ref(profile.get("edition"))
    elif kind in ("tomb", "crypt"):
        _fail("edition", "tomb and crypt profiles must reference a selected edition")
    if kind == "crypt":
        if "crypt" not in profile:
            _fail("crypt", "a crypt profile must declare encryption and recovery")
        normalized["crypt"] = _validate_crypt_section(profile.get("crypt"))
    elif "crypt" in profile:
        _fail("crypt", "only crypt profiles may carry a crypt section")
    if kind == "drone":
        if "drone" not in profile:
            _fail(
                "drone",
                "a drone profile must declare provider, owner, scopes, budgets and revocation",
            )
        normalized["drone"] = _validate_drone_section(profile.get("drone"))
    elif "drone" in profile:
        _fail("drone", "only drone profiles may carry a drone section")
    digest = profile_digest(profile)
    if expected_digest is not None and expected_digest.lower() != digest:
        _fail("digest", f"descriptor digest {digest} does not match {expected_digest.lower()}")
    normalized["digest"] = digest
    return normalized



def describe_profile(descriptor: dict[str, Any]) -> dict[str, Any]:
    """Return the operator-facing summary of a validated descriptor."""
    validated = (
        descriptor
        if isinstance(descriptor, dict) and "digest" in descriptor
        else validate_profile(descriptor)
    )
    edition = validated.get("edition")
    return {
        "schema": validated["schema"],
        "profile_id": validated["profile_id"],
        "kind": validated["kind"],
        "digest": validated["digest"],
        "hardware_tier": validated["hardware_tier"],
        "sealed": validated["sealed"],
        "writable": validated["writable"],
        "principal": dict(validated["principal"]),
        "edition": dict(edition) if edition else None,
        "lifecycle": dict(validated["lifecycle"]),
    }


def public_metadata(descriptor: dict[str, Any]) -> dict[str, Any]:
    """Return the only projection safe to advertise (e.g. in a Beacon).

    Contains identity, kind, edition reference and digest — never payload
    paths, titles, scopes, budgets or key material.
    """
    validated = (
        descriptor
        if isinstance(descriptor, dict) and "digest" in descriptor
        else validate_profile(descriptor)
    )
    metadata: dict[str, Any] = {
        "schema": PROFILE_SCHEMA,
        "profile_id": validated["profile_id"],
        "kind": validated["kind"],
        "digest": validated["digest"],
    }
    edition = validated.get("edition")
    if edition:
        metadata["edition_id"] = edition["edition_id"]
        metadata["edition_version"] = edition["version"]
        metadata["edition_digest"] = edition["manifest_digest"]
    return metadata


# --- Tomb adapter (S2) ------------------------------------------------------
# A Tomb descriptor is a mapping onto a validated K03 edition manifest. The
# stage/verify/activate/rollback lifecycle below delegates unchanged to
# editions.py; this module never copies install logic a second time.


def tomb_descriptor_from_edition(
    manifest: dict[str, Any], *, profile_id: str, hardware_tier: str = "apple-silicon-macos"
) -> dict[str, Any]:
    """Build a validated Tomb descriptor from a validated edition manifest.

    ``manifest`` may be a raw manifest dict or a ``validate_manifest`` result;
    either way the edition digest is recomputed with ``manifest_digest`` so a
    tampered manifest cannot smuggle a mismatched reference.
    """
    from app.knowledge.editions import manifest_digest

    edition_id = _require_slug(manifest.get("edition_id"), "edition.edition_id")
    version = _require_text(manifest.get("version"), "edition.version")
    compatibility = manifest.get("reader_compatibility")
    if not isinstance(compatibility, dict) or not compatibility:
        _fail("edition.reader_compatibility", "must declare at least one reader")
    descriptor: dict[str, Any] = {
        "schema": PROFILE_SCHEMA,
        "profile_id": profile_id,
        "kind": "tomb",
        "hardware_tier": hardware_tier,
        "sealed": True,
        "writable": False,
        "principal": {"kind": "device", "id": profile_id},
        "edition": {
            "edition_id": edition_id,
            "version": version,
            "manifest_digest": manifest_digest(manifest),
            "reader_compatibility": dict(compatibility),
        },
        "lifecycle": {
            "offline_operation": True,
            "update": "staged edition activation with rollback (editions.py)",
            "recovery": "rollback to the retained previous edition",
            "decommission": "remove the installed edition tree and active pointer",
        },
    }
    return validate_profile(descriptor)


def install_tomb(
    manifest_path: Any,
    payload_root: Any,
    destination: Any,
    *,
    profile_id: str,
    hardware_tier: str = "apple-silicon-macos",
    staging_root: Any = None,
    release: bool = True,
) -> dict[str, Any]:
    """Stage, verify and activate a Tomb edition on a disposable root.

    Returns the validated Tomb descriptor alongside the installer receipts.
    Activation refuses unsafe destinations and tampered bytes exactly as the
    edition installer does, because those checks live in one place only.
    """
    from app.knowledge.editions import activate, load_manifest, stage, verify

    manifest = load_manifest(manifest_path, release=release, payload_root=payload_root)
    descriptor = tomb_descriptor_from_edition(
        manifest, profile_id=profile_id, hardware_tier=hardware_tier
    )
    staged = stage(manifest_path, payload_root, staging_root, release=release)
    verified = verify(staged)
    if verified.get("source_manifest_digest") != descriptor["edition"]["manifest_digest"]:
        _fail("edition.manifest_digest", "staged edition digest does not match the Tomb descriptor")
    activated = activate(staged, destination)
    return {"profile": descriptor, "staged": staged, "verified": verified, "active": activated["active"]}





# --- Crypt envelope (S3) ----------------------------------------------------
# Per-package AES-256-GCM data key, random nonce per entry, private entry
# names sealed inside the authenticated payload; the public header carries
# opaque entry ids only. The data key is wrapped by the owner recovery key
# (the secret-store pattern in app.secret.store: HKDF-derived key, no
# plaintext fallback). Lost recovery key = unrecoverable, stated plainly.


def _derive_recovery_key(recovery_key: bytes) -> bytes:
    """Derive the 256-bit wrapping key, mirroring secret/store.py."""
    if AESGCM is None:
        raise CryptEnvelopeError(
            "crypt.algorithm: encrypted envelopes require cryptography; plaintext fallback is disabled"
        )
    if len(recovery_key) == 32:
        return recovery_key
    from cryptography.hazmat.primitives import hashes  # type: ignore
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # type: ignore

    hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"ucore-crypt-envelope-v1")
    return hkdf.derive(recovery_key)


def _entry_id(index: int) -> str:
    return f"entry-{index:04d}"


def seal_crypt_envelope(
    files: dict[str, bytes], *, recovery_key: bytes, profile_id: str
) -> dict[str, Any]:
    """Seal ``files`` (name -> bytes) into a Crypt envelope dict.

    The returned envelope is JSON-safe: ``header`` is public metadata with
    opaque entry ids and ciphertext digests only; ``wrapped_key`` is the
    nonce-prefixed AES-256-GCM wrapping of the per-package data key;
    ``entries`` hold the sealed payload plus a sealed name index. No
    filenames, titles or plaintext bytes appear in the header.
    """
    if AESGCM is None:
        raise CryptEnvelopeError(
            "crypt.algorithm: encrypted envelopes require cryptography; plaintext fallback is disabled"
        )
    if not files:
        _cfail("entries", "must seal at least one file")
    _require_slug(profile_id, "profile_id")
    recovery = _derive_recovery_key(recovery_key)
    data_key = pysecrets.token_bytes(32)
    wrap_nonce = pysecrets.token_bytes(12)
    wrapped_key = wrap_nonce + AESGCM(recovery).encrypt(wrap_nonce, data_key, None)
    sealed_entries: dict[str, Any] = {}
    header_entries: list[dict[str, Any]] = []
    names: dict[str, str] = {}
    for index, (name, data) in enumerate(sorted(files.items())):
        nonce = pysecrets.token_bytes(12)
        ciphertext = AESGCM(data_key).encrypt(nonce, data, None)
        entry_id = _entry_id(index)
        sealed_entries[entry_id] = {"nonce": nonce.hex(), "ciphertext": ciphertext.hex()}
        header_entries.append(
            {"id": entry_id, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        )
        names[entry_id] = name
    index_nonce = pysecrets.token_bytes(12)
    index_ciphertext = AESGCM(data_key).encrypt(
        index_nonce, json.dumps(names, sort_keys=True).encode("utf-8"), None
    )
    sealed_entries["index"] = {"nonce": index_nonce.hex(), "ciphertext": index_ciphertext.hex()}
    return {
        "schema": CRYPT_ENVELOPE_SCHEMA,
        "profile_id": profile_id,
        "header": {
            "algorithm": CRYPT_ALGORITHM,
            "key_wrapping": CRYPT_KEY_WRAPPING,
            "wrapped_key_digest": hashlib.sha256(wrapped_key).hexdigest(),
            "entries": header_entries,
        },
        "wrapped_key": wrapped_key.hex(),
        "entries": sealed_entries,
    }





def open_crypt_envelope(envelope: dict[str, Any], *, recovery_key: bytes) -> dict[str, bytes]:
    """Open a sealed envelope with the owner recovery key.

    Wrong recovery key or any tampered ciphertext raises
    :class:`CryptEnvelopeError`; plaintext is never returned on failure.
    Entry names are recovered from the sealed index, never the header.
    """
    if AESGCM is None:
        raise CryptEnvelopeError(
            "crypt.algorithm: encrypted envelopes require cryptography; plaintext fallback is disabled"
        )
    if not isinstance(envelope, dict) or envelope.get("schema") != CRYPT_ENVELOPE_SCHEMA:
        _cfail("schema", f"must be '{CRYPT_ENVELOPE_SCHEMA}'")
    try:
        wrapped = bytes.fromhex(str(envelope.get("wrapped_key") or ""))
    except ValueError:
        _cfail("wrapped_key", "must be hex-encoded wrapping material")
    if len(wrapped) < 13:
        _cfail("wrapped_key", "wrapping material is truncated")
    header = envelope.get("header") if isinstance(envelope.get("header"), dict) else {}
    if header.get("wrapped_key_digest") != hashlib.sha256(wrapped).hexdigest():
        _cfail("header.wrapped_key_digest", "wrapped key does not match the public header digest")
    recovery = _derive_recovery_key(recovery_key)
    try:
        data_key = AESGCM(recovery).decrypt(wrapped[:12], wrapped[12:], None)
    except Exception:
        raise CryptEnvelopeError(
            "wrapped_key: recovery key does not open this envelope (wrong key or tampered wrapping)"
        ) from None
    entries = envelope.get("entries")
    if not isinstance(entries, dict) or not entries:
        _cfail("entries", "must list at least one sealed entry")
    index_entry = entries.get("index")
    if not isinstance(index_entry, dict):
        _cfail("entries.index", "sealed name index is missing")
    sealed_files: dict[str, bytes] = {}
    for entry_id, entry in entries.items():
        if entry_id == "index":
            continue
        if not isinstance(entry, dict):
            _cfail(f"entries.{entry_id}", "must be an object")
        try:
            nonce = bytes.fromhex(str(entry.get("nonce") or ""))
            ciphertext = bytes.fromhex(str(entry.get("ciphertext") or ""))
        except ValueError:
            _cfail(f"entries.{entry_id}", "nonce and ciphertext must be hex-encoded")
        try:
            sealed_files[entry_id] = AESGCM(data_key).decrypt(nonce, ciphertext, None)
        except Exception:
            raise CryptEnvelopeError(
                f"entries.{entry_id}: ciphertext failed authentication (tampered or wrong key)"
            ) from None
    try:
        index_nonce = bytes.fromhex(str(index_entry.get("nonce") or ""))
        index_cipher = bytes.fromhex(str(index_entry.get("ciphertext") or ""))
        names = json.loads(AESGCM(data_key).decrypt(index_nonce, index_cipher, None))
    except Exception:
        raise CryptEnvelopeError("entries.index: sealed name index failed authentication") from None
    if not isinstance(names, dict):
        _cfail("entries.index", "sealed name index must map entry ids to names")
    opened: dict[str, bytes] = {}
    for entry_id, name in names.items():
        if entry_id not in sealed_files:
            _cfail(f"entries.index.{entry_id}", "named entry is missing from the envelope")
        opened[str(name)] = sealed_files.pop(entry_id)
    if sealed_files:
        _cfail("entries", "envelope holds entries the sealed index does not name")
    return opened
