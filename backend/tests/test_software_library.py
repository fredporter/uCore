"""Software library: assembled from its sources, and it must not drift from them."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

GK = Path("~/Code/global-knowledge").expanduser()
BUILD = GK / "bin" / "build_software_library.py"
DOCS = GK / "bin" / "generate_library_docs.py"

#: CI checks out uCore alone, so a module that loads canon scripts must skip, not error.
pytestmark = pytest.mark.skipif(
    not BUILD.is_file(), reason="global-knowledge is not present in this checkout"
)


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_the_platforms_are_declared_not_discovered():
    """uCode, uCore, Sonic and uDos are the stack: they come from a curated block."""
    if not BUILD.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")
    build = load("build_software_library", BUILD)

    ids = {entry["id"] for entry in build.PLATFORMS}

    assert ids == {"udos", "ucore", "ucode", "sonic"}


def test_ucode_is_described_as_the_tech_stack():
    if not BUILD.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")
    build = load("build_software_library", BUILD)

    ucode = next(entry for entry in build.PLATFORMS if entry["id"] == "ucode")

    assert "tech stack" in ucode["summary"].casefold()


def test_ollama_models_come_from_the_managed_lane():
    if not BUILD.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")
    build = load("build_software_library", BUILD)

    models = [entry for entry in build.from_lanes() if entry["kind"] == "model"]

    assert models
    assert all(entry["status"] == "managed-lane" for entry in models)
    assert all(entry["source"]["ref"] == "ollama-models" for entry in models)


def test_depot_artifacts_are_marked_in_depot():
    if not BUILD.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")
    build = load("build_software_library", BUILD)

    artifacts = build.from_catalogue()

    assert artifacts
    assert all(entry["status"] == "in-depot" for entry in artifacts)


def test_bbc_basic_is_in_the_library_as_a_depot_artifact():
    """It was in the Depot but untracked; the library must show it as tracked."""
    if not BUILD.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")

    entries = json.loads((GK / "datasets" / "software-library.json").read_text(encoding="utf-8"))

    bbc = next(item for item in entries["entries"] if item["id"] == "bbcbasic-sdl-linux")
    assert bbc["status"] == "in-depot"
    assert bbc["digest"]


def test_the_checked_in_library_matches_its_sources():
    if not BUILD.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")
    build = load("build_software_library", BUILD)

    assert build.main.__name__ == "main"
    assert build.build() == json.loads(
        (GK / "datasets" / "software-library.json").read_text(encoding="utf-8")
    )


def test_every_entry_has_the_fields_the_doc_needs():
    if not BUILD.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")

    entries = json.loads(
        (GK / "datasets" / "software-library.json").read_text(encoding="utf-8")
    )["entries"]

    for entry in entries:
        assert entry["id"] and entry["kind"] and entry["title"]
        assert entry["status"] in ("in-repo", "in-depot", "managed-lane", "uCode-library")
        assert "source" in entry and "ref" in entry["source"]


def test_the_rendered_document_is_current():
    if not DOCS.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")
    docs = load("generate_library_docs", DOCS)

    dataset = json.loads((GK / "datasets" / "software-library.json").read_text(encoding="utf-8"))
    rendered = docs.render(dataset)

    assert "uCode is the tech stack" in rendered
    assert (GK / "tech" / "software-library.md").read_text(encoding="utf-8") == rendered
