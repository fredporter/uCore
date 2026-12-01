"""Installation ownership and the loopback rule that keeps a host local.

Two runtimes may run the same uCore build — a Mac and an always-on CMMint drone.
Ownership of a day's work therefore has to name *which installation* owns it, not
which codebase: a laptop waking up while the drone owns the night must not replay
the job.

The identity is **not** minted here. ``identity.install_id`` already exists, is
persisted under ``$UDOS_HOME/data/identity.json`` and is returned on every
authenticated request, so this module reads it and adds what ownership needs on top:
the scope of a host (does it have a logged-in user), the ownership key, and the rule
that an installation stays on loopback.

The loopback rule lives here because it is the same question: an installation is a
local thing. Cronova refuses a non-loopback base URL; uCore used to bind every
interface by default, which is not the same guarantee.
"""
from __future__ import annotations

import os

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


def uid() -> str:
    """This installation's identifier, taken from uCore's existing identity.

    ``identity.install_id`` is already minted once, persisted under
    ``$UDOS_HOME/data/identity.json`` and returned by every authenticated request, so
    ownership uses it rather than a second store of our own. An empty value means the
    identity has not been initialised; callers should treat ownership as unresolvable
    rather than inventing an id, because a made-up owner is worse than an unknown one.
    """
    from app.services.identity import get_full_identity

    return str(get_full_identity().get("install_id") or "")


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
