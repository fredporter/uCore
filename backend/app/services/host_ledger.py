"""One owner per job-day, across hosts.

Two runtimes may run the same uCore build: the Snackbar Mac and an always-on CMMint
drone. Ownership of a day's work therefore cannot be scoped to the codebase, and it
cannot be scoped to the installation either — a cloned profile shares an install id.
It has to be scoped to the *host*.

``installation.day_key`` names the row identity (``backup:2026-12-01``); this store
makes "only one host may own that row" a database constraint rather than a
convention. The admit path is the same shape ``timing.claim_due`` already uses:
``INSERT … ON CONFLICT DO NOTHING``, then read back the incumbent. sqlite serialises
the writers, so the loser is told who won instead of silently duplicating the effect.

Nothing here executes a job. It answers one question — may this host run this job
today — and records the answer so the other host can read it.

Spec: docs/plans/CRONOVA_RUNTIME_SUPERVISION.md
Evidence: docs/handovers/CRONOVA_H6_DRONE_FEDERATION_2026-12-04.md
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.core.settings import settings
from app.services.installation import day_key as installation_day_key
from app.services.installation import owner_key as installation_owner_key
from app.utils.sqlite_helpers import get_sqlite_connection

SCHEMA = "ucore.host_ledger/1"

#: The verdict when another host holds the row. It is not a failure: the job has an
#: owner, just not this one.
OUTCOME_HELD_OVERSEAS = "held-overseas"


@dataclass(frozen=True)
class Claim:
    """The answer to "may this host run this job today", with the incumbent named."""

    admitted: bool
    owner: str
    day_key: str
    owner_key: str
    day: str
    since: str

    @property
    def held_elsewhere(self) -> bool:
        """True when this call lost the row and an owner is named.

        The owner may be this host itself (a re-attach after a retry), so callers
        that need "somebody *else* owns it" compare ``owner`` with their own host id.
        """
        return not self.admitted and bool(self.owner)

    def as_dict(self) -> dict:
        return {
            "admitted": self.admitted,
            "owner": self.owner,
            "day_key": self.day_key,
            "owner_key": self.owner_key,
            "day": self.day,
            "since": self.since,
        }



class HostLedger:
    """Durable ``job-day → owning host`` claims. No authority lives here."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or (settings.data_dir / "ownership.db")
        self._init_db()

    def _connect(self):
        return get_sqlite_connection(self._db_path)

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS claim (
                    job_id  TEXT NOT NULL,
                    day     TEXT NOT NULL,
                    host    TEXT NOT NULL,
                    install TEXT NOT NULL,
                    at      TEXT NOT NULL,
                    PRIMARY KEY (job_id, day)
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

    def admit(
        self,
        job_id: str,
        day: str,
        *,
        host: str,
        installation: str = "",
        now: datetime | None = None,
    ) -> Claim:
        """Claim ``job_id`` on ``day`` for ``host``; never steals an incumbent.

        * first host to ask → ``admitted=True``
        * a second host → ``admitted=False``, ``owner`` is the first host: it cannot
          admit the same job-day, which is what stops a laptop replaying the drone's
          night after a wake
        * the same host again → ``admitted=False``, ``owner`` is itself: a re-attach,
          not a duplicate, so a retry keeps working
        """
        host = (host or "").strip()
        installation = (installation or "").strip()
        key = installation_day_key(job_id, day)
        label = installation_owner_key(
            job_id, day, installation=installation or None, host=host or None
        )
        if not host:
            # Without a host identity there is no owner to name, so there is nothing
            # to admit. An unknown owner is better than an invented one.
            return Claim(False, "", key, label, day, "")
        stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat()
        conn = self._connect()
        try:
            cursor = conn.execute(
                """
                INSERT INTO claim (job_id, day, host, install, at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (job_id, day) DO NOTHING
                """,
                (job_id, day, host, installation, stamp),
            )
            inserted = cursor.rowcount == 1
            conn.commit()
            row = conn.execute(
                "SELECT host, at FROM claim WHERE job_id = ? AND day = ?",
                (job_id, day),
            ).fetchone()
        finally:
            conn.close()
        if row is None:  # pragma: no cover - the insert above guarantees a row
            return Claim(False, "", key, label, day, "")
        incumbent = str(row["host"])
        return Claim(inserted, incumbent, key, label, day, str(row["at"]))

    def claims(self, day: str) -> dict[str, str]:
        """Every claimed job on ``day``, as ``job_id → owning host``. Read-only."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT job_id, host FROM claim WHERE day = ? ORDER BY job_id",
                (day,),
            ).fetchall()
        finally:
            conn.close()
        return {str(row["job_id"]): str(row["host"]) for row in rows}

    def release(self, job_id: str, day: str, *, host: str) -> bool:
        """Drop a claim this host holds. Used by rollback and by operator cleanup.

        A claim is only released by its owner: an operator on the laptop cannot
        silently take the drone's night away from it.
        """
        conn = self._connect()
        try:
            cursor = conn.execute(
                "DELETE FROM claim WHERE job_id = ? AND day = ? AND host = ?",
                (job_id, day, (host or "").strip()),
            )
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()
