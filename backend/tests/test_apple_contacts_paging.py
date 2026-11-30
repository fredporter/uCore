"""Apple contacts pull pages past the old 1000-row cap."""
from __future__ import annotations

import re

from app.services.connections.apple import AppleAdapter


def test_contacts_are_paged_until_a_short_page():
    calls: list[tuple[int, int]] = []

    def runner(script):
        start = int(re.search(r'"start": (\d+)', script).group(1))
        page = int(re.search(r'"page": (\d+)', script).group(1))
        calls.append((start, page))
        size = 800 if start == 0 else 300
        return [
            {"id": f"{start}-{index}", "version": "1", "data": {"title": f"P{start}-{index}", "body": ""}}
            for index in range(size)
        ]

    rows = AppleAdapter(runner=runner).pull({"config": {}}, "contacts", {"lists": ["all"]})

    assert len(rows) == 1100
    assert calls == [(0, 800), (800, 800)]


def test_other_kinds_still_pull_in_one_call():
    calls: list[str] = []

    def runner(script):
        calls.append(script)
        return [{"id": "n1", "version": "1", "data": {"title": "Note", "body": "body"}}]

    rows = AppleAdapter(runner=runner).pull({"config": {}}, "notes", {"lists": ["f1"]})

    assert len(rows) == 1
    assert len(calls) == 1
    assert "uCore record:" not in calls[0]
