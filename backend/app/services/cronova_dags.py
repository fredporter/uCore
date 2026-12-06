"""The two Cronova DAGs uCore owns: one timing wakeup, one Feed poll.

Cronova supplies the clock, ordering, bounded retries and attempt logs. It supplies
no authority: each task is a fixed ``curl`` to one reviewed uCore entry point, which
performs its own admission, deduplication and receipting. So a retried or repeated
delivery is safe by construction — the endpoint decides, not the scheduler.

Two rules make that hold and are enforced by ``validate_dag``:

* the command text is fixed and contains no shell interpolation, so trigger input
  can never become command text;
* the target is a loopback URL, because the entry points authenticate the local
  profile and the Cronova console itself is unauthenticated by default.

Spec: docs/plans/CRONOVA_RUNTIME_SUPERVISION.md (runtime contract, items 1 and 3)
"""
from __future__ import annotations

from app.services.cronova_probe import ProbeError, validate_base_url

SCHEMA = "ucore.cronova.dags/1"

TIMING_DAG_ID = "ucore_timing_wakeup"
FEED_DAG_ID = "ucore_feed_poll"

TICK_PATH = "/api/host/schedules/tick"
SHADOW_PATH = "/api/system/maintenance/shadow"
FEED_INGEST_PATH = "/api/feed/ingest"

SHADOW_DAG_ID = "ucore_maintenance_shadow"

MAX_RETRIES = 5
MIN_TIMEOUT = 5
MAX_TIMEOUT = 600
FORBIDDEN_COMMAND_FRAGMENTS = ("$(", "${", "`", " rm ", "rm -", "-X DELETE", "sudo")

#: Fields Cronova's YAML parser accepts. Anything else is a parse error and the DAG
#: silently fails to load, so ``as_yaml`` drops uCore-only metadata such as ``schema``.
CRONOVA_DAG_FIELDS = frozenset({
    "dag_id", "schedule", "start_date", "catchup", "max_active_runs",
    "default_retries", "trigger_after", "description", "tasks",
})
CRONOVA_TASK_FIELDS = frozenset({
    "id", "type", "command", "deps", "pool", "retries", "retry_delay",
    "timeout", "trigger_rule",
})


class DagError(ValueError):
    """Raised when a DAG would grant itself authority or accept untrusted input."""


def _curl(url: str, *, timeout: int, body: str | None = None) -> str:
    parts = ["curl", "-fsS", f"--max-time {timeout}", "-X POST", url,
             "-H 'Content-Type: application/json'"]
    if body:
        parts.append(body)
    return " ".join(parts)


def timing_wakeup_dag(base_url: str, *, schedule: str = "* * * * *", retries: int = 2,
                      timeout: int = 120) -> dict:
    """Wake uCore once a minute so it derives and admits due occurrences itself.

    The task carries no schedule data: uFlow reloads the current registration on
    every wakeup, so a stale DAG revision cannot reintroduce an old schedule.
    """
    base = validate_base_url(base_url)
    return {
        "schema": SCHEMA,
        "dag_id": TIMING_DAG_ID,
        "schedule": schedule,
        "start_date": "2026-12-01",
        "catchup": False,
        "max_active_runs": 1,
        "default_retries": retries,
        "tasks": [
            {
                "id": "wake",
                "type": "shell",
                "command": _curl(f"{base}{TICK_PATH}", timeout=timeout),
                "retries": retries,
                "timeout": timeout,
            }
        ],
    }


