"""Canonical guides and redirects are checked against each other, not trusted by name."""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_check(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def build_guides(tmp_path: Path, banner_target: str | None = "guides/guide.md", link: str = "guide.md"):
    guides = tmp_path / "docs" / "guides"
    guides.mkdir(parents=True, exist_ok=True)
    (guides / "guide.md").write_text("# Guide\n\nDo the thing.\n", encoding="utf-8")

    source = tmp_path / "docs" / "source.md"
    header = []
    if banner_target is not None:
        header = [f"<!-- superseded-by: {banner_target} | recorded 2026-12-04 -->", ""]
    source.write_text("\n".join(header) + "# Source\n\nOld page.\n", encoding="utf-8")

    index = guides / "README.md"
    index.write_text(
        "\n".join(
            [
                "# User guides",
                "",
                "| Guide | Use it when |",
                "| --- | --- |",
                f"| [{link}]({link}) | Always |",
                "",
                "## Superseded pages and their redirects",
                "",
                "| Superseded source | Canonical guide | Recorded |",
                "| --- | --- | --- |",
                f"| [Source](../source.md) | [Guide]({link}) | 2026-12-04 |",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return index


def test_guides_and_redirects_agree(tmp_path):
    check = load_check("check_documentation_guides")
    assert check.check(index_path=build_guides(tmp_path)) == []


def test_missing_banner_is_reported(tmp_path):
    check = load_check("check_documentation_guides")
    findings = check.check(index_path=build_guides(tmp_path, banner_target=None))
    assert any("missing the 'superseded-by:' banner" in finding for finding in findings)


def test_banner_recording_another_target_is_reported(tmp_path):
    check = load_check("check_documentation_guides")
    findings = check.check(index_path=build_guides(tmp_path, banner_target="guides/elsewhere.md"))
    assert any("banner records 'guides/elsewhere.md'" in finding for finding in findings)


def test_broken_guide_link_is_reported(tmp_path):
    check = load_check("check_documentation_guides")
    findings = check.check(index_path=build_guides(tmp_path, link="missing.md"))
    assert any("broken link to missing.md" in finding for finding in findings)


def test_unlinked_guide_is_reported(tmp_path):
    check = load_check("check_documentation_guides")
    index = build_guides(tmp_path)
    (index.parent / "orphan.md").write_text("# Orphan\n", encoding="utf-8")
    findings = check.check(index_path=index)
    assert any("not linked from README.md" in finding for finding in findings)


def test_link_into_an_archived_tree_is_reported(tmp_path):
    check = load_check("check_documentation_guides")
    index = build_guides(tmp_path)
    guide = index.parent / "guide.md"
    guide.write_text("# Guide\n\nSee [old](../archive/old.md).\n", encoding="utf-8")
    findings = check.check(index_path=index)
    assert any("links into an archived tree" in finding for finding in findings)


def test_checked_in_guides_are_current():
    check = load_check("check_documentation_guides")
    assert check.check() == []


def test_checked_in_canonical_index_is_current():
    check = load_check("check_documentation_guides")
    assert check.check_canonical_index() == []


def test_broken_canonical_index_link_is_reported(tmp_path):
    check = load_check("check_documentation_guides")
    docs = tmp_path / "docs"
    (docs / "guides").mkdir(parents=True)
    (docs / "guides" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    index = docs / "UDOS_DOCUMENTATION.md"
    index.write_text(
        "# uDos Documentation\n\nSee [the guide](guides/guide.md) and "
        "[a missing page](guides/missing.md).\n",
        encoding="utf-8",
    )
    findings = check.check_canonical_index(index_path=index)
    assert any("broken link to guides/missing.md" in finding for finding in findings)


def build_canonical_index(tmp_path: Path, listed: tuple[str, ...]):
    docs = tmp_path / "docs"
    (docs / "guides").mkdir(parents=True)
    for name in listed:
        (docs / "guides" / name).write_text("# Guide\n", encoding="utf-8")
    index = docs / "UDOS_DOCUMENTATION.md"
    links = "\n".join(f"- [g](guides/{name})" for name in listed)
    index.write_text(f"# uDos Documentation\n\n{links}\n", encoding="utf-8")
    return index


def test_environment_guides_listed_in_canonical_index_pass(tmp_path):
    check = load_check("check_documentation_guides")
    index = build_canonical_index(
        tmp_path,
        (
            "QUICKSTART.md",
            "INSTALL_MACOS.md",
            "RECOVERY.md",
            "OFFLINE_MODELS_APPS_AND_SKILLS.md",
        ),
    )
    assert check.check_canonical_index(index_path=index) == []


def test_unlisted_environment_guide_is_reported(tmp_path):
    check = load_check("check_documentation_guides")
    index = build_canonical_index(
        tmp_path,
        ("QUICKSTART.md", "INSTALL_MACOS.md", "RECOVERY.md"),
    )
    findings = check.check_canonical_index(index_path=index)
    assert any(
        "environment guide guides/OFFLINE_MODELS_APPS_AND_SKILLS.md "
        "is not listed in the canonical index" in finding
        for finding in findings
    )


def test_canonical_index_guide_outside_guides_is_reported(tmp_path):
    check = load_check("check_documentation_guides")
    docs = tmp_path / "docs"
    (docs / "guides").mkdir(parents=True)
    (docs / "elsewhere.md").write_text("# Elsewhere\n", encoding="utf-8")
    index = docs / "UDOS_DOCUMENTATION.md"
    index.write_text(
        "# uDos Documentation\n\nSee [a page](guides/../elsewhere.md).\n",
        encoding="utf-8",
    )
    findings = check.check_canonical_index(index_path=index)
    assert any("outside the guides directory" in finding for finding in findings)


# --- K08 re-verification: the offline guide must not drift from the catalogue ---

OFFLINE_GUIDE = ROOT / "docs" / "guides" / "OFFLINE_MODELS_APPS_AND_SKILLS.md"
CATALOGUE = ROOT / "config" / "app-catalogue.json"


def _catalogue_truth() -> dict:
    entries = json.loads(CATALOGUE.read_text(encoding="utf-8"))["entries"]
    return {
        "total": len(entries),
        "skills": sum(1 for e in entries if e.get("type") == "skill"),
        "reviewed_apps": sum(
            1 for e in entries
            if e.get("type") == "application" and e.get("review_status") == "reviewed"
        ),
        "discovered": sum(
            1 for e in entries
            if e.get("type") == "application"
            and e.get("review_status") == "discovered-unqualified"
        ),
        "with_execution": sum(1 for e in entries if "execution" in e),
        "models": sum(1 for e in entries if e.get("type") == "model"),
    }


def test_offline_guide_catalogue_counts_match_catalogue():
    """Guide counts are checked against config/app-catalogue.json, not trusted."""
    truth = _catalogue_truth()
    text = OFFLINE_GUIDE.read_text(encoding="utf-8")

    def numbers(pattern):
        return [int(n) for n in re.findall(pattern, text)]

    assert numbers(r"\((\d+) entries\)") == [truth["total"]]
    assert numbers(r"holds \*\*(\d+) entries\*\*") == [truth["total"]]
    assert numbers(r"Skills \((\d+) in the catalogue\)") == [truth["skills"]]
    assert numbers(r"The (\d+) catalogue skills") == [truth["skills"]]
    assert numbers(r"and (\d+) reviewed\nskills") == [truth["skills"]]
    assert numbers(r"\*\*(\d+) `discovered-unqualified`") == [truth["discovered"]]
    assert numbers(r"Those (\d+) entries exist") == [truth["discovered"]]


def test_offline_guide_execution_and_model_claims_match_catalogue():
    """Execution availability follows the catalogue, not a remembered count."""
    truth = _catalogue_truth()
    text = OFFLINE_GUIDE.read_text(encoding="utf-8")
    if truth["with_execution"]:
        assert "No reviewed app declares one yet" not in text
    else:
        assert "No reviewed app declares one yet" in text
    if truth["models"]:
        assert "empty (`[]`)" not in text
    else:
        assert "empty (`[]`)" in text


def test_setup_guides_use_current_feeds_label():
    """Beginner guides name the tab the UI shows (Feeds), never the retired ones."""
    for name in ("QUICKSTART.md", "CONNECT_ACCOUNTS_AND_SYNC.md", "RECOVERY.md"):
        text = (ROOT / "docs" / "guides" / name).read_text(encoding="utf-8")
        assert "Settings → Connections" not in text, name
        assert "Settings → Apps" not in text, name
        assert "Add Google account" not in text, name
        assert "Add Apple account" not in text, name
    canonical = (ROOT / "docs" / "UDOS_DOCUMENTATION.md").read_text(encoding="utf-8")
    assert "Choose Google or Apple in Settings → Apps" not in canonical
