from __future__ import annotations

from app.api import developer_api

PATCH = """diff --git a/example.py b/example.py
index 1111111..2222222 100644
--- a/example.py
+++ b/example.py
@@ -1,3 +1,3 @@
 one
-two
+second
 three
@@ -8,2 +8,3 @@ seven
 eight
+nine
"""


def test_parse_repo_diff_exposes_independent_hunks():
    files = developer_api._parse_repo_diff(PATCH, staged=False)

    assert len(files) == 1
    assert files[0]["path"] == "example.py"
    assert files[0]["status"] == "modified"
    assert len(files[0]["fingerprint"]) == 64
    assert [hunk["index"] for hunk in files[0]["hunks"]] == [0, 1]
    assert files[0]["hunks"][1]["patch"].startswith("diff --git a/example.py")
    assert "@@ -8,2 +8,3 @@" in files[0]["hunks"][1]["patch"]
    assert "@@ -1,3 +1,3 @@" not in files[0]["hunks"][1]["patch"]


def test_parse_repo_diff_ignores_status_words_inside_hunk_content():
    patch = PATCH.replace("+second", '+message = "deleted file mode 100644"')

    files = developer_api._parse_repo_diff(patch, staged=False)

    assert files[0]["status"] == "modified"


def test_staging_hunks_is_retired():
    assert not hasattr(developer_api, "_stage_repo_hunk")
