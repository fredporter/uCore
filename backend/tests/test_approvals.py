"""Approvals ledger: cards reconciled against git reality (read-only)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from app.api.approvals import register_approvals_routes
from app.services.round_state import list_approval_items


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=t@example.com",
         "-c", "user.name=Test", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def commit_file(repo: Path, name: str, body: str, message: str) -> str:
    (repo / name).write_text(body, encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def build_round(tmp_path: Path, *, land: str = "all") -> tuple[Path, Path]:
    """Repo on main, a card worktree with two commits, and a fake board."""
    home = tmp_path / "home"
    repo = tmp_path / "Code" / "uCore"
    repo.mkdir(parents=True)
    git(repo, "init", "-b", "main")
    commit_file(repo, "README.md", "base\n", "base")

    worktree = home / ".cline" / "worktrees" / "t1" / "uCore"
    worktree.parent.mkdir(parents=True)
    git(repo, "worktree", "add", "-b", "sprint/t1", str(worktree))

    first = commit_file(worktree, "a.txt", "one\n", "first")
    second = commit_file(worktree, "b.txt", "two\n", "second")

    if land in {"all", "first"}:
        git(repo, "cherry-pick", first)
        # A real replay keeps the patch but not the object identity.
        git(repo, "commit", "--amend", "-m", "first (replayed)")
    if land == "all":
        git(repo, "cherry-pick", second)
        git(repo, "commit", "--amend", "-m", "second (replayed)")

    board_dir = home / ".cline" / "kanban" / "workspaces" / "ucore"
    board_dir.mkdir(parents=True)
    (home / ".cline" / "kanban" / "workspaces" / "index.json").write_text(
        json.dumps({"entries": {"ucore": {"repoPath": str(repo)}}}), encoding="utf-8"
    )
    (board_dir / "board.json").write_text(
        json.dumps({
            "columns": [
                {"id": "review", "cards": [{"id": "t1", "title": "Round one",
                                            "updatedAt": 1_000, "baseRef": "main"}]},
                {"id": "in_progress", "cards": []},
                {"id": "backlog", "cards": []},
                {"id": "trash", "cards": []},
            ]
        }),
        encoding="utf-8",
    )
    return home, repo


def test_landed_round_in_review_is_flagged(tmp_path: Path) -> None:
    home, _repo = build_round(tmp_path, land="all")
    payload = list_approval_items(home=home, workspace=tmp_path)
    item = payload["items"][0]
    assert item["state"] == "landed"
    assert item["applied"] == 2 and item["pending"] == 0
    assert "landed_while_in_review" in {flag["code"] for flag in item["flags"]}


def test_partial_replay_reports_pending(tmp_path: Path) -> None:
    home, _repo = build_round(tmp_path, land="first")
    item = list_approval_items(home=home, workspace=tmp_path)["items"][0]
    assert item["state"] == "partial"
    assert item["applied"] == 1 and item["pending"] == 1
    assert "landed_while_in_review" not in {flag["code"] for flag in item["flags"]}


def test_foreign_paths_are_reported(tmp_path: Path) -> None:
    home, _repo = build_round(tmp_path, land="first")
    worktree = home / ".cline" / "worktrees" / "t1" / "uCore"
    (worktree / "foreign.txt").write_text("not mine\n", encoding="utf-8")
    item = list_approval_items(home=home, workspace=tmp_path)["items"][0]
    assert item["foreign_paths"] == ["foreign.txt"]
    assert "foreign_paths" in {flag["code"] for flag in item["flags"]}


def test_missing_worktree_is_reported(tmp_path: Path) -> None:
    home, repo = build_round(tmp_path, land="none")
    worktree = home / ".cline" / "worktrees" / "t1" / "uCore"
    git(repo, "worktree", "remove", "--force", str(worktree))
    item = list_approval_items(home=home, workspace=tmp_path)["items"][0]
    assert item["state"] == "no_worktree"
    assert "no_worktree" in {flag["code"] for flag in item["flags"]}


def test_backlog_is_excluded_unless_requested(tmp_path: Path) -> None:
    home, _repo = build_round(tmp_path, land="none")
    board_path = home / ".cline" / "kanban" / "workspaces" / "ucore" / "board.json"
    board = json.loads(board_path.read_text())
    card = board["columns"][0].pop("cards")[0]
    board["columns"][2]["cards"] = [card]  # backlog
    board_path.write_text(json.dumps(board), encoding="utf-8")

    assert list_approval_items(home=home, workspace=tmp_path)["count"] == 0
    asked = list_approval_items(home=home, workspace=tmp_path, columns=("backlog",))
    assert asked["count"] == 1


def test_route_is_registered() -> None:
    from aiohttp import web

    app = web.Application()
    register_approvals_routes(app)
    paths = {route.resource.canonical for route in app.router.routes()}
    assert "/api/approvals" in paths
