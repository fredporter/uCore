"""Daily counts for uCore skills. No prompt, response, or estimated API spend."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

from app.core.settings import settings


def _connect() -> sqlite3.Connection:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(settings.data_dir / "skill-usage.sqlite3", timeout=2)
    db.execute("""CREATE TABLE IF NOT EXISTS skill_usage (
        day TEXT NOT NULL, skill TEXT NOT NULL, lane TEXT NOT NULL,
        runs INTEGER NOT NULL, failures INTEGER NOT NULL, duration_ms INTEGER NOT NULL,
        PRIMARY KEY (day, skill, lane)
    )""")
    return db


def record(skill: str, lane: str, *, failed: bool, duration_ms: int) -> None:
    now = datetime.now(UTC).date()
    with closing(_connect()) as db, db:
        db.execute(
            """INSERT INTO skill_usage VALUES (?, ?, ?, 1, ?, ?)
               ON CONFLICT(day, skill, lane) DO UPDATE SET
                 runs = runs + 1, failures = failures + excluded.failures,
                 duration_ms = duration_ms + excluded.duration_ms""",
            (now.isoformat(), skill, lane, int(failed), duration_ms),
        )
        db.execute("DELETE FROM skill_usage WHERE day < ?", ((now - timedelta(days=89)).isoformat(),))


def report() -> list[dict]:
    since = (datetime.now(UTC).date() - timedelta(days=29)).isoformat()
    with closing(_connect()) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """SELECT skill, lane, sum(runs) AS runs, sum(failures) AS failures,
                      sum(duration_ms) AS duration_ms
               FROM skill_usage WHERE day >= ? AND lane != 'developer'
               GROUP BY skill, lane ORDER BY runs DESC, skill""",
            (since,),
        )
        return [dict(row) for row in rows]
