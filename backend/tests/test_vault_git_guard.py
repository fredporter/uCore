"""Vault git guard: install hooks and catch mode, non-text files, secrets, remotes."""
from __future__ import annotations

import subprocess

from scripts import vault_git_guard as guard


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout


def make_vault(tmp_path):
    repo = tmp_path / "vault"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    (repo / "note.md").write_text("# Note\n\nText only.\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@x", "commit", "-q", "-m", "init")
    repo.chmod(0o700)
    return repo


def test_install_writes_hooks_and_merges_gitignore(tmp_path):
    repo = make_vault(tmp_path)
    (repo / ".gitignore").write_text(".DS_Store\n", encoding="utf-8")

    result = guard.install(repo)

    assert result["gitignore_added"] > 0
    text = (repo / ".gitignore").read_text(encoding="utf-8")
    assert ".DS_Store" in text and "*.tomb" in text
    assert (repo / ".git" / "hooks" / "pre-commit").stat().st_mode & 0o100
    assert (repo / ".git" / "hooks" / "pre-push").stat().st_mode & 0o100


def test_check_is_clean_for_a_text_only_private_vault(tmp_path):
    repo = make_vault(tmp_path)
    guard.install(repo)

    report = guard.check(repo)

    assert report["problems"] == []
    assert report["mode"] == "0o700"
    assert report["tracked_files"] == 1


def test_check_flags_a_loose_mode(tmp_path):
    repo = make_vault(tmp_path)
    guard.install(repo)
    repo.chmod(0o755)

    problems = guard.check(repo)["problems"]

    assert any(item["check"] == "mode" for item in problems)


def test_check_flags_a_tracked_binary(tmp_path):
    repo = make_vault(tmp_path)
    guard.install(repo)
    binary = repo / "report.pdf"
    binary.write_bytes(b"%PDF-1.4 binary-ish")
    git(repo, "add", "-f", "report.pdf")

    problems = guard.check(repo)["problems"]

    assert any(item["check"] == "non-text tracked file" and item["file"] == "report.pdf" for item in problems)


def test_check_flags_a_secret_pattern(tmp_path):
    repo = make_vault(tmp_path)
    guard.install(repo)
    (repo / "leak.md").write_text("token: ghp_" + "a" * 30 + "\n", encoding="utf-8")
    git(repo, "add", "leak.md")

    problems = guard.check(repo)["problems"]

    assert any(item["check"] == "secret pattern" and item["file"] == "leak.md" for item in problems)


def test_check_flags_an_unlisted_remote(tmp_path):
    repo = make_vault(tmp_path)
    guard.install(repo)
    git(repo, "remote", "add", "origin", "https://github.com/someone/elsewhere.git")

    problems = guard.check(repo)["problems"]

    assert any(item["check"] == "remote not allowlisted" for item in problems)
