"""Knowledge doctrine linter: brand-as-subject, primitive routing, generated drift."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "scripts" / "knowledge_lint.py"
spec = importlib.util.spec_from_file_location("knowledge_lint", MODULE)
lint_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(lint_mod)


def write(root: Path, relative: str, body: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def doc(title: str, *, tags="[guide]", status="living", extra="", body=""):
    return (
        "---\n"
        f"title: {title}\n"
        f"tags: {tags}\n"
        f"status: {status}\n"
        f"{extra}"
        "---\n\n"
        f"# {title}\n\n{body}\n"
    )


def test_a_universal_procedure_passes(tmp_path):
    write(tmp_path, "tech/devices/revive.md", doc(
        "Revive any machine from pinned media",
        extra="doctrine: udos-procedure\n",
        body="Run `sonic scan`, then `sonic profile plan`, and restore from the depot.",
    ))

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is True
    assert report["errors"] == []


def test_brand_as_subject_is_rejected(tmp_path):
    write(tmp_path, "tech/iphone-setup.md", doc("How to set up your iPhone", body="Tap settings."))

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is False
    assert any("third-party product" in error for error in report["errors"])


def test_a_brand_used_as_an_example_is_allowed(tmp_path):
    write(tmp_path, "tech/devices/handheld.md", doc(
        "Capture data from any handheld over USB",
        extra="doctrine: udos-procedure\n",
        body="This universal procedure was tested with an iPhone as an example. Use sonic scan first.",
    ))

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is True


def test_a_declared_procedure_must_name_a_primitive(tmp_path):
    write(tmp_path, "tech/devices/vague.md", doc(
        "Revive a machine",
        extra="doctrine: udos-procedure\n",
        body="Just plug it in and hope.",
    ))

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is False
    assert any("names no uDos primitive" in error for error in report["errors"])


def test_content_knowledge_needs_no_primitive(tmp_path):
    """Water, food and medicine are universal without naming software."""
    write(tmp_path, "water/rainwater.md", doc("Collect rainwater anywhere", body="Use a clean tarp."))

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is True


def test_stale_generated_document_is_an_error(tmp_path):
    dataset = write(tmp_path, "datasets/caps.json", '{"records": []}\n')
    write(tmp_path, "tech/devices/generated.md", doc(
        "Device capabilities",
        status="generated",
        extra="generated: true\nsource_dataset: datasets/caps.json\nsource_digest: sha256:deadbeef\n",
        body="table",
    ))
    dataset.write_text('{"records": [1]}\n', encoding="utf-8")

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is False
    assert any("stale generated document" in error for error in report["errors"])


def test_generated_document_with_a_matching_digest_passes(tmp_path):
    import hashlib

    data = '{"records": []}\n'
    write(tmp_path, "datasets/caps.json", data)
    digest = hashlib.sha256(data.encode()).hexdigest()
    write(tmp_path, "tech/devices/generated.md", doc(
        "Device capabilities",
        status="generated",
        extra=f"generated: true\nsource_dataset: datasets/caps.json\nsource_digest: sha256:{digest}\n",
        body="table",
    ))

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is True


def test_reference_material_is_exempt_from_doctrine(tmp_path):
    write(tmp_path, "references/iphone-manual.md", doc(
        "iPhone quick start", status="reference", body="Tap settings."
    ))

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is True


def test_missing_front_matter_is_a_warning_not_an_error(tmp_path):
    write(tmp_path, "water/notes.md", "# Collect rainwater\n\nUse a tarp.\n")

    report = lint_mod.lint(tmp_path)

    assert report["ok"] is True
    assert report["warnings"]


def test_the_real_corpus_passes(tmp_path):
    """The shipped corpus must satisfy the doctrine: no errors, hygiene tolerated."""
    root = Path("~/Code/global-knowledge").expanduser()
    if not root.is_dir():
        import pytest

        pytest.skip("global-knowledge is not present")

    report = lint_mod.lint(root)

    assert report["ok"] is True, json.dumps(report["errors"][:5], indent=1)
    assert report["documents"] > 200
