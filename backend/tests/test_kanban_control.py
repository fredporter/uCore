"""Kanban lifecycle control stays bounded to the local supervisor contract."""
from __future__ import annotations

import json

from app.services import kanban_control


class _Response:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self):
        return json.dumps({"result": {"data": {"board": {"columns": []}}}}).encode()


def test_board_running_requires_state_api_board(monkeypatch):
    monkeypatch.setattr(kanban_control, "urlopen", lambda *_args, **_kwargs: _Response())

    assert kanban_control.board_running()


def test_status_reports_launchd_and_export(monkeypatch, tmp_path):
    export = tmp_path / "kanban.json"
    export.write_text("{}")
    monkeypatch.setattr(kanban_control, "EXPORT", export)
    monkeypatch.setattr(kanban_control, "board_running", lambda: True)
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
    monkeypatch.setattr(kanban_control, "board_running", Mock(side_effect=[False, True]))
    monkeypatch.setattr(kanban_control, "status", lambda: {"running": True})
    run = Mock()
    monkeypatch.setattr(kanban_control.subprocess, "run", run)

    assert kanban_control.ensure()["success"]
    assert run.call_args.args[0] == [
        "/bin/launchctl", "kickstart", f"gui/{kanban_control.os.getuid()}/{kanban_control.LABEL}",
    ]
