"""Task context bundles: bounded, deduplicated, honest about retrieval mode."""

from __future__ import annotations

from app.flow.task_context import (
    MAX_BRIEF_CHARS,
    MAX_QUERIES,
    MAX_SNIPPET_CHARS,
    MAX_TOTAL_CHARS,
    RETRIEVAL,
    build_context,
)

TASK = {
    "id": "rota-task",
    "title": "Draft a watering rota",
    "status": "todo",
    "priority": "high",
    "board": "garden",
    "tags": ["watering", "summer", "extra", "ignored"],
    "description": "Work out who waters which bed.",
}


def _patch_search(monkeypatch, handler):
    import app.knowledge.library as library

    monkeypatch.setattr(library, "search", handler)


def test_queries_are_capped_and_deduplicated(monkeypatch):
    seen: list[str] = []

    def handler(query, workspace_id, limit):
        seen.append(query)
        return []

    _patch_search(monkeypatch, handler)
    build_context(TASK, mission={"title": "Draft a watering rota"})

    assert len(seen) <= MAX_QUERIES
    assert seen[0] == "Draft a watering rota"
    assert len({query.lower() for query in seen}) == len(seen)
    assert "watering" in seen


def test_notes_deduplicate_across_queries(monkeypatch):
    calls = {"count": 0}

    def handler(query, workspace_id, limit):
        calls["count"] += 1
        return [
            {"title": "Rota", "rel_path": "Vault/rota.md", "snippet": "bed one", "score": 9},
            {"title": "Rota again", "rel_path": "Vault/rota.md", "snippet": "dupe", "score": 1},
        ]

    _patch_search(monkeypatch, handler)
    bundle = build_context(TASK, mission=None)

    assert calls["count"] >= 1
    assert [note["rel_path"] for note in bundle["notes"]] == ["Vault/rota.md"]
    assert bundle["notes"][0]["title"] == "Rota"


def test_snippets_and_total_budget_are_bounded(monkeypatch):
    def handler(query, workspace_id, limit):
        return [
            {
                "title": f"doc-{index}",
                "rel_path": f"Vault/doc-{index}.md",
                "snippet": "x" * 1000,
                "score": 1,
            }
            for index in range(30)
        ]

    _patch_search(monkeypatch, handler)
    bundle = build_context(TASK)

    assert all(len(note["snippet"]) <= MAX_SNIPPET_CHARS for note in bundle["notes"])
    assert bundle["characters"] <= MAX_TOTAL_CHARS
    assert bundle["truncated"] is True


def test_binder_brief_is_capped(monkeypatch):
    _patch_search(monkeypatch, lambda query, workspace_id, limit: [])
    bundle = build_context(
        TASK,
        binder={"id": "garden", "title": "Garden", "brief": "b" * (MAX_BRIEF_CHARS + 400)},
    )

    assert len(bundle["binder"]["brief"]) <= MAX_BRIEF_CHARS + 1
    assert bundle["truncated"] is True


def test_search_failure_degrades_to_an_empty_bundle(monkeypatch):
    def handler(query, workspace_id, limit):
        raise RuntimeError("index offline")

    _patch_search(monkeypatch, handler)
    bundle = build_context(TASK, mission={"title": "Garden"})

    assert bundle["notes"] == []
    assert bundle["provenance"]
    assert all(item["hits"] == [] for item in bundle["provenance"])


def test_bundle_declares_lexical_retrieval(monkeypatch):
    _patch_search(monkeypatch, lambda query, workspace_id, limit: [])
    bundle = build_context(TASK)

    assert bundle["retrieval"] == RETRIEVAL == "lexical-markdown"
    assert bundle["task"]["id"] == "rota-task"
    assert bundle["task"]["status"] == "todo"


def test_missing_mission_and_binder_are_null(monkeypatch):
    _patch_search(monkeypatch, lambda query, workspace_id, limit: [])
    bundle = build_context(TASK)

    assert bundle["mission"] is None
    assert bundle["binder"] is None
