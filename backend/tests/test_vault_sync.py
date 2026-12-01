"""Vault markers: a sync commit that says when, and an audit that notices when it doesn't."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("vault_sync", SCRIPTS / "vault_sync.py")
vault_sync = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(vault_sync)


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "vault"
    repo.mkdir()
    for args in (
        ["init", "-q"],
        ["config", "user.email", "t@example.com"],
        ["config", "user.name", "Test"],
    ):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return repo


def commit(repo: Path, subject: str, body: str = "") -> None:
    # A unique filename per commit, or the second commit has nothing staged.
    name = f"note-{abs(hash(subject + str(len(list(repo.glob('*.md'))))))}.md"
    (repo / name).write_text(f"{subject}\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    args = ["git", "-C", str(repo), "commit", "-q", "-m", subject]
    if body:
        args += ["-m", body]
    subprocess.run(args, check=True, capture_output=True)


def test_the_marker_names_when_and_what(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "capture.md").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    when = datetime(2026, 12, 1, 14, 33, 7, tzinfo=UTC)

    message, sync_id = vault_sync.marker(repo, when)

    assert message.startswith("vault sync 2026-12-01T14:33:07Z (+1 file)")
    assert "Sync-Id: 20261201T143307Z-" in message
    assert "capture.md" in message
    assert sync_id.startswith("20261201T143307Z-")


def test_the_marker_is_deterministic_for_the_same_inputs(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "capture.md").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    when = datetime(2026, 12, 1, 14, 33, 7, tzinfo=UTC)

    first = vault_sync.marker(repo, when)
    second = vault_sync.marker(repo, when)

    assert first == second


def test_pluralisation_does_not_lie(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "one.md").write_text("1\n", encoding="utf-8")
    (repo / "two.md").write_text("2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)

    message, _ = vault_sync.marker(repo, datetime(2026, 12, 1, tzinfo=UTC))

    assert "(+2 files)" in message


def test_the_audit_flags_duplicate_markers(tmp_path):
    repo = make_repo(tmp_path)
    for _ in range(3):
        commit(repo, "Auto-sync Wed Apr 22 21:39:02 AEST 2026")

    report = vault_sync.audit(repo)

    assert report["ok"] is False
    assert report["duplicate_subjects"][0]["count"] == 3
    assert report["unmarked_sync_commits"]


def test_the_audit_passes_a_clean_history(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "a.md").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    message, _ = vault_sync.marker(repo, datetime(2026, 12, 1, tzinfo=UTC))
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-q", "-m", message], check=True, capture_output=True
    )

    report = vault_sync.audit(repo)

    assert report["ok"] is True
    assert report["duplicate_subjects"] == []


def test_a_real_sync_commit_is_readable_from_the_log(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "capture.md").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)

    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "vault_sync.py"), "--repo", str(repo), "--commit"],
        capture_output=True, text=True, check=False,
    )

    assert result.returncode == 0
    subject = subprocess.run(
        ["git", "-C", str(repo), "log", "-1", "--format=%s"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert subject.startswith("vault sync ")
    assert vault_sync.audit(repo)["ok"] is True


def test_committing_nothing_is_refused(tmp_path):
    repo = make_repo(tmp_path)
    commit(repo, "baseline")

    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "vault_sync.py"), "--repo", str(repo), "--commit"],
        capture_output=True, text=True, check=False,
    )

    assert result.returncode == 1
    assert "nothing staged" in result.stderr
