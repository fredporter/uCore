"""Reference pins — immutable source and output revisions for Binder, Feed and Nuggets.

A pin names one exact revision of one artifact:

* ``binder_source`` — an attached Binder source (original bytes and normalized markdown);
* ``edition_output`` — the frozen Markdown of one accepted Binder edition;
* ``nugget`` — the compact extract a Nugget carries, including its byte span;
* ``publication`` — a distributed edition output.

Pins resolve through the AV-01 content-addressed Vault history, so a working file may be
revised, replaced or removed without changing what an earlier citation means. Nothing here
copies a corpus: a pin is a reference to a commit plus the digests needed to verify it.

A pin set is protected by ``pin_digest`` (SHA-256 over the canonical, sorted set), so any
later edit to a manifest is detectable instead of silent.

Spec: docs/plans/VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md (AV-02)
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from pathlib import Path
from typing import Any, Iterable

from app.services.preservation_gate import stable_source_id
from app.services.vault_history import (
    HistoryCorrupt,
    VaultHistoryStore,
    canonical_json,
    sha256_bytes,
)

log = logging.getLogger("ucore.reference_pins")

PIN_SCHEMA = "ucore.reference.pin/1"
PINS_SCHEMA = "ucore.reference.pins/1"
PIN_KINDS = frozenset({"binder_source", "edition_output", "nugget", "publication"})

STATE_PINNED = "pinned"
STATE_REVISED = "revised"
STATE_UNAVAILABLE = "unavailable"

#: Fields a pin carries. A fixed projection keeps ``pin_digest`` stable across a JSON
#: round-trip: unknown keys are dropped instead of silently changing the digest.
PIN_FIELDS = (
    "schema",
    "kind",
    "reference_id",
    "source_id",
    "revision",
    "payload_sha256",
    "output_sha256",
    "extract",
    "path",
    "size",
    "boundary",
    "provider",
    "captured_at",
    "recipe",
)

_DIGEST_FIELDS = ("source_id", "revision", "payload_sha256")


class PinError(ValueError):
    """A pin or reference identifier is malformed."""


class PinUnavailable(PinError):
    """A pin cannot be verified from the history it names."""


# ── digests and identifiers ──────────────────────────────────────────────


def sha256_file(path: Path | str) -> str:
    """Return the SHA-256 of a file's bytes, streamed so large sources stay bounded."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_id_for(path: Path | str, *, boundary: str = "user") -> str:
    """Stable, lowercase history source id for one working path.

    The same path reused for a revised payload keeps the same id, so revisions form a
    chain instead of unrelated sources.
    """
    return stable_source_id(path, boundary=boundary)


