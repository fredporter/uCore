from __future__ import annotations

import pytest

from app.api import developer_api


@pytest.fixture
def repo(monkeypatch, tmp_path):
    monkeypatch.setattr(developer_api, "_repo_path", lambda _name: tmp_path)
    return tmp_path


def test_file_mutation_helpers_are_retired():
    for name in (
        "_create_repo_file",
        "_move_repo_file",
        "_delete_repo_file",
        "_save_repo_file",
    ):
        assert not hasattr(developer_api, name)


def test_diagnostics_are_real_or_explicitly_unsupported(repo):
    (repo / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    (repo / "notes.md").write_text("# Fine\n", encoding="utf-8")
    python_result = developer_api._diagnose_repo_file("repo", "broken.py")
    markdown_result = developer_api._diagnose_repo_file("repo", "notes.md")
    assert python_result["adapter"] == "python-ast"
    assert python_result["diagnostics"][0]["severity"] == "error"
    assert markdown_result == {
        "repo": "repo",
        "path": "notes.md",
        "supported": False,
        "adapter": None,
        "diagnostics": [],
    }
