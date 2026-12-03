"""Kanban lifecycle control stays bounded to the local supervisor contract."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.services import kanban_control


@pytest.fixture(autouse=True)
def isolated_udos_home(monkeypatch, tmp_path):
    monkeypatch.setattr(kanban_control, "settings", SimpleNamespace(udos_home=tmp_path))


class _Response:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self):
        return json.dumps({"required": False, "authenticated": True}).encode()


def test_runtime_running_uses_lightweight_status_endpoint(monkeypatch):
    def fetch(url, *, timeout):
        assert url.endswith("/api/passcode/status")
        return _Response()

    monkeypatch.setattr(kanban_control, "urlopen", fetch)
    assert kanban_control.runtime_running() is True


def test_runtime_timeout_has_unknown_status(monkeypatch):
    def fetch(*_args, **_kwargs):
        raise TimeoutError

    monkeypatch.setattr(kanban_control, "urlopen", fetch)
    assert kanban_control.runtime_running() is None


def test_status_reports_launchd_and_export(monkeypatch, tmp_path):
    export = tmp_path / "kanban.json"
    export.write_text("{}")
    monkeypatch.setattr(kanban_control, "EXPORT", export)
    monkeypatch.setattr(kanban_control, "runtime_running", lambda: True)
    monkeypatch.setattr(
        kanban_control,
        "launchd_status",
        lambda: {"installed": True, "loaded": True, "label": kanban_control.LABEL},
    )

    result = kanban_control.status()

    assert result["running"] is True
    assert result["launchd"]["loaded"] is True
    assert result["export_age_seconds"] >= 0


def test_ensure_returns_supervisor_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(kanban_control.sys, "platform", "linux")
    script = tmp_path / "kanban_supervisor.py"
    script.write_text("# fixture")
    monkeypatch.setattr(kanban_control, "SCRIPT", script)
    monkeypatch.setattr(kanban_control, "REPO", tmp_path)
    monkeypatch.setattr(
        kanban_control.subprocess,
        "run",
        lambda *_args, **_kwargs: type("Result", (), {"returncode": 1})(),
    )
    monkeypatch.setattr(
        kanban_control,
        "status",
        lambda: {"running": False, "url": kanban_control.BOARD_URL},
    )

    result = kanban_control.ensure(timeout=1)

    assert result["success"] is False
    assert result["exit_code"] == 1


def test_macos_ensure_starts_the_launch_agent(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(kanban_control.sys, "platform", "darwin")
    monkeypatch.setattr(kanban_control, "runtime_running", Mock(side_effect=[False, True]))
    monkeypatch.setattr(kanban_control, "status", lambda: {"running": True})
    run = Mock()
    monkeypatch.setattr(kanban_control.subprocess, "run", run)

    assert kanban_control.ensure()["success"]
    assert run.call_args.args[0] == [
        "/bin/launchctl", "kickstart", f"gui/{kanban_control.os.getuid()}/{kanban_control.LABEL}",
    ]


def test_safari_handoff_does_not_restart_when_runtime_status_is_unknown(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(kanban_control.sys, "platform", "darwin")
    monkeypatch.setattr(kanban_control, "runtime_running", lambda **_kwargs: None)
    ensure = Mock()
    monkeypatch.setattr(kanban_control, "ensure", ensure)
    launch = Mock()
    monkeypatch.setattr(kanban_control.subprocess, "run", launch)

    result = kanban_control.open_in_safari()

    assert result["success"] is True
    assert result["running"] is None
    ensure.assert_not_called()
    assert launch.call_args.args[0] == ["/usr/bin/open", "-a", "Safari", kanban_control.BOARD_URL]


def test_paused_kanban_refuses_start_and_open(monkeypatch, tmp_path):
    from unittest.mock import Mock

    (tmp_path / "runtime").mkdir()
    (tmp_path / "runtime" / "kanban-paused").touch()
    monkeypatch.setattr(kanban_control, "status", lambda: {"running": False, "paused": True})
    run = Mock()
    monkeypatch.setattr(kanban_control.subprocess, "run", run)

    assert not kanban_control.ensure()["success"]
    assert not kanban_control.open_in_safari()["success"]
    run.assert_not_called()
