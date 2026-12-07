from __future__ import annotations

import asyncio
import logging
import os

import app.menu.api_helpers as api_helpers
import app.menu.lockfile as lockfile


def test_reused_pid_is_treated_as_stale(monkeypatch, tmp_path) -> None:
    lock_path = tmp_path / "menu.lock"
    lock_path.write_text("1234", encoding="utf-8")
    monkeypatch.setattr(lockfile, "LOCKFILE_PATH", lock_path)
    monkeypatch.setattr(lockfile, "_get_boot_time", lambda: 0)
    monkeypatch.setattr(lockfile, "_is_pid_alive", lambda _pid: True)
    monkeypatch.setattr(
        lockfile,
        "_get_process_command",
        lambda _pid: "/usr/bin/python3 -m unrelated_service",
    )

    assert lockfile._is_lock_stale() is True


def test_live_menu_pid_remains_locked(monkeypatch, tmp_path) -> None:
    lock_path = tmp_path / "menu.lock"
    lock_path.write_text("1234", encoding="utf-8")
    monkeypatch.setattr(lockfile, "LOCKFILE_PATH", lock_path)
    monkeypatch.setattr(lockfile, "_get_boot_time", lambda: 0)
    monkeypatch.setattr(lockfile, "_is_pid_alive", lambda _pid: True)
    monkeypatch.setattr(
        lockfile,
        "_get_process_command",
        lambda _pid: "/repo/.venv/bin/python -m app.menu.unified_menu_simple",
    )

    assert lockfile._is_lock_stale() is False


def test_acquire_lock_replaces_unrelated_reused_pid(monkeypatch, tmp_path) -> None:
    lock_path = tmp_path / "menu.lock"
    lock_path.write_text("1234", encoding="utf-8")
    monkeypatch.setattr(lockfile, "LOCKFILE_PATH", lock_path)
    monkeypatch.setattr(lockfile, "_get_boot_time", lambda: 0)
    monkeypatch.setattr(lockfile, "_is_pid_alive", lambda _pid: True)
    monkeypatch.setattr(
        lockfile,
        "_get_process_command",
        lambda _pid: "/usr/bin/python3 -m unrelated_service",
    )

    assert lockfile.acquire_lock() is True
    assert lock_path.read_text(encoding="utf-8") == str(os.getpid())


class _FailingSession:
    def __init__(self, *args, **kwargs) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        pass

    def get(self, *args, **kwargs):
        raise RuntimeError("backend unavailable")

    def post(self, *args, **kwargs):
        raise RuntimeError("backend unavailable")


def test_api_request_error_is_logged_without_format_failure(monkeypatch, caplog) -> None:
    monkeypatch.setattr(api_helpers, "ClientSession", _FailingSession)

    with caplog.at_level(logging.ERROR, logger="ucore.menu.api_helpers"):
        assert asyncio.run(api_helpers.api_get("/api/health")) is None

    assert "API request error: /api/health - backend unavailable" in caplog.messages


def test_api_post_error_is_logged_without_format_failure(monkeypatch, caplog) -> None:
    monkeypatch.setattr(api_helpers, "ClientSession", _FailingSession)

    with caplog.at_level(logging.ERROR, logger="ucore.menu.api_helpers"):
        assert asyncio.run(api_helpers.api_post("/api/maintenance/start")) is None

    assert (
        "API POST error: /api/maintenance/start - backend unavailable"
        in caplog.messages
    )
