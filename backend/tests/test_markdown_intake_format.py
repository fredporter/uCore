"""K4 formatter byte-stability: formatting twice produces identical bytes.

``render_intake_markdown`` is the universal formatter for the shared review
flow. Re-rendering its own output (the ``preserve_frontmatter`` lane used by
local Markdown import) must not accumulate a ``previous_intake`` copy on
every pass. Authored fields, UIDs, tags and links survive; malformed
frontmatter is reported by ``check_intake_markdown``, never rewritten.
"""

from __future__ import annotations

import pytest

from app.services.markdown_import_pipeline import (
    check_intake_markdown,
    convert_content_to_markdown,
    render_intake_markdown,
)

CAPTURED_AT = "2026-11-14T00:00:00+00:00"


def _fmt_local(markdown: str) -> str:
    return render_intake_markdown(
        markdown,
        {"title": "Map"},
        source="local:map.md",
        source_kind="local",
        captured_at=CAPTURED_AT,
        payload="PAYLOAD",
        preserve_frontmatter=True,
    )


def _fmt_via_converter(content: str, declared: str, *, source_kind: str) -> str:
    converted = convert_content_to_markdown(content, declared)
    return render_intake_markdown(
        converted.markdown,
        {"title": "Converted"},
        source=f"{source_kind}:fixture",
        source_kind=source_kind,
        captured_at=CAPTURED_AT,
        payload=content,
        preserve_frontmatter=converted.source_format == "markdown",
    )


def _refmt(rendered: str, *, source_kind: str, payload: str) -> str:
    converted = convert_content_to_markdown(rendered, "markdown")
    return render_intake_markdown(
        converted.markdown,
        {"title": "Converted"},
        source=f"{source_kind}:fixture",
        source_kind=source_kind,
        captured_at=CAPTURED_AT,
        payload=payload,
        preserve_frontmatter=True,
    )



LOCAL_MD = (
    "---\n"
    "uid: original-map\n"
    "tags: [navigation]\n"
    "author: Ada Lovelace\n"
    "---\n"
    "\n"
    "# Map\n"
    "\n"
    "See [evidence](evidence.md) and [web](https://example.org/map).\n"
)


def test_local_markdown_format_is_byte_stable():
    first = _fmt_local(LOCAL_MD)
    second = _fmt_local(first)
    assert first == second


def test_local_markdown_survives_uid_tags_author_and_links():
    rendered = _fmt_local(LOCAL_MD)
    assert "uid: original-map" in rendered
    assert "tags:" in rendered and "navigation" in rendered
    assert "author: Ada Lovelace" in rendered
    assert "[evidence](evidence.md)" in rendered
    assert "[web](https://example.org/map)" in rendered
    assert check_intake_markdown(rendered) == ("complete", [])


def test_text_capture_format_is_byte_stable():
    content = "Plain captured text.\n"
    first = _fmt_via_converter(content, "text", source_kind="local")
    second = _refmt(first, source_kind="local", payload=content)
    assert first == second
    assert "Plain captured text." in first


def test_html_capture_format_is_byte_stable():
    content = (
        "<html><body><p>Hello <a href=\"https://example.org/x\">link</a> "
        "and <strong>bold</strong> text.</p></body></html>"
    )
    first = _fmt_via_converter(content, "html", source_kind="web")
    second = _refmt(first, source_kind="web", payload=content)
    assert first == second
    assert "https://example.org/x" in first
    assert check_intake_markdown(first) == ("complete", [])


def test_feed_entry_format_is_byte_stable():
    from app.services.doclang_bridge import extract_frontmatter

    content = "# Field notes\n\nOriginal feed body.\n"
    first = _fmt_via_converter(content, "markdown", source_kind="feed")
    second = _refmt(first, source_kind="feed", payload=content)
    assert first == second
    front, body = extract_frontmatter(first)
    assert front["intake"]["source_kind"] == "feed"
    assert "Original feed body." in body


def test_changed_payload_records_superseded_intake_once():
    first = _fmt_local(LOCAL_MD)
    changed = render_intake_markdown(
        first,
        {"title": "Map"},
        source="local:map.md",
        source_kind="local",
        captured_at=CAPTURED_AT,
        payload="CHANGED-PAYLOAD",
        preserve_frontmatter=True,
    )
    assert "previous_intake:" in changed
    again = render_intake_markdown(
        changed,
        {"title": "Map"},
        source="local:map.md",
        source_kind="local",
        captured_at=CAPTURED_AT,
        payload="CHANGED-PAYLOAD",
        preserve_frontmatter=True,
    )
    assert changed == again


@pytest.mark.parametrize(
    "markdown",
    [
        "---\nuid: [unclosed\n---\n\n# Map\n",
        "---\nuid: x\n\n# Map without closing fence\n",
        "---\n- not-a-mapping\n---\n\n# Map\n",
    ],
)
def test_malformed_frontmatter_is_reported_not_rewritten(markdown):
    status, issues = check_intake_markdown(markdown)
    assert status == "invalid"
    assert issues
    with pytest.raises(ValueError):
        _fmt_local(markdown)


def test_check_reports_untracked_and_invalid_provenance():
    assert check_intake_markdown("# Handwritten note\n") == ("untracked", [])
    rendered = _fmt_local(LOCAL_MD)
    broken = rendered.replace("schema_version: 1", "schema_version: true")
    status, issues = check_intake_markdown(broken)
    assert status == "invalid"
    assert issues
