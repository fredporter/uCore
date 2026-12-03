"""Writing skills: proposals land beside the document, never on canon."""
from __future__ import annotations

import pytest

from app.services import writing_assist
from app.skills.builtin.prose_edit import ProseEdit
from app.skills.builtin.prose_summarise import ProseSummarise


@pytest.fixture()
def doc(tmp_path):
    root = tmp_path / "Vault" / "Sandbox"
    root.mkdir(parents=True)
    path = root / "note.md"
    path.write_text("# Note\n\nThe the pipe is broken and nobody owns it.\n", encoding="utf-8")
    return path


@pytest.fixture()
def good_backend(monkeypatch):
    async def probe(url=None):
        return {"backends": {"ollama": {"available": True, "generating": True}},
                "preferred": "ollama"}

    async def ready(url=None):
        # The skill asks the gateway before it writes anything; without this the tests
        # needed a live Apple Intelligence daemon and failed on every runner.
        return {"available": True, "url": "fixture", "capabilities": ["rewrite"]}

    async def answer(prompt, *, max_tokens=400, attempts=2, model=""):
        return "The pipe is broken and its ownership is unclear."

    monkeypatch.setattr(writing_assist, "backends", probe)
    monkeypatch.setattr(writing_assist, "available", ready)
    monkeypatch.setattr(writing_assist, "_ollama_generate", answer)


@pytest.mark.asyncio
async def test_a_proposal_is_written_beside_the_document(doc, good_backend):
    result = await ProseEdit().run(path=str(doc), mode="rewrite")

    proposal = doc.with_suffix(".proposed.md")
    assert result["success"] is True
    assert result["applied"] is False
    assert proposal.is_file()
    assert "ownership" in proposal.read_text(encoding="utf-8")
    # The original is untouched until someone asks for it.
    assert "The the pipe" in doc.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_apply_keeps_a_copy_of_the_original(doc, good_backend):
    result = await ProseEdit().run(path=str(doc), mode="rewrite", apply=True)

    assert result["applied"] is True
    assert doc.with_suffix(".orig.md").is_file()
    assert "ownership" in doc.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_canon_is_refused_even_though_it_is_under_public(
    doc, good_backend, tmp_path, monkeypatch
):
    """Public is an allowed root and canon lives inside it: the guard must be specific."""
    canon = tmp_path / "Public" / "global-knowledge" / "tech"
    canon.mkdir(parents=True)
    monkeypatch.setenv("UDOS_CANON_ROOT", str(tmp_path / "Public" / "global-knowledge"))
    target = canon / "README.md"
    target.write_text("# Canon\n\nSome canon text.\n", encoding="utf-8")

    result = await ProseEdit().run(path=str(target))

    assert result["success"] is False
    assert "canon" in result["error"].lower()
    assert not (canon / "README.proposed.md").exists()


@pytest.mark.asyncio
async def test_a_missing_document_is_refused(tmp_path, good_backend):
    result = await ProseEdit().run(path=str(tmp_path / "Vault" / "absent.md"))

    assert result["success"] is False
    assert "no such document" in result["error"]


@pytest.mark.asyncio
async def test_dry_run_writes_nothing(doc, good_backend):
    result = await ProseEdit().run(path=str(doc), mode="rewrite", dry_run=True)

    assert result["success"] is True
    assert result["applied"] is False
    assert not doc.with_suffix(".proposed.md").exists()


@pytest.mark.asyncio
async def test_summarise_returns_text_and_writes_nothing(doc, good_backend):
    result = await ProseSummarise().run(path=str(doc), style="concise")

    assert result["success"] is True
    assert result["summary"]
    assert not doc.with_suffix(".proposed.md").exists()


@pytest.mark.asyncio
async def test_no_backend_means_a_clear_failure_not_an_empty_success(doc, monkeypatch):
    async def unavailable(url=None):
        return {"backends": {"ollama": {"available": False, "generating": False}},
                "preferred": ""}

    monkeypatch.setattr(writing_assist, "backends", unavailable)

    result = await ProseSummarise().run(path=str(doc))

    assert result["success"] is False
    assert "error" in result
