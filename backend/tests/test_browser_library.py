"""K06 / C09: bookmark & reading-list HTML exchange (verification pass).

Pins the shipped manual-file-exchange parser/import/export in
``browser_library`` per browser fixture, merge rule and round-trip.
Fixture-only: no live browser database, account or network access.
"""

import hashlib

import pytest

from app.services.browser_library import BookmarkParser, clean_url, export_html, import_html
from app.services.connections.store import CollectionStore

HTML = '''<DL><p><DT><H3 PERSONAL_TOOLBAR_FOLDER="true">Favorites</H3><DL><p>
<DT><A HREF="https://example.com/">Example</A></DL><p>
<DT><H3 ID="com.apple.ReadingList">Reading List</H3><DL><p>
<DT><A HREF="https://example.org/read">Read me</A>
<DT><A HREF="javascript:alert(1)">Unsafe</A></DL><p></DL>'''


def test_browser_import_merge_profile_isolation_and_roundtrip(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    assert import_html(store, "alice", HTML, "safari")["imported"] == 2
    assert import_html(store, "alice", HTML, "safari")["imported"] == 0
    assert store.records("bob") == []
    bookmark = next(r for r in store.records("alice") if r["kind"] == "bookmarks")
    store.save("alice", "bookmarks", {**bookmark["data"], "title": "My title"}, bookmark["id"], bookmark["revision"])
    import_html(store, "alice", HTML, "safari")
    assert store.record("alice", bookmark["id"])["data"]["title"] == "My title"
    exported = export_html(store.records("alice"))
    assert "javascript:" not in exported
    assert import_html(store, "bob", exported, "firefox")["imported"] == 2
    records = store.records("bob")
    assert any(r["data"].get("favourite") for r in records)
    assert any(r["kind"] == "reading_list" for r in records)


def test_browser_import_rejects_oversize_and_invalid_source(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    with pytest.raises(ValueError):
        import_html(store, "alice", "x" * 2_100_000, "safari")
    with pytest.raises(ValueError):
        import_html(store, "alice", HTML, "unknown")


# ---------------------------------------------------------------------------
# S1 — parser fixture matrix (per-browser shapes)
# ---------------------------------------------------------------------------


def parse(html):
    parser = BookmarkParser()
    parser.feed(html)
    parser.close()
    return parser


def test_safari_toolbar_favourites_and_reading_list():
    parser = parse(HTML)
    assert parser.skipped == 1  # the javascript: anchor is counted, not silent
    by_url = {row["url"]: row for row in parser.rows}
    bookmark = by_url["https://example.com/"]
    assert bookmark["kind"] == "bookmarks"
    assert bookmark["favourite"] is True
    assert bookmark["folders"] == ["Favorites"]
    reading = by_url["https://example.org/read"]
    assert reading["kind"] == "reading_list"
    assert reading["favourite"] is False
    assert reading["folders"] == ["Reading List"]


def test_firefox_nested_bookmarks_menu_deep_folders():
    parser = parse(
        '<DL><p><DT><H3>Bookmarks Menu</H3><DL><p>'
        '<DT><H3>Deep</H3><DL><p><DT><A HREF="https://ex.com/a">A</A></DL><p>'
        '<DT><A HREF="https://ex.com/b">B</A></DL></DL>'
    )
    assert [row["folders"] for row in parser.rows] == [
        ["Bookmarks Menu", "Deep"],
        ["Bookmarks Menu"],
    ]
    assert all(row["kind"] == "bookmarks" and not row["favourite"] for row in parser.rows)


def test_chrome_bookmarks_bar_is_favourite_and_edge_generic():
    chrome = parse(
        '<DL><p><DT><H3>Bookmarks Bar</H3><DL><p>'
        '<DT><A HREF="https://ex.com/c">C</A></DL></DL>'
    )
    assert chrome.rows[0]["favourite"] is True
    assert chrome.rows[0]["folders"] == ["Bookmarks Bar"]
    generic = parse('<DL><p><DT><A HREF="https://ex.com/g">G</A></DL>')
    assert generic.rows[0]["kind"] == "bookmarks"
    assert generic.rows[0]["favourite"] is False
    assert generic.rows[0]["folders"] == []


def test_sibling_folder_then_loose_link_does_not_leak_folders():
    parser = parse(
        '<DL><p><DT><H3>Folder</H3><DL><p><DT><A HREF="https://ex.com/in">In</A>'
        '</DL><p><DT><A HREF="https://ex.com/out">Out</A></DL>'
    )
    assert parser.rows[0]["folders"] == ["Folder"]
    assert parser.rows[1]["folders"] == []


def test_entity_escaped_titles_and_uppercase_scheme_host_normalised():
    parser = parse(
        '<DL><p><DT><A HREF="https://ex.com/?a=1&amp;b=2">Tom &amp; Jerry &#x27;96</A>'
        '<DT><A HREF="HTTPS://EX.COM/Path">Up</A></DL>'
    )
    assert parser.rows[0]["title"] == "Tom & Jerry '96"
    assert parser.rows[0]["url"] == "https://ex.com/?a=1&b=2"
    # Scheme/host lower-cased; path case preserved.
    assert parser.rows[1]["url"] == "https://ex.com/Path"


def test_unsafe_and_missing_href_anchors_rejected_and_counted():
    parser = parse(
        '<DL><p><DT><A HREF="javascript:alert(1)">J</A>'
        '<DT><A HREF="data:text/html,x">D</A>'
        '<DT><A HREF="file:///etc/passwd">F</A>'
        '<DT><A HREF="https://user:pw@ex.com/">U</A>'
        '<DT><A HREF="https://user@ex.com/">U2</A>'
        '<DT><A>Missing</A>'
        '<DT><A HREF="">Empty</A>'
        '<DT><A HREF="https://ex.com/ok">OK</A></DL>'
    )
    assert [row["url"] for row in parser.rows] == ["https://ex.com/ok"]
    assert parser.skipped == 7


def test_empty_title_falls_back_to_url():
    parser = parse('<DL><p><DT><A HREF="https://ex.com/e"></A></DL>')
    assert parser.rows[0]["title"] == "https://ex.com/e"


def test_long_title_is_stored_not_truncated_at_2048():
    # The 2048 cap in handle_data is a per-chunk stop, not a hard truncate:
    # a single data chunk is captured whole (pinned, see handover S1).
    parser = parse(
        '<DL><p><DT><A HREF="https://ex.com/long">' + "x" * 3000 + "</A></DL>"
    )
    assert len(parser.rows[0]["title"]) == 3000


def test_reading_list_detected_by_title_as_well_as_apple_id():
    parser = parse(
        '<DL><p><DT><H3>Reading List</H3><DL><p>'
        '<DT><A HREF="https://ex.com/r">R</A></DL></DL>'
    )
    assert parser.rows[0]["kind"] == "reading_list"


def test_clean_url_normalisation_and_userinfo_rejection():
    assert clean_url("https://EX.com:8443/P?q=1#frag") == "https://ex.com:8443/P?q=1#frag"
    assert clean_url("https://user@ex.com/") is None
    assert clean_url("ftp://ex.com/x") is None


def test_parser_link_cap_exactly_5000_ok_5001_rejected():
    five_k = "<DL><p>" + "".join(
        f'<DT><A HREF="https://ex.com/{i}">t{i}</A>' for i in range(5000)
    ) + "</DL>"
    assert len(parse(five_k).rows) == 5000
    over = "<DL><p>" + "".join(
        f'<DT><A HREF="https://ex.com/{i}">t{i}</A>' for i in range(5001)
    ) + "</DL>"
    with pytest.raises(ValueError, match="at most 5000 links"):
        parse(over)


def test_import_rejects_over_2mb_and_non_string_html(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    with pytest.raises(ValueError, match="under 2 MB"):
        import_html(store, "alice", "x" * 2_100_000, "safari")
    # Byte length, not character count, is the bound.
    with pytest.raises(ValueError, match="under 2 MB"):
        import_html(store, "alice", "é" * 1_100_000, "safari")
    for bad in (None, 123, {"html": "x"}, b"<DL></DL>"):
        with pytest.raises(ValueError, match="under 2 MB"):
            import_html(store, "alice", bad, "safari")
    over = "<DL><p>" + "".join(
        f'<DT><A HREF="https://ex.com/{i}">t</A>' for i in range(5001)
    ) + "</DL>"
    with pytest.raises(ValueError, match="at most 5000"):
        import_html(store, "alice", over, "chrome")


# ---------------------------------------------------------------------------
# S2 — import merge semantics
# ---------------------------------------------------------------------------


def test_reimport_is_idempotent_zero_imported_zero_updated(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    first = import_html(store, "alice", HTML, "safari")
    assert first["imported"] == 2 and first["updated"] == 0
    assert first["matched"] == 2 and first["skipped"] == 1
    second = import_html(store, "alice", HTML, "safari")
    assert second["imported"] == 0 and second["updated"] == 0
    assert len(store.records("alice")) == 2


def test_duplicate_url_in_one_file_last_title_wins_then_stable(tmp_path):
    # Known quirk, pinned honestly: within one file the second occurrence
    # updates the fresh record (its title was unedited), so the last title
    # wins; a duplicate-free re-import is then fully idempotent. Repeating
    # the duplicate file toggles the title and reports updates — recorded
    # as a limitation in the handover, not silently "fixed" here.
    store = CollectionStore(tmp_path / "collections.sqlite3")
    dup = (
        '<DL><p><DT><A HREF="https://ex.com/d">One</A>'
        '<DT><A HREF="https://ex.com/d">Two</A></DL>'
    )
    result = import_html(store, "alice", dup, "chrome")
    assert result["imported"] == 1 and result["updated"] == 1
    assert store.records("alice")[0]["data"]["title"] == "Two"
    single = '<DL><p><DT><A HREF="https://ex.com/d">Two</A></DL>'
    again = import_html(store, "alice", single, "chrome")
    assert again["imported"] == 0 and again["updated"] == 0


def test_same_url_as_bookmark_and_reading_list_are_distinct_records(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    both = (
        '<DL><p><DT><H3 ID="com.apple.ReadingList">Reading List</H3><DL><p>'
        '<DT><A HREF="https://ex.com/x">RL</A></DL><p>'
        '<DT><A HREF="https://ex.com/x">BM</A></DL>'
    )
    result = import_html(store, "alice", both, "safari")
    assert result["imported"] == 2
    assert sorted(r["kind"] for r in store.records("alice")) == [
        "bookmarks",
        "reading_list",
    ]


def test_deterministic_ids_stable_and_profile_scoped(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    import_html(store, "alice", HTML, "safari")
    import_html(store, "bob", HTML, "safari")
    alice = {r["data"]["url"]: r for r in store.records("alice")}
    bob = {r["data"]["url"]: r for r in store.records("bob")}
    for url, record in alice.items():
        expected = hashlib.sha256(
            ("alice\0" + record["kind"] + "\0" + url).encode()
        ).hexdigest()[:32]
        assert record["id"] == expected
        assert bob[url]["id"] != record["id"]


def test_unedited_title_follows_import_edited_title_preserved(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    import_html(store, "alice", HTML, "safari")
    renamed = HTML.replace("Example", "Renamed")
    result = import_html(store, "alice", renamed, "safari")
    assert result["updated"] == 1
    bookmark = next(r for r in store.records("alice") if r["kind"] == "bookmarks")
    assert bookmark["data"]["title"] == "Renamed"
    store.save(
        "alice", "bookmarks",
        {**bookmark["data"], "title": "My title"},
        bookmark["id"], bookmark["revision"],
    )
    edited = import_html(store, "alice", renamed, "safari")
    assert edited["updated"] == 0
    assert store.record("alice", bookmark["id"])["data"]["title"] == "My title"


def test_folders_and_browsers_union_on_reimport(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    import_html(
        store, "alice",
        '<DL><p><DT><H3>One</H3><DL><p><DT><A HREF="https://ex.com/u">U</A></DL></DL>',
        "chrome",
    )
    import_html(
        store, "alice",
        '<DL><p><DT><H3>Two</H3><DL><p><DT><A HREF="https://ex.com/u">U</A></DL></DL>',
        "firefox",
    )
    data = store.records("alice")[0]["data"]
    assert data["folders"] == ["One", "Two"]
    assert data["browsers"] == ["chrome", "firefox"]


def test_favourite_is_monotonic_on_reimport_limitation(tmp_path):
    # Recorded limitation (Q6): once favourite, a plain re-import never
    # clears it. Kept deliberately for this card; see handover.
    store = CollectionStore(tmp_path / "collections.sqlite3")
    import_html(
        store, "alice",
        '<DL><p><DT><H3>Bookmarks Bar</H3><DL><p>'
        '<DT><A HREF="https://ex.com/f">F</A></DL></DL>',
        "chrome",
    )
    assert store.records("alice")[0]["data"]["favourite"] is True
    import_html(
        store, "alice",
        '<DL><p><DT><A HREF="https://ex.com/f">F</A></DL>',
        "chrome",
    )
    assert store.records("alice")[0]["data"]["favourite"] is True


def test_read_flag_survives_reimport(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    import_html(store, "alice", HTML, "safari")
    reading = next(r for r in store.records("alice") if r["kind"] == "reading_list")
    store.save(
        "alice", "reading_list", {**reading["data"], "read": True},
        reading["id"], reading["revision"],
    )
    result = import_html(store, "alice", HTML, "safari")
    assert result["updated"] == 0
    assert store.record("alice", reading["id"])["data"]["read"] is True


def test_selection_filter_imports_only_that_kind_matched_counts_all(tmp_path):
    # Q5 deferred: selection stays backend-only this pass. ``matched``
    # counts every usable parsed row; ``skipped`` counts only unusable
    # anchors, not selection-filtered rows (pinned here).
    store = CollectionStore(tmp_path / "collections.sqlite3")
    only_bookmarks = import_html(store, "alice", HTML, "safari", "bookmarks")
    assert only_bookmarks["imported"] == 1
    assert only_bookmarks["matched"] == 2
    assert only_bookmarks["skipped"] == 1
    assert [r["kind"] for r in store.records("alice")] == ["bookmarks"]

    other = CollectionStore(tmp_path / "other.sqlite3")
    only_reading = import_html(other, "alice", HTML, "safari", "reading_list")
    assert only_reading["imported"] == 1 and only_reading["matched"] == 2
    assert [r["kind"] for r in other.records("alice")] == ["reading_list"]


def test_empty_and_linkless_files_import_as_zero_pinned(tmp_path):
    # Q4: keep-and-pin. Empty/no-link files are a silent 0 (unlike
    # standard_handoff, which rejects empty input).
    store = CollectionStore(tmp_path / "collections.sqlite3")
    for html in ("", "<DL><p></DL>", "no markup at all"):
        result = import_html(store, "alice", html, "safari")
        assert result["imported"] == 0 and result["updated"] == 0
        assert result["matched"] == 0 and result["skipped"] == 0
    assert store.records("alice") == []


def test_store_save_rejects_non_http_bookmark_urls(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    for url in ("javascript:alert(1)", "ftp://ex.com/x", "https://user:pw@ex.com/", ""):
        with pytest.raises(ValueError, match="HTTP or HTTPS"):
            store.save("alice", "bookmarks", {"title": "T", "url": url})
        with pytest.raises(ValueError, match="HTTP or HTTPS"):
            store.save("alice", "reading_list", {"title": "T", "url": url})


def test_bookmarks_are_not_a_connection_collection(tmp_path):
    # bookmarks/reading_list are store KINDS but never PIM_KINDS, so
    # configure() refuses them as sync scopes: bookmarks are not a
    # connection collection (manual exchange only).
    store = CollectionStore(tmp_path / "collections.sqlite3")
    for kind in ("bookmarks", "reading_list"):
        with pytest.raises(ValueError, match="Invalid collections"):
            store.configure(
                "alice", "apple",
                {"collections": {kind: {"lists": ["x"], "direction": "pull"}}},
            )



# ---------------------------------------------------------------------------
# S3 — export round-trip (incl. merged_into guard) + project_feed pin (Q7)
# ---------------------------------------------------------------------------


def test_export_roundtrip_preserves_kind_url_favourite_flattens_folders(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    nested = (
        '<DL><p><DT><H3>Bookmarks Menu</H3><DL><p><DT><H3>Deep</H3><DL><p>'
        '<DT><A HREF="https://ex.com/a">A</A></DL><p>'
        '<DT><H3>Favorites</H3><DL><p><DT><A HREF="https://ex.com/fav">Fav</A>'
        '</DL></DL></DL>'
    )
    import_html(store, "alice", nested, "firefox")
    import_html(store, "alice", HTML, "safari")
    exported = export_html(store.records("alice"))
    # Buckets: plain bookmarks only under Bookmarks, favourites only under
    # Favorites, reading list only under Reading List. Deep folders flatten
    # to these three buckets on export (recorded limitation, Q6).
    buckets = {}
    for section in exported.split("<DT><H3")[1:]:
        # Label is the heading text after the closing ">" of the <H3 ...> tag.
        label = section.split(">", 1)[1].split("<", 1)[0]
        buckets[label] = section
    assert "https://ex.com/a" in buckets["Bookmarks"]
    assert "https://ex.com/a" not in buckets["Favorites"]
    assert "https://ex.com/fav" in buckets["Favorites"]
    assert "https://ex.com/fav" not in buckets["Bookmarks"]
    assert "https://example.org/read" in buckets["Reading List"]

    fresh = CollectionStore(tmp_path / "fresh.sqlite3")
    result = import_html(fresh, "bob", exported, "chrome")
    assert result["imported"] == result["matched"] == len(store.records("alice"))
    by_url = {r["data"]["url"]: r for r in fresh.records("bob")}
    assert by_url["https://ex.com/fav"]["data"]["favourite"] is True
    assert by_url["https://example.com/"]["data"]["favourite"] is True
    assert by_url["https://ex.com/a"]["data"]["favourite"] is False
    assert by_url["https://example.org/read"]["kind"] == "reading_list"
    # Original deep folder names do not survive the export buckets.
    assert by_url["https://ex.com/a"]["data"]["folders"] == ["Bookmarks"]


def test_export_escapes_titles_and_urls(tmp_path):
    store = CollectionStore(tmp_path / "collections.sqlite3")
    import_html(
        store, "alice",
        '<DL><p><DT><A HREF="https://ex.com/?a=1&amp;b=2">Tom &amp; Jerry</A></DL>',
        "chrome",
    )
    exported = export_html(store.records("alice"))
    assert "Tom &amp; Jerry" in exported
    assert "https://ex.com/?a=1&amp;b=2" in exported
    fresh = CollectionStore(tmp_path / "fresh.sqlite3")
    import_html(fresh, "bob", exported, "firefox")
    data = fresh.records("bob")[0]["data"]
    assert data["title"] == "Tom & Jerry"
    assert data["url"] == "https://ex.com/?a=1&b=2"


def test_export_excludes_merged_into_losers_regression(tmp_path):
    # K06/Q2 regression: export_html previously leaked merged-away losers.
    store = CollectionStore(tmp_path / "collections.sqlite3")
    import_html(store, "alice", HTML, "safari")
    loser = store.records("alice")[0]
    store.save(
        "alice", loser["kind"],
        {**loser["data"], "merged_into": "winner000000000000000000000000"},
        loser["id"], loser["revision"],
    )
    exported = export_html(store.records("alice"))
    assert loser["data"]["url"] not in exported
    winner_url = next(
        r["data"]["url"] for r in store.records("alice") if r["id"] != loser["id"]
    )
    assert winner_url in exported


def test_export_skips_records_with_unusable_urls():
    records = [
        {"kind": "bookmarks", "data": {"title": "Bad", "url": "javascript:alert(1)", "favourite": False}},
        {"kind": "bookmarks", "data": {"title": "Good", "url": "https://ex.com/", "favourite": False}},
    ]
    exported = export_html(records)
    assert "javascript:" not in exported
    assert "https://ex.com/" in exported


def test_empty_library_exports_valid_netscape_importing_zero(tmp_path):
    exported = export_html([])
    assert exported.startswith("<!DOCTYPE NETSCAPE-Bookmark-file-1>")
    store = CollectionStore(tmp_path / "collections.sqlite3")
    result = import_html(store, "alice", exported, "safari")
    assert result["imported"] == 0 and result["matched"] == 0
    assert store.records("alice") == []


def test_add_date_and_icon_attrs_are_dropped_limitation(tmp_path):
    # Recorded limitation (Q6): ADD_DATE / icon attributes are not kept.
    store = CollectionStore(tmp_path / "collections.sqlite3")
    import_html(
        store, "alice",
        '<DL><p><DT><A HREF="https://ex.com/d" ADD_DATE="1700000000" ICON="data:image/png;base64,xx">D</A></DL>',
        "firefox",
    )
    data = store.records("alice")[0]["data"]
    assert "add_date" not in data and "icon" not in data
    assert "1700000000" not in export_html(store.records("alice"))


def test_project_feed_includes_bookmarks_excludes_reading_list(tmp_path, monkeypatch):
    # Q7 pinned: project_feed projects bookmarks but not reading_list
    # (engine kind set is mail/calendar/bookmarks/tasks). Mirrors
    # test_connection_feed_projection.py's hermetic feed fixture.
    import sqlite3

    from app.services.connections.engine import SyncEngine

    monkeypatch.setattr(
        "app.services.feed_store.profile_feed_path",
        lambda profile: tmp_path / "activity.db",
    )
    store = CollectionStore(tmp_path / "collection.sqlite3")
    import_html(store, "alice", HTML, "safari")
    SyncEngine(store, {}).project_feed("alice")
    connection = sqlite3.connect(tmp_path / "activity.db")
    connection.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in connection.execute("SELECT source,title FROM user_activity")]
    finally:
        connection.close()
    assert [r["source"] for r in rows] == ["bookmarks"]
    assert rows[0]["title"] == "Example"
