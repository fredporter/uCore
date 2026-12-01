"""The two uCore-owned Cronova DAGs: fixed commands, loopback targets, bounded retries."""
from __future__ import annotations

import pytest
import yaml

from app.services import cronova_dags as dags

BASE = "http://127.0.0.1:8484"


def test_timing_wakeup_calls_the_reviewed_entry_point():
    dag = dags.timing_wakeup_dag(BASE)

    assert dag["dag_id"] == dags.TIMING_DAG_ID
    assert dag["max_active_runs"] == 1
    assert dag["catchup"] is False
    task = dag["tasks"][0]
    assert task["command"].startswith("curl -fsS --max-time ")
    assert dags.TICK_PATH in task["command"]
    assert BASE in task["command"]


def test_timing_wakeup_carries_no_schedule_data():
    """uFlow reloads its own registration, so a stale DAG cannot reintroduce a schedule."""
    dag = dags.timing_wakeup_dag(BASE)

    assert "2026" not in dag["tasks"][0]["command"]
    assert "$" not in dag["tasks"][0]["command"]


def test_feed_poll_submits_a_staged_file():
    dag = dags.feed_poll_dag(BASE, staged_file="/tmp/staged/observation.json")

    assert dag["dag_id"] == dags.FEED_DAG_ID
    assert "--data-binary @/tmp/staged/observation.json" in dag["tasks"][0]["command"]
    assert dags.FEED_INGEST_PATH in dag["tasks"][0]["command"]


def test_feed_poll_refuses_a_relative_path():
    with pytest.raises(dags.DagError):
        dags.feed_poll_dag(BASE, staged_file="observation.json")


def test_feed_poll_refuses_interpolation_and_quotes():
    with pytest.raises(dags.DagError):
        dags.feed_poll_dag(BASE, staged_file="/tmp/$HOME/observation.json")
    with pytest.raises(dags.DagError):
        dags.feed_poll_dag(BASE, staged_file="/tmp/it's.json")


def test_a_public_base_url_is_refused():
    with pytest.raises(Exception):
        dags.timing_wakeup_dag("http://192.168.0.10:8484")


def test_validate_rejects_an_unowned_dag_id():
    dag = dags.timing_wakeup_dag(BASE)
    dag["dag_id"] = "someone_elses_job"

    with pytest.raises(dags.DagError):
        dags.validate_dag(dag)


def test_validate_rejects_overlapping_runs_and_catchup():
    dag = dags.timing_wakeup_dag(BASE)
    dag["max_active_runs"] = 3
    with pytest.raises(dags.DagError):
        dags.validate_dag(dag)

    dag = dags.timing_wakeup_dag(BASE)
    dag["catchup"] = True
    with pytest.raises(dags.DagError):
        dags.validate_dag(dag)


def test_validate_rejects_shell_interpolation_and_destructive_commands():
    dag = dags.timing_wakeup_dag(BASE)
    dag["tasks"][0]["command"] = "curl -fsS --max-time 30 $(cat /tmp/x)"
    with pytest.raises(dags.DagError):
        dags.validate_dag(dag)

    dag = dags.timing_wakeup_dag(BASE)
    dag["tasks"][0]["command"] = "curl -fsS --max-time 30 http://127.0.0.1:8484/x && rm -rf /tmp/y"
    with pytest.raises(dags.DagError):
        dags.validate_dag(dag)


def test_validate_bounds_retries_and_timeouts():
    dag = dags.timing_wakeup_dag(BASE)
    dag["tasks"][0]["retries"] = 9
    with pytest.raises(dags.DagError):
        dags.validate_dag(dag)

    dag = dags.timing_wakeup_dag(BASE)
    dag["tasks"][0]["timeout"] = 3
    with pytest.raises(dags.DagError):
        dags.validate_dag(dag)


def test_validate_rejects_a_non_loopback_target():
    dag = dags.timing_wakeup_dag(BASE)
    dag["tasks"][0]["command"] = "curl -fsS --max-time 30 http://example.com:8484/api/host/schedules/tick"
    with pytest.raises(Exception):
        dags.validate_dag(dag)


def test_shadow_dag_projects_without_admitting():
    dag = dags.shadow_dag(BASE)

    assert dag["dag_id"] == dags.SHADOW_DAG_ID
    assert dags.SHADOW_PATH in dag["tasks"][0]["command"]
    assert dags.validate_dag(dag)["max_active_runs"] == 1


def test_shadow_dag_cannot_trigger_a_job():
    """Shadow mode is read-only, so its command must target the projection path."""
    command = dags.shadow_dag(BASE)["tasks"][0]["command"]

    assert "/shadow" in command
    assert "/run" not in command
    assert "tick" not in command


def test_every_dag_carries_its_schedule():
    """A DAG without a schedule silently never fires: the builders must emit it."""
    cases = {
        "timing": (dags.timing_wakeup_dag(BASE), "* * * * *"),
        "feed": (dags.feed_poll_dag(BASE, staged_file="/tmp/s.json"), "*/15 * * * *"),
        "shadow": (dags.shadow_dag(BASE), "* * * * *"),
    }
    for name, (dag, expected) in cases.items():
        assert dag["schedule"] == expected, name
        assert "schedule" in dags.CRONOVA_DAG_FIELDS, name
        assert yaml.safe_load(dags.as_yaml(dag))["schedule"] == expected, name


def test_schedule_is_configurable():
    assert dags.shadow_dag(BASE, schedule="*/5 * * * *")["schedule"] == "*/5 * * * *"


def test_yaml_round_trip_stays_valid():
    for dag in (dags.timing_wakeup_dag(BASE), dags.feed_poll_dag(BASE, staged_file="/tmp/s.json")):
        text = dags.as_yaml(dag)
        loaded = yaml.safe_load(text)
        assert dags.validate_dag(loaded)["dag_id"] == dag["dag_id"]


def test_yaml_drops_metadata_cronova_cannot_parse():
    """Cronova unmarshals strictly: a stray key silently stops the DAG loading."""
    rendered = yaml.safe_load(dags.as_yaml(dags.timing_wakeup_dag(BASE)))

    assert "schema" not in rendered
    assert set(rendered) <= dags.CRONOVA_DAG_FIELDS
    assert set(rendered["tasks"][0]) <= dags.CRONOVA_TASK_FIELDS
