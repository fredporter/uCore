"""dev_kanban launcher contract: start/attach, export, and failure wording."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dev_kanban  # noqa: E402


class _Response:
    status = 200

    def __init__(self, body: bytes):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self):
        return self._body


def _boards_fixture(tmp_path: Path, monkeypatch):
    workspace = tmp_path / "uCore"
    workspace.mkdir()
    boards_root = tmp_path / "boards"
    (boards_root / "ucore").mkdir(parents=True)
    (boards_root / "ucode").mkdir(parents=True)
    (boards_root / "other").mkdir(parents=True)
    (boards_root / "index.json").write_text(json.dumps({"entries": {
        "ucore": {"repoPath": str(workspace)},
        "ucode": {"repoPath": str(workspace)},
        "other": {"repoPath": str(tmp_path / "elsewhere")},
    }}))
    for name in ("ucore", "ucode"):
        (boards_root / name / "board.json").write_text(json.dumps({"columns": [{"id": "todo", "cards": [{"id": f"{name}-1"}]}]}))
    (boards_root / "other" / "board.json").write_text(json.dumps({"columns": []}))
    export = tmp_path / "kanban.json"
    monkeypatch.setattr(dev_kanban, "WORKSPACE", workspace)
    monkeypatch.setattr(dev_kanban, "BOARDS", boards_root)
    monkeypatch.setattr(dev_kanban, "EXPORT", export)
    return export


def test_export_writes_only_workspace_boards(tmp_path, monkeypatch):
    export = _boards_fixture(tmp_path, monkeypatch)
    dev_kanban.export_boards()
    data = json.loads(export.read_text())
    assert set(data["boards"]) == {"ucore", "ucode"}
    assert data["boards"]["ucore"]["repository"] == "."
    # Idempotent: a second export leaves the file untouched.
    before = export.read_text()
    dev_kanban.export_boards()
    assert export.read_text() == before


def test_ensure_attaches_to_healthy_board_without_starting(tmp_path, monkeypatch):
    export = _boards_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(dev_kanban, "runtime_running", lambda timeout=3.0: True)

    def _boom():
        raise AssertionError("must not start a second board")

    monkeypatch.setattr(dev_kanban, "_start_board", _boom)
    result = dev_kanban.ensure_board(timeout=1)
    assert result["running"] is True
    assert result["started"] is False
    assert export.is_file()


def test_ensure_unknown_health_starts_nothing(tmp_path, monkeypatch):
    _boards_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(dev_kanban, "runtime_running", lambda timeout=3.0: None)

    def _boom():
        raise AssertionError("must not start a second board")

    monkeypatch.setattr(dev_kanban, "_start_board", _boom)
    with pytest.raises(dev_kanban.KanbanUnavailable, match="no second board was started"):
        dev_kanban.ensure_board(timeout=1)


def test_ensure_missing_cli_is_actionable(tmp_path, monkeypatch):
    _boards_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(dev_kanban, "runtime_running", lambda timeout=3.0: False)

    def _missing(name):
        raise RuntimeError(f"No compatible {name} installation found.")

    monkeypatch.setattr(dev_kanban, "tool_command", _missing)
    with pytest.raises(dev_kanban.KanbanUnavailable, match="CLI is unavailable"):
        dev_kanban.ensure_board(timeout=1)


def test_ensure_port_occupied_surfaces_startup_exit(tmp_path, monkeypatch):
    _boards_fixture(tmp_path, monkeypatch)
    answers = iter([False, False])
    monkeypatch.setattr(dev_kanban, "runtime_running", lambda timeout=3.0: next(answers))
    fake = SimpleNamespace(returncode=3, poll=lambda: 3)
    monkeypatch.setattr(dev_kanban, "_start_board", lambda: fake)
    with pytest.raises(dev_kanban.KanbanUnavailable, match=r"Port 3484 may be held"):
        dev_kanban.ensure_board(timeout=5)


def test_runtime_probe_uses_passcode_status(monkeypatch):
    seen: dict[str, str] = {}

    def fetch(url, *, timeout):
        seen["url"] = url
        return _Response(b'{"required": false, "authenticated": true}')

    monkeypatch.setattr(dev_kanban, "urlopen", fetch)
    assert dev_kanban.runtime_running() is True
    assert seen["url"].endswith("/api/passcode/status")