def _checked_reference(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PinError(f"{label} must be a non-empty string")
    if any(character in value for character in "\r\n"):
        raise PinError(f"{label} must not contain line breaks")
    return value.strip()


def binder_source_reference(binder_id: str, doc_id: str) -> str:
    return f"binder_source:{_checked_reference(binder_id, 'binder_id')}:{_checked_reference(doc_id, 'doc_id')}"


def edition_reference(binder_id: str, edition: int) -> str:
    if type(edition) is not int or edition < 1:
        raise PinError("edition must be a positive integer")
    return f"edition_output:{_checked_reference(binder_id, 'binder_id')}:{edition}"


def nugget_reference(component_id: str, version: str) -> str:
    return f"nugget:{_checked_reference(component_id, 'component_id')}:{_checked_reference(version, 'version')}"


def publication_reference(binder_id: str, edition: int, receipt_id: str) -> str:
    if type(edition) is not int or edition < 1:
        raise PinError("edition must be a positive integer")
    return (
        f"publication:{_checked_reference(binder_id, 'binder_id')}:{edition}:"
        + _checked_reference(receipt_id, "receipt_id")
    )


# ── pin construction ─────────────────────────────────────────────────────


def make_pin(
    *,
    kind: str,
    reference_id: str,
    source_id: str,
    commit: dict[str, Any],
    output_sha256: str = "",
    extract: dict[str, Any] | None = None,
    path: str = "",
    boundary: str = "user",
    provider: str = "",
    recipe: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one pin from a committed history revision."""
    if kind not in PIN_KINDS:
        raise PinError(f"unknown pin kind: {kind}")
    revision = commit.get("id")
    payload_sha256 = commit.get("payload_sha256")
    if not isinstance(revision, str) or not revision:
        raise PinError("commit has no id")
    if not isinstance(payload_sha256, str) or not payload_sha256:
        raise PinError("commit has no payload digest")
    pin = {
        "schema": PIN_SCHEMA,
        "kind": kind,
        "reference_id": _checked_reference(reference_id, "reference_id"),
        "source_id": _checked_reference(source_id, "source_id"),
        "revision": revision,
        "payload_sha256": payload_sha256,
        "output_sha256": output_sha256 or "",
        "extract": dict(extract) if extract else None,
        "path": path or commit.get("path", ""),
        "size": int(commit.get("original_bytes", 0)),
        "boundary": boundary or "user",
        "provider": provider or commit.get("provider", ""),
        "captured_at": commit.get("created_at", ""),
        "recipe": dict(recipe) if recipe else None,
    }
    return project_pin(pin)


def project_pin(pin: dict[str, Any]) -> dict[str, Any]:
    """Return the fixed, JSON-safe field projection used for digests."""
    if not isinstance(pin, dict):
        raise PinError("a pin must be a mapping")
    projected: dict[str, Any] = {}
    for field in PIN_FIELDS:
        value = pin.get(field)
        if field == "schema":
            projected[field] = PIN_SCHEMA
        elif field in {"extract", "recipe"}:
            projected[field] = dict(value) if isinstance(value, dict) and value else None
        elif field == "size":
            projected[field] = int(value or 0)
        else:
            projected[field] = "" if value is None else str(value)
    if projected["kind"] not in PIN_KINDS:
        raise PinError(f"unknown pin kind: {projected['kind']}")
    for field in _DIGEST_FIELDS:
        if not projected[field]:
            raise PinError(f"pin is missing {field}")
    return projected


def normalize_pins(pins: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Project and order a pin set so its digest is stable across runs."""
    ordered = [project_pin(pin) for pin in pins]
    ordered.sort(key=lambda pin: (pin["kind"], pin["reference_id"], pin["revision"]))
    return ordered


def pin_digest(pins: Iterable[dict[str, Any]]) -> str:
    """SHA-256 over the canonical pin set."""
    payload = {"schema": PINS_SCHEMA, "pins": normalize_pins(pins)}
    return sha256_bytes(canonical_json(payload))


def pins_verified(pins: Iterable[dict[str, Any]], digest: str | None) -> bool:
    """Check a stored ``pin_digest`` against the pin set it claims to cover."""
    if not isinstance(digest, str) or not digest:
        return False
    return hmac.compare_digest(pin_digest(pins), digest)


def pins_complete(pins: Iterable[dict[str, Any]]) -> bool:
    """True when every pin names a verifiable revision and payload."""
    projected = normalize_pins(pins)
    return all(pin["revision"] and pin["payload_sha256"] for pin in projected)


def summarize_pins(pins: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Compact accounting block for manifests and receipts."""
    projected = normalize_pins(pins)
    counts: dict[str, int] = {}
    for pin in projected:
        counts[pin["kind"]] = counts.get(pin["kind"], 0) + 1
    return {
        "schema": PINS_SCHEMA,
        "count": len(projected),
        "kinds": counts,
        "complete": pins_complete(projected),
        "digest": pin_digest(projected) if projected else "",
    }


# ── capture and resolve ──────────────────────────────────────────────────


def capture_pin(
    store: VaultHistoryStore,
    data: bytes,
    *,
    kind: str,
    reference_id: str,
    source_id: str,
    path: str,
    boundary: str = "user",
    provider: str = "",
    event: str = "capture",
    output_sha256: str = "",
    extract: dict[str, Any] | None = None,
    recipe: dict[str, Any] | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Pin ``data`` at ``source_id``, reusing the head when it already holds these bytes.

    Reuse keeps repeated accepts free of new commits; a genuine revision adds one commit on
    the same chain, so earlier pins keep resolving to their own bytes.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise PinError("pin payload must be bytes")
    payload_sha256 = sha256_bytes(bytes(data))
    head = store.head(source_id)
    commit: dict[str, Any] | None = None
    if head and head.get("head"):
        candidate = store.read_commit(head["head"], verify=True)
        if candidate.get("payload_sha256") == payload_sha256:
            commit = candidate
    reused = commit is not None
    if commit is None:
        receipt = store.capture(
            source_id,
            bytes(data),
            path=path,
            provider=provider,
            event=event,
            boundary=boundary,
            note=note,
        )
        commit = store.read_commit(receipt["commit_id"], verify=True)
    pin = make_pin(
        kind=kind,
        reference_id=reference_id,
        source_id=source_id,
        commit=commit,
        output_sha256=output_sha256,
        extract=extract,
        path=path,
        boundary=boundary,
        provider=provider,
        recipe=recipe,
    )
    pin["reused_revision"] = reused
    return pin


def resolve_pin(
    pin: dict[str, Any],
    store: VaultHistoryStore,
    *,
    verify_payload: bool = True,
) -> dict[str, Any]:
    """Resolve one pin to its exact bytes without following the working head.

    Returns ``pinned`` (commit and payload verified), ``revised`` (a newer revision exists —
    reported, never followed) or ``unavailable`` (missing or inconsistent history —
    refused, never downgraded).
    """
    projected = project_pin(pin)
    source_id = projected["source_id"]
    revision = projected["revision"]
    result: dict[str, Any] = {
        "schema": PIN_SCHEMA,
        "reference_id": projected["reference_id"],
        "kind": projected["kind"],
        "source_id": source_id,
        "revision": revision,
        "payload_sha256": projected["payload_sha256"],
        "output_sha256": projected["output_sha256"],
        "state": STATE_UNAVAILABLE,
        "verified": False,
        "head": None,
        "reason": "",
    }
    try:
        commit = store.read_commit(revision, verify=True)
    except (HistoryCorrupt, OSError, ValueError) as exc:
        result["reason"] = f"commit_unavailable: {exc}"
        return result

    if commit.get("source_id") != source_id:
        result["reason"] = "source_mismatch"
        return result
    if commit.get("payload_sha256") != projected["payload_sha256"]:
        result["reason"] = "payload_digest_mismatch"
        return result
    if verify_payload:
        try:
            data = store.payload_for(revision)
        except (HistoryCorrupt, OSError, ValueError) as exc:
            result["reason"] = f"payload_unavailable: {exc}"
            return result
        if sha256_bytes(data) != projected["payload_sha256"]:
            result["reason"] = "payload_digest_mismatch"
            return result

    head = store.head(source_id)
    head_revision = head.get("head") if head else None
    result["head"] = head_revision
    result["verified"] = True
    result["state"] = STATE_PINNED if head_revision in (None, revision) else STATE_REVISED
    return result


def resolve_pins(
    pins: Iterable[dict[str, Any]],
    store: VaultHistoryStore,
    *,
    verify_payload: bool = True,
) -> dict[str, Any]:
    """Resolve a pin set and report the worst state, for manifest and receipt checks."""
    resolved = [
        resolve_pin(pin, store, verify_payload=verify_payload) for pin in normalize_pins(pins)
    ]
    states = {item["state"] for item in resolved}
    if STATE_UNAVAILABLE in states or not resolved:
        overall = STATE_UNAVAILABLE
    elif STATE_REVISED in states:
        overall = STATE_REVISED
    else:
        overall = STATE_PINNED
    return {
        "schema": PINS_SCHEMA,
        "state": overall,
        "count": len(resolved),
        "pins": resolved,
    }


def require_pinned(pin: dict[str, Any], store: VaultHistoryStore) -> dict[str, Any]:
    """Resolve a pin, refusing anything that is not currently verifiable."""
    resolved = resolve_pin(pin, store)
    if resolved["state"] == STATE_UNAVAILABLE:
        raise PinUnavailable(resolved.get("reason") or "pin unavailable")
    return resolved
