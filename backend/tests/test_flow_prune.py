"""uFlow duplicate prune: grouping, merging, archiving and hashes."""
from __future__ import annotations

import json

import pytest

from app.flow.task_store import render_task_markdown, slugify
from app.services import flow_prune


def write_task(
    base,
    *,
    title="Action from Eve",
    body="Please update the mesh transport docs.",
    source="feed:bitchat",
    source_id="feed-1",
    profile="default",
    status="todo",
    created="2026-11-30T00:00:00Z",
    tags=("user", "feed"),
    priority="medium",
    binder="",
    board="inbox",
):
    path = base / board / f"{status}-{slugify(title)}-{slugify(source_id)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    metadata = {
        "id": source_id,
        "profile": profile,
        "priority": priority,
        "binder": binder,
        "tags": list(tags),
    }
    path.write_text(
        render_task_markdown(
            title=title,
            source=source,
            source_id=source_id,
            status=status,
            body=body,
            metadata=metadata,
            created_at=created,
        ),
        encoding="utf-8",
    )
    return path


def test_plan_groups_identical_content(tmp_path):
    write_task(tmp_path, source_id="feed-3", created="2026-11-30T03:00:00Z")
    write_task(tmp_path, source_id="feed-1", created="2026-11-30T01:00:00Z")
    write_task(tmp_path, source_id="feed-2", created="2026-11-30T02:00:00Z")

    report = flow_prune.plan(tmp_path)

    assert report["tasks"] == 3
    assert report["groups"] == 1
    assert report["duplicates"] == 2
    assert report["merges"][0]["keep"].endswith("feed-1.md")


def test_plan_keeps_different_content_apart(tmp_path):
    write_task(tmp_path, source_id="feed-1", body="One subject.")
    write_task(tmp_path, source_id="feed-2", body="Another subject.")

    assert flow_prune.plan(tmp_path)["groups"] == 0


def test_plan_keeps_sources_apart(tmp_path):
    write_task(tmp_path, source_id="feed-1")
    write_task(tmp_path, source_id="manual-1", source="manual")

    assert flow_prune.plan(tmp_path)["groups"] == 0


def test_apply_keeps_one_task_and_archives_the_rest(tmp_path):
    archive = tmp_path / "archive"
    for index in (1, 2, 3):
        write_task(tmp_path, source_id=f"feed-{index}", created=f"2026-11-30T0{index}:00:00Z")

    report = flow_prune.apply(tmp_path, archive=archive)

    remaining = sorted((tmp_path / "inbox").glob("*.md"))
    assert len(remaining) == 1
    assert report["archived"] == 2
    assert report["before"] == 3
    assert report["after"] == 1

    kept = remaining[0].read_text(encoding="utf-8")
    assert "merged_count: 3" in kept
    assert "dedupe_key:" in kept
    assert "## Merged duplicates" in kept
    assert kept.count("- todo-") == 2

    manifest = json.loads((archive / report["receipt"].split("/")[-2] / "manifest.json").read_text())
    assert len(manifest["archived"]) == 2
    receipt = json.loads(open(report["receipt"], encoding="utf-8").read())
    assert receipt["schema"] == "ucore.flow.prune/1"
    assert receipt["actor"] == "flow-prune"
    assert receipt["before"] == {"tasks": 3, "groups": 1}


def test_archived_files_keep_their_bytes_and_hashes(tmp_path):
    archive = tmp_path / "archive"
    write_task(tmp_path, source_id="feed-1", created="2026-11-30T01:00:00Z")
    duplicate = write_task(tmp_path, source_id="feed-2", created="2026-11-30T02:00:00Z")
    original = duplicate.read_bytes()

    report = flow_prune.apply(tmp_path, archive=archive)
    receipt = json.loads(open(report["receipt"], encoding="utf-8").read())
    entry = receipt["archived"][0]
    archived = archive / report["receipt"].split("/")[-2] / entry["archive"]

    assert archived.read_bytes() == original
    assert entry["sha256"] == flow_prune._sha256(archived)
    assert entry["bytes"] == len(original)


def test_apply_merges_tags_and_priority(tmp_path):
    write_task(tmp_path, source_id="feed-1", tags=("user", "feed"), priority="low")
    write_task(
        tmp_path,
        source_id="feed-2",
        tags=("user", "feed", "rule-dispatch"),
        priority="high",
        created="2026-11-30T02:00:00Z",
    )

    flow_prune.apply(tmp_path, archive=tmp_path / "archive")
    kept = next((tmp_path / "inbox").glob("*.md")).read_text(encoding="utf-8")

    assert "priority: high" in kept
    assert "rule-dispatch" in kept


def test_apply_is_idempotent(tmp_path):
    archive = tmp_path / "archive"
    write_task(tmp_path, source_id="feed-1")
    write_task(tmp_path, source_id="feed-2", created="2026-11-30T02:00:00Z")

    flow_prune.apply(tmp_path, archive=archive)
    second = flow_prune.apply(tmp_path, archive=archive)

    assert second["archived"] == 0
    assert second["kept"] == []
    assert not second["archive"]
    assert len(list(archive.iterdir())) == 1


def test_manual_tasks_are_never_touched(tmp_path):
    write_task(tmp_path, source_id="feed-1")
    write_task(tmp_path, source_id="feed-2", created="2026-11-30T02:00:00Z")
    manual = write_task(
        tmp_path,
        title="After Hours Teletext generation",
        body="Generate the studies.",
        source="manual",
        source_id="after-hours-teletext",
        board="teletext",
    )
    before = manual.read_bytes()

    flow_prune.apply(tmp_path, archive=tmp_path / "archive")

    assert manual.read_bytes() == before


def test_apply_without_duplicates_writes_nothing(tmp_path):
    write_task(tmp_path, source_id="feed-1")

    report = flow_prune.apply(tmp_path, archive=tmp_path / "archive")

    assert report["archived"] == 0
    assert report["archive"] == ""
    assert not (tmp_path / "archive").exists()


def test_unknown_base_is_refused(tmp_path):
    with pytest.raises(flow_prune.PruneError, match="does not exist"):
        flow_prune.collect(tmp_path / "missing")
