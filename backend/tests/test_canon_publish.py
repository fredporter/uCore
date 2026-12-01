"""Canon publishing: refuse a half-state, ship the proof, and verify the tree."""
from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

GK = Path("~/Code/global-knowledge").expanduser()
PUBLISH = GK / "bin" / "publish_canon.py"

#: CI checks out uCore alone. Every test here loads a script that lives in the canon
#: repository, so without this guard the module errors on import instead of skipping —
#: which is how a green local suite produced a red pull request.
pytestmark = pytest.mark.skipif(
    not PUBLISH.is_file(), reason="global-knowledge is not present in this checkout"
)


def load():
    spec = importlib.util.spec_from_file_location("publish_canon", PUBLISH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def repo(tmp_path: Path, monkeypatch) -> Path:
    """A tiny git repo standing in for the canon repository."""
    root = tmp_path / "repo"
    (root / "water").mkdir(parents=True)
    (root / "water" / "rain.md").write_text("# Rain\n", encoding="utf-8")
    (root / "VERSION").write_text("0.0.1-test\n", encoding="utf-8")
    for args in (
        ["init", "-q"],
        ["config", "user.email", "t@example.com"],
        ["config", "user.name", "Test"],
        ["add", "-A"],
        ["commit", "-q", "-m", "seed"],
    ):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    module = load()
    monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setattr(module, "RECEIPTS", tmp_path / "receipts")
    return module


def test_publishing_copies_tracked_files_and_proves_it(tmp_path, monkeypatch):
    module = repo(tmp_path, monkeypatch)
    target = tmp_path / "Public"

    payload = module.publish(target)

    assert payload["files"] >= 2
    assert (target / "water" / "rain.md").is_file()
    assert (target / "MANIFEST.sha256").is_file()
    published = json.loads((target / "PUBLISH.json").read_text(encoding="utf-8"))
    assert published["schema"] == "udos.canon.publish/1"
    assert published["source_commit"]
    assert module.verify(target) == []


def test_the_published_tree_is_sealed_read_only(tmp_path, monkeypatch):
    module = repo(tmp_path, monkeypatch)
    target = tmp_path / "Public"

    module.publish(target)

    mode = (target / "water" / "rain.md").stat().st_mode & 0o777
    assert mode == 0o444


def test_an_extraneous_file_is_removed_and_named(tmp_path, monkeypatch):
    module = repo(tmp_path, monkeypatch)
    target = tmp_path / "Public"
    module.publish(target)
    module.make_writable(target)
    (target / "stale.md").write_text("# gone\n", encoding="utf-8")

    payload = module.publish(target)

    assert "stale.md" in payload["removed"]
    assert not (target / "stale.md").exists()


def test_verify_catches_a_tampered_document(tmp_path, monkeypatch):
    module = repo(tmp_path, monkeypatch)
    target = tmp_path / "Public"
    module.publish(target)
    module.make_writable(target)
    (target / "water" / "rain.md").write_text("# Rain, edited in place\n", encoding="utf-8")

    problems = module.verify(target)

    assert any(problem.startswith("changed: water/rain.md") for problem in problems)


def test_verify_catches_a_missing_document(tmp_path, monkeypatch):
    module = repo(tmp_path, monkeypatch)
    target = tmp_path / "Public"
    module.publish(target)
    module.make_writable(target)
    (target / "water" / "rain.md").unlink()

    assert any(problem.startswith("missing: water/rain.md") for problem in module.verify(target))


def test_publishing_twice_is_safe(tmp_path, monkeypatch):
    """The tree is sealed read-only, so a second publish has to open it deliberately."""
    module = repo(tmp_path, monkeypatch)
    target = tmp_path / "Public"
    module.publish(target)

    payload = module.publish(target)

    assert payload["removed"] == []
    assert module.verify(target) == []


def test_verify_refuses_a_tree_that_was_never_published(tmp_path, monkeypatch):
    module = repo(tmp_path, monkeypatch)

    problems = module.verify(tmp_path / "empty")

    assert problems and "never published" in problems[0]


def test_a_dirty_tree_is_refused(tmp_path, monkeypatch):
    module = repo(tmp_path, monkeypatch)
    (tmp_path / "repo" / "water" / "rain.md").write_text("# uncommitted\n", encoding="utf-8")

    failures = module.preconditions(skip_checks=True)

    assert any("dirty" in failure for failure in failures)


def test_a_clean_tree_passes_the_git_precondition(tmp_path, monkeypatch):
    module = repo(tmp_path, monkeypatch)

    failures = module.preconditions(skip_checks=True)

    assert failures == []


def test_the_shipped_canon_is_published_and_verifiable():
    """The published tree must match its manifest, or the product serves unproven canon."""
    if not PUBLISH.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")
    target = Path("~/Public/global-knowledge").expanduser()
    if not (target / "PUBLISH.json").is_file():
        import pytest

        pytest.skip("canon has not been published on this host")

    problems = load().verify(target)

    assert problems == []
