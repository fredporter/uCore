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

#: How two installations reach each other. Recorded rather than assumed, because
#: the old doctrine ("loopback, because authentication is off") inverts the moment
#: a console leaves loopback. ``CronovaSupervisor`` reads the same record.
FEDERATION_ENV = "UCORE_FEDERATION_TRANSPORT"
FEDERATION_DEFAULT = "loopback"
FEDERATION_CHOICES = ("loopback", "tailnet", "wireguard", "cronova-auth")

#: Transports that confine remote access to a private interface or an authenticated
#: console. Everything except the default needs one of these named explicitly.
FEDERATION_REMOTE_CHOICES = frozenset({"tailnet", "wireguard", "cronova-auth"})

FEDERATION_DOCTRINE = (
    "leaving loopback means authentication is no longer optional: confine the "
    "console to a tailnet or WireGuard interface, or require Cronova auth with an "
    "admin/viewer token; loopback is the only transport where authentication is absent"
)


class BindingError(RuntimeError):
    """Raised when uCore is asked to serve beyond loopback without consent."""


class TransportError(ValueError):
    """Raised when the declared federation transport is not a recorded choice.

    An unrecognised transport is refused rather than treated as the default: a typo
    that silently means "loopback" would leave a remote console unconfined while the
    configuration claimed otherwise.
    """


def is_loopback(host: str) -> bool:
    return (host or "").strip().casefold() in LOOPBACK_HOSTS


def federation_transport(environ: dict[str, str] | None = None) -> str:
    """The recorded transport between installations, or the loopback default.

    Unset is ``loopback``, because that is what a fresh install does. An unknown
    value raises instead of falling back: the record has to mean something.
    """
    env = environ if environ is not None else os.environ
    choice = str(env.get(FEDERATION_ENV, "") or "").strip().lower()
    if not choice:
        return FEDERATION_DEFAULT
    if choice not in FEDERATION_CHOICES:
        raise TransportError(
            f"{FEDERATION_ENV}={choice!r} is not a recorded transport; "
            f"choose one of {', '.join(FEDERATION_CHOICES)}"
        )
    return choice


def federation_record(environ: dict[str, str] | None = None) -> dict:
    """What was chosen, whether it needs authentication, and why.

    This is the answer to "which one did we pick" that the card asks for, so it
    rides on ``/api/system/ops`` and ``/api/system/hosts`` rather than living in a
    document that can drift.
    """
    env = environ if environ is not None else os.environ
    transport = federation_transport(env)
    declared = bool(str(env.get(FEDERATION_ENV, "") or "").strip())
    return {
        "schema": "ucore.federation/1",
        "transport": transport,
        "requires_auth": transport in FEDERATION_REMOTE_CHOICES,
        "source": FEDERATION_ENV if declared else "default",
        "doctrine": FEDERATION_DOCTRINE,
    }


def enforce_loopback(host: str, *, environ: dict[str, str] | None = None) -> None:
    """Refuse a non-loopback bind unless the operator opted in *and* named a transport.

    ``0.0.0.0`` is the dangerous default: it looks like "listen everywhere" and is
    exactly what a laptop joins public Wi-Fi with. Refusing it by default makes the
    exposure a decision instead of an accident.

    Consent alone is no longer enough. ``UCORE_ALLOW_REMOTE=1`` says "I mean it";
    a named transport says *how the exposed console is confined*, and the card's
    point is that "loopback because authentication is off" inverts as soon as the
    console leaves loopback.
    """
    env = environ if environ is not None else os.environ
    if is_loopback(host):
        return
    consent = str(env.get(ALLOW_REMOTE_ENV, "")).strip().lower() in {"1", "true", "yes"}
    if not consent:
        raise BindingError(
            f"refusing to bind {host!r}: uCore serves the local console and must stay on "
            f"loopback. Set {ALLOW_REMOTE_ENV}=1 and name a transport in "
            f"{FEDERATION_ENV} ({', '.join(FEDERATION_REMOTE_CHOICES)}) only if you have "
            "enabled authentication and intend to serve it on a network."
        )
    try:
        transport = federation_transport(env)
    except TransportError as exc:
        # The bind is refused either way, so callers only handle one exception family:
        # ``__main__`` catches BindingError and exits 2.
        raise BindingError(str(exc)) from exc
    if transport not in FEDERATION_REMOTE_CHOICES:
        raise BindingError(
            f"refusing to bind {host!r}: {ALLOW_REMOTE_ENV}=1 is set but no transport is "
            f"named. Set {FEDERATION_ENV} to one of "
            f"{', '.join(sorted(FEDERATION_REMOTE_CHOICES))} so the exposed console is "
            "confined to an authenticated overlay; loopback is the only transport where "
            "authentication is optional."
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


def host_id() -> str:
    """The host identity ownership is expressed in: installation *and* host role.

    A laptop and a drone can share an install id when one profile is cloned onto
    the other; they cannot share a role. Appending the role keeps
    ``macbook.local-arm64-af6f24a3#laptop`` and ``…-af6f24a3#drone`` distinct, so a
    waking laptop cannot inherit the drone's night.

    An empty result means the installation identity has not been initialised. Callers
    must treat that as "unresolvable" rather than inventing an owner.
    """
    base = uid()
    if not base:
        return ""
    return f"{base}#{role()}"


def day_key(job_id: str, day: str) -> str:
    """The row identity of one job on one day: ``backup:2026-12-01``.

    This is the scope in which only one host may own, so it is the ledger's primary
    key. It is deliberately *not* installation-scoped: two installations disagreeing
    about who owns the same job-day is the whole question.
    """
    return f"{job_id}:{day}"


def owner_key(
    job_id: str,
    day: str,
    *,
    installation: str | None = None,
    host: str | None = None,
) -> str:
    """The receipt label for one job on one day.

    Without ``host`` this is the installation-scoped duplicate-management primitive
    it has always been — a retry, a wake-from-sleep burst or a second dispatcher that
    resolves to the same key re-attaches to the day's effect instead of repeating it.

    With ``host`` it names the owning host too, which is what a receipt has to say
    once two hosts can both run the same build.
    """
    prefix = f"{installation or uid()}"
    if host:
        return f"{prefix}:{host}:{job_id}:{day}"
    return f"{prefix}:{job_id}:{day}"
