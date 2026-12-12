"""Kanban lifecycle control stays bounded to the local launcher contract."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.services import kanban_control


@pytest.fixture(autouse=True)
def isolated_udos_home(monkeypatch, tmp_path):
    monkeypatch.setattr(kanban_control, "settings", SimpleNamespace(udos_home=tmp_path, udos_root=tmp_path))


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


def test_status_reports_board_and_export(monkeypatch, tmp_path):
    export = tmp_path / "kanban.json"
    export.write_text("{}")
    monkeypatch.setattr(kanban_control, "EXPORT", export)
    monkeypatch.setattr(kanban_control, "runtime_running", lambda: True)
    monkeypatch.setattr(kanban_control, "engineering_running", lambda: False)

    result = kanban_control.status()

    assert result["running"] is True
    assert result["url"] == "http://127.0.0.1:3484/ucore"
    assert result["boards"] == {
        "ucore": "http://127.0.0.1:3484/ucore",
        "ucode": "http://127.0.0.1:3484/ucode",
    }
    assert result["export_age_seconds"] >= 0


def test_ensure_reuses_healthy_instance_without_subprocess(monkeypatch):
    from unittest.mock import Mock

    run = Mock()
    monkeypatch.setattr(kanban_control.subprocess, "run", run)
    monkeypatch.setattr(kanban_control, "status", lambda: {"running": True, "url": kanban_control.BOARD_URL})

    result = kanban_control.ensure()

    assert result["success"] is True
    assert result["started"] is False
    run.assert_not_called()


def test_ensure_reports_unknown_health_without_starting(monkeypatch):
    from unittest.mock import Mock

    run = Mock()
    monkeypatch.setattr(kanban_control.subprocess, "run", run)
    monkeypatch.setattr(kanban_control, "status", lambda: {"running": None, "url": kanban_control.BOARD_URL})

    result = kanban_control.ensure()

    assert result["success"] is False
    assert "no second board was started" in result["message"]
    run.assert_not_called()


def test_ensure_starts_via_launcher_when_stopped(monkeypatch, tmp_path):
    from unittest.mock import Mock

    script = tmp_path / "dev_kanban.py"
    script.write_text("# fixture")
    monkeypatch.setattr(kanban_control, "SCRIPT", script)
    monkeypatch.setattr(kanban_control, "REPO", tmp_path)
    monkeypatch.setattr(kanban_control, "status", Mock(side_effect=[
        {"running": False, "url": kanban_control.BOARD_URL},
        {"running": True, "url": kanban_control.BOARD_URL},
    ]))
    run = Mock(return_value=SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(kanban_control.subprocess, "run", run)

    result = kanban_control.ensure(timeout=1)

    assert result["success"] is True
    assert result["started"] is True
    argv = run.call_args.args[0]
    assert argv[1:] == [str(script), "--ensure"]


def test_ensure_surfaces_launcher_failure(monkeypatch, tmp_path):
    script = tmp_path / "dev_kanban.py"
    script.write_text("# fixture")
    monkeypatch.setattr(kanban_control, "SCRIPT", script)
    monkeypatch.setattr(kanban_control, "REPO", tmp_path)
    monkeypatch.setattr(kanban_control, "status", lambda: {"running": False, "url": kanban_control.BOARD_URL})
    monkeypatch.setattr(
        kanban_control.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="", stderr="Port 3484 is held by another process."),
    )

    result = kanban_control.ensure(timeout=1)

    assert result["success"] is False
    assert result["exit_code"] == 1
    assert "Port 3484 is held" in result["message"]


def test_safari_top_does_not_restart_when_runtime_status_is_unknown(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(kanban_control.sys, "platform", "darwin")
    monkeypatch.setattr(kanban_control, "runtime_running", lambda **_kwargs: None)
    ensure = Mock()
    monkeypatch.setattr(kanban_control, "ensure", ensure)
    launch = Mock()
    monkeypatch.setattr(kanban_control.subprocess, "run", launch)

    result = kanban_control.open_in_safari("ucode")

    assert result["success"] is True
    assert result["running"] is None
    ensure.assert_not_called()
    assert launch.call_args.args[0] == ["/usr/bin/open", "-a", "Safari", "http://127.0.0.1:3484/ucode"]


def test_safari_top_rejects_unknown_board(monkeypatch):
    monkeypatch.setattr(kanban_control.sys, "platform", "darwin")
    result = kanban_control.open_in_safari("../etc/passwd")
    assert result["success"] is False
