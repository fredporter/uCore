"""Preview registry: dist selection, idempotency, and safe stop."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import preview_registry as reg


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(reg.settings, "udos_home", tmp_path)
    return tmp_path


def test_pick_dist_prefers_the_worktree_build(tmp_path: Path) -> None:
    worktree = tmp_path / "wt"
    (worktree / "frontend-vue/dist").mkdir(parents=True)
    (worktree / "frontend-vue/dist/index.html").write_text("wt")
    repo = tmp_path / "repo"
    (repo / "frontend-vue/dist").mkdir(parents=True)
    (repo / "frontend-vue/dist/index.html").write_text("shared")
    dist, strategy = reg.pick_dist(worktree, repo)
    assert strategy == "worktree-build"
    assert dist == worktree / "frontend-vue/dist"


def test_pick_dist_falls_back_to_the_shared_build(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "frontend-vue/dist").mkdir(parents=True)
    (repo / "frontend-vue/dist/index.html").write_text("shared")
    dist, strategy = reg.pick_dist(None, repo)
    assert strategy == "shared-build"
    assert dist == repo / "frontend-vue/dist"


def test_invalid_card_id_is_refused(home) -> None:
    with pytest.raises(reg.PreviewError):
        reg.start_preview("../escape", Path("/tmp"), None)


class FakeProcess:
    def __init__(self, pid: int) -> None:
        self.pid = pid


def fake_runtime(monkeypatch, tmp_path, pids):
    sequence = iter(pids)
    monkeypatch.setattr(reg, "_spawn", lambda *a, **k: FakeProcess(next(sequence)))
    monkeypatch.setattr(reg, "_wait_http", lambda *a, **k: True)
    monkeypatch.setattr(reg, "_alive", lambda pid: True)
    monkeypatch.setattr(reg, "_port_free", lambda port: True)
    monkeypatch.setattr(
        reg, "pick_dist", lambda worktree, repo: (tmp_path / "dist", "shared-build")
    )
    monkeypatch.setattr(reg, "preview_script", lambda: Path("/x/preview_server.py"))


def test_start_is_idempotent_and_registers(home, monkeypatch, tmp_path) -> None:
    fake_runtime(monkeypatch, tmp_path, [1001, 1002])
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)

    first = reg.start_preview("t1", repo, None)
    second = reg.start_preview("t1", repo, None)

    assert first["url"] == second["url"]
    data = json.loads(reg.registry_path().read_text())
    assert data["items"]["t1"]["preview_pid"] == 1002
    assert data["items"]["t1"]["backend_pid"] == 1001


def test_stop_leaves_processes_it_does_not_own(home, monkeypatch, tmp_path) -> None:
    fake_runtime(monkeypatch, tmp_path, [2001, 2002])
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    reg.start_preview("t2", repo, None)

    kills: list[tuple[int, int]] = []
    monkeypatch.setattr(reg, "_owns", lambda pid, needle: False)
    monkeypatch.setattr(reg.os, "kill", lambda pid, sig: kills.append((pid, sig)))

    assert reg.stop_preview("t2")["status"] == "stopped"
    assert kills == []
    assert "t2" not in json.loads(reg.registry_path().read_text())["items"]


def test_list_previews_reports_liveness(home, monkeypatch, tmp_path) -> None:
    fake_runtime(monkeypatch, tmp_path, [3001, 3002])
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    reg.start_preview("t3", repo, None)
    listing = reg.list_previews()
    assert listing["count"] == 1
    assert listing["items"]["t3"]["status"] == "running"
