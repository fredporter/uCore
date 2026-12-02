"""uFlow execution evidence: append-only, task-scoped, never rewrites Markdown."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.flow.task_evidence import (
    MAX_DETAIL,
    EvidenceError,
    append,
    evidence_dir,
    evidence_path,
    latest,
    read,
    recall_line,
    summarise,
    validate_task_id,
)
from app.flow.task_store import scan_tasker_boards, write_task_markdown


@pytest.fixture(autouse=True)
def evidence_root(monkeypatch, tmp_path: Path) -> Path:
    root = tmp_path / "evidence"
    monkeypatch.setenv("UFLOW_EVIDENCE_DIR", str(root))
    return root


def test_default_evidence_dir_is_visible_under_udos_home(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("UFLOW_EVIDENCE_DIR", raising=False)
    monkeypatch.setenv("UDOS_HOME", str(tmp_path / ".udos"))
    assert evidence_dir() == tmp_path / ".udos" / "flow" / "evidence" / "tasks"


def test_append_and_read_round_trip(evidence_root: Path):
    append("task-a", kind="status", title="status todo → in-progress", actor="system")
    append("task-a", kind="delegator", title="Draft opening section", model="llama3")
    append("task-a", kind="synthesis", title="Two paragraphs drafted")

    records = read("task-a")
    assert [item["kind"] for item in records] == ["status", "delegator", "synthesis"]
    assert records[1]["model"] == "llama3"
    assert all(item["ts"] for item in records)
    assert json.loads((evidence_root / "task-a.jsonl").read_text().splitlines()[0])


def test_read_is_bounded_and_returns_newest_window(evidence_root: Path):
    for index in range(8):
        append("task-b", kind="note", title=f"note {index}")
    records = read("task-b", limit=3)
    assert [item["title"] for item in records] == ["note 5", "note 6", "note 7"]


def test_unknown_task_has_no_records(evidence_root: Path):
    assert read("missing-task") == []
    assert latest("missing-task") is None
    assert recall_line("missing-task") == ""


def test_detail_and_references_are_bounded(evidence_root: Path):
    record = append(
        "task-c",
        kind="run",
        title="context bundle",
        detail="x" * (MAX_DETAIL + 500),
        refs=["Vault/a.md", "Vault/a.md", " Shared/b.md ", ""],
        capabilities=["knowledge.search", "knowledge.search"],
        cost=0.25,
    )
    assert len(record["detail"]) == MAX_DETAIL
    assert record["refs"] == ["Vault/a.md", "Shared/b.md"]
    assert record["capabilities"] == ["knowledge.search"]
    assert record["cost"] == 0.25


def test_unknown_kind_is_rejected(evidence_root: Path):
    with pytest.raises(EvidenceError):
        append("task-d", kind="telepathy", title="not a real kind")


@pytest.mark.parametrize("task_id", ["", ".", "..", "../escape", "board/task", "a b"])
def test_invalid_task_ids_are_rejected(task_id: str, evidence_root: Path):
    with pytest.raises(EvidenceError):
        validate_task_id(task_id)


def test_task_id_cannot_escape_the_evidence_directory(evidence_root: Path):
    with pytest.raises(EvidenceError):
        evidence_path("../../etc/passwd")
    with pytest.raises(EvidenceError):
        evidence_path("..%2Fescape")


def test_torn_trailing_line_falls_back_to_the_last_valid_record(evidence_root: Path):
    append("task-e", kind="note", title="first")
    path = evidence_path("task-e")
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"ts": "2026-01-01T00:00:00Z", "kind": "no')
    assert recall_line("task-e") == "note: first"


def test_summary_returns_newest_record_per_task(evidence_root: Path):
    append("task-f", kind="note", title="older")
    append("task-f", kind="note", title="newer")
    append("task-g", kind="run", title="only one")

    summaries = summarise(["task-f", "task-g", "task-f", "task-none"], limit=5)
    assert list(summaries) == ["task-f", "task-g", "task-none"]
    assert summaries["task-f"]["title"] == "newer"
    assert summaries["task-g"]["title"] == "only one"
    assert summaries["task-none"] is None


def test_summary_accepts_a_comma_separated_string(evidence_root: Path):
    append("task-h", kind="note", title="hello")
    assert summarise("task-h, task-i")["task-h"]["title"] == "hello"


def test_evidence_never_touches_task_markdown(tmp_path: Path, evidence_root: Path):
    tasks = tmp_path / "tasks"
    written = write_task_markdown(
        title="Keep the Markdown intact",
        board="inbox",
        status="todo",
        body="Line one.\n\n- a list item\n- [a link](https://example.com)",
        source_id="intact-task",
        metadata={"id": "intact-task", "mission": "gardening"},
        tasker_dir=str(tasks),
    )
    before = Path(written["path"]).read_text(encoding="utf-8")
    before_scan = scan_tasker_boards(tasks)

    append("intact-task", kind="delegator", title="Draft a watering rota")

    assert Path(written["path"]).read_text(encoding="utf-8") == before
    assert scan_tasker_boards(tasks)["total_items"] == before_scan["total_items"]


def test_evidence_files_beside_a_board_are_not_scanned_as_tasks(
    tmp_path: Path, monkeypatch
):
    tasks = tmp_path / "tasks"
    write_task_markdown(
        title="Only one real task",
        board="inbox",
        source_id="only-task",
        metadata={"id": "only-task"},
        tasker_dir=str(tasks),
    )
    # A sidecar inside the board must stay invisible to the Markdown scanner.
    monkeypatch.setenv("UFLOW_EVIDENCE_DIR", str(tasks / "inbox"))
    append("only-task", kind="note", title="sidecar lives here")

    assert scan_tasker_boards(tasks)["total_items"] == 1
    assert (tasks / "inbox" / "only-task.jsonl").is_file()