def feed_poll_dag(base_url: str, *, staged_file: str, schedule: str = "*/15 * * * *",
                  retries: int = 2, timeout: int = 120) -> dict:
    """Submit one staged observation to the Feed intake.

    ``staged_file`` is a fixed path written by whatever produced the source data.
    The DAG never interpolates content into the command and never fetches a URL of
    its own: fetch, validation and normalisation stay with the producer, and
    ``/api/feed/ingest`` decides whether the content is new.
    """
    base = validate_base_url(base_url)
    if not staged_file or "'" in staged_file or "$" in staged_file:
        raise DagError("staged_file must be a plain absolute path")
    if not staged_file.startswith("/"):
        raise DagError("staged_file must be absolute so the task has no working-directory dependency")
    return {
        "schema": SCHEMA,
        "dag_id": FEED_DAG_ID,
        "schedule": schedule,
        "start_date": "2026-12-01",
        "catchup": False,
        "max_active_runs": 1,
        "default_retries": retries,
        "tasks": [
            {
                "id": "submit",
                "type": "shell",
                "command": _curl(f"{base}{FEED_INGEST_PATH}", timeout=timeout,
                                 body=f"--data-binary @{staged_file}"),
                "retries": retries,
                "timeout": timeout,
            }
        ],
    }


def shadow_dag(base_url: str, *, schedule: str = "* * * * *", retries: int = 2,
               timeout: int = 60) -> dict:
    """Ask uCore what maintenance it owes today, without running any of it.

    Shadow mode only: the endpoint projects due jobs and writes a comparison
    receipt. It cannot admit work, which is why this DAG may run beside the live
    scheduler for the seven-cycle observation window before any cutover.
    """
    base = validate_base_url(base_url)
    return {
        "schema": SCHEMA,
        "dag_id": SHADOW_DAG_ID,
        "schedule": schedule,
        "start_date": "2026-12-01",
        "catchup": False,
        "max_active_runs": 1,
        "default_retries": retries,
        "tasks": [
            {
                "id": "project",
                "type": "shell",
                "command": _curl(f"{base}{SHADOW_PATH}", timeout=timeout),
                "retries": retries,
                "timeout": timeout,
            }
        ],
    }


def validate_dag(dag: dict) -> dict:
    """Refuse a DAG that could grant itself authority or accept untrusted input."""
    if not isinstance(dag, dict):
        raise DagError("a DAG must be an object")
    dag_id = str(dag.get("dag_id", ""))
    if not dag_id.startswith("ucore_"):
        raise DagError("uCore DAGs are prefixed ucore_ so an owner is obvious in the console")
    if dag.get("max_active_runs") != 1:
        raise DagError("max_active_runs must be 1: overlapping wakeups would race for the same occurrence")
    if dag.get("catchup") is not False:
        raise DagError("catchup must be false; backfill is a deliberate operator action")
    tasks = dag.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise DagError("a DAG needs at least one task")
    for task in tasks:
        command = str(task.get("command", ""))
        if not command.startswith("curl -fsS --max-time "):
            raise DagError("tasks must be a fixed curl call with a bounded --max-time")
        for fragment in FORBIDDEN_COMMAND_FRAGMENTS:
            if fragment in command:
                raise DagError(f"command may not contain {fragment!r}")
        retries = task.get("retries", 0)
        if not isinstance(retries, int) or not 0 <= retries <= MAX_RETRIES:
            raise DagError(f"retries must be 0..{MAX_RETRIES}")
        timeout = task.get("timeout", 0)
        if not isinstance(timeout, int) or not MIN_TIMEOUT <= timeout <= MAX_TIMEOUT:
            raise DagError(f"timeout must be {MIN_TIMEOUT}..{MAX_TIMEOUT} seconds")
        for token in command.split():
            if token.startswith(("http://", "https://")):
                validate_base_url(token)
    return dag


def as_yaml(dag: dict) -> str:
    """Render a validated DAG for Cronova's ``-dags`` directory.

    Cronova unmarshals DAG files strictly: an unknown field is a parse error and the
    DAG silently does not load, so uCore-only metadata (``schema``) is dropped here
    rather than shipped and discovered in a log line.
    """
    import yaml

    validated = validate_dag(dag)
    rendered = {
        key: value for key, value in validated.items() if key in CRONOVA_DAG_FIELDS
    }
    rendered["tasks"] = [
        {key: value for key, value in task.items() if key in CRONOVA_TASK_FIELDS}
        for task in validated["tasks"]
    ]
    return yaml.safe_dump(rendered, sort_keys=False, default_flow_style=False)

