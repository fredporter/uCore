"""This installation's identity, and the loopback rule that keeps it local.

Two runtimes may run the same uCore build — a Mac and an always-on CMMint drone.
Ownership of a day's work therefore has to name *which installation* owns it, not
which codebase: a laptop waking up while the drone owns the night must not replay
the job. That identity is a UUID minted once, stored beside the rest of the host's
configuration and never derived from the machine name (a rename is not a new owner).

The loopback rule lives here too, because it is the same question: an installation
is a local thing. Cronova already refuses a non-loopback base URL; uCore itself has
been binding every interface by default, which is not the same guarantee.
"""
from __future__ import annotations

import json
import os
import platform
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings

SCHEMA = "ucore.installation/1"

#: Hosts that mean "this machine only". A federated drone is *not* one of these,
#: which is why federation needs authentication rather than a flag.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

#: Escape hatch for someone deliberately serving the console on a network. It must
#: be set explicitly, and it is logged as a warning when used.
ALLOW_REMOTE_ENV = "UCORE_ALLOW_REMOTE"


class BindingError(RuntimeError):
    """Raised when uCore is asked to serve beyond loopback without consent."""


def is_loopback(host: str) -> bool:
    return (host or "").strip().casefold() in LOOPBACK_HOSTS


def enforce_loopback(host: str, *, environ: dict[str, str] | None = None) -> None:
    """Refuse a non-loopback bind unless the operator opted in.

    ``0.0.0.0`` is the dangerous default: it looks like "listen everywhere" and is
    exactly what a laptop joins public Wi-Fi with. Refusing it by default makes the
    exposure a decision instead of an accident.
    """
    env = environ if environ is not None else os.environ
    if is_loopback(host):
        return
    if str(env.get(ALLOW_REMOTE_ENV, "")).strip().lower() in {"1", "true", "yes"}:
        return
    raise BindingError(
        f"refusing to bind {host!r}: uCore serves the local console and must stay on "
        f"loopback. Set {ALLOW_REMOTE_ENV}=1 only if you have enabled authentication "
        "and intend to serve it on a network."
    )


def installation_path() -> Path:
    return settings.udos_home / "config" / "installation.json"


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("uid") else None


def ensure(path: Path | None = None) -> dict[str, Any]:
    """Read this installation's identity, minting it once if absent."""
    target = path or installation_path()
    existing = _read(target)
    if existing is not None:
        return existing

    record = {
        "schema": SCHEMA,
        "uid": uuid.uuid4().hex,
        "created_at": datetime.now(tz=UTC).isoformat(),
        "host": platform.node(),
        "role": role(),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(target)
    return record


def uid(path: Path | None = None) -> str:
    """The installation id used in ownership keys."""
    return str(ensure(path)["uid"])


def role() -> str:
    """``laptop`` or ``drone``. A drone has no logged-in user session."""
    return os.environ.get("UCORE_HOST_ROLE", "laptop").strip().lower() or "laptop"


def has_session() -> bool:
    """Whether a human is present for jobs that need one (clipboard capture)."""
    return role() != "drone"


def owner_key(job_id: str, day: str, *, installation: str | None = None) -> str:
    """The ownership key for one job on one day in one installation.

    This is the duplicate-management primitive: a retry, a wake-from-sleep burst or
    a second dispatcher that resolves to the same key must re-attach to the day's
    effect rather than repeat it.
    """
    return f"{installation or uid()}:{job_id}:{day}"
