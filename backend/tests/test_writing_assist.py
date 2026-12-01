"""Writing assistance: refuse to pretend a passthrough or an empty answer is work."""
from __future__ import annotations

import pytest

from app.services import writing_assist as w


def test_an_echoed_document_is_passthrough():
    assert w._is_passthrough(w.CANARY, w.CANARY) is True


def test_an_echo_with_an_ellipsis_is_still_passthrough():
    """The Apple gateway returns the input plus '...' and calls it a summary."""
    assert w._is_passthrough(w.CANARY + "...", w.CANARY) is True


def test_a_summary_that_starts_with_the_source_words_is_not_passthrough():
    """A good summary often opens with the source's own words; that is not an echo."""
    summary = "The scheduler collects receipts every night, and a missing night delays it."

    assert w._is_passthrough(summary, w.CANARY) is False


def test_empty_output_is_passthrough():
    assert w._is_passthrough("", w.CANARY) is True


def test_input_over_the_limit_is_truncated_and_says_so():
    bounded, truncated = w._bounded("x" * (w.MAX_INPUT + 10))

    assert truncated is True
    assert len(bounded) == w.MAX_INPUT


def test_input_under_the_limit_is_untouched():
    bounded, truncated = w._bounded("short")

    assert truncated is False
    assert bounded == "short"


@pytest.mark.asyncio
async def test_empty_text_is_refused():
    with pytest.raises(ValueError):
        await w.assist("   ")


@pytest.mark.asyncio
async def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        await w.assist("some text", mode="improve")


@pytest.mark.asyncio
async def test_a_backend_that_returns_nothing_is_not_success(monkeypatch):
    async def empty(prompt, *, max_tokens=400, attempts=2):
        return ""

    monkeypatch.setattr(w, "_ollama_generate", empty)

    with pytest.raises(w.WritingUnavailable):
        await w.assist("some text", mode="summarise", backend="ollama")


@pytest.mark.asyncio
async def test_a_backend_that_returns_the_input_is_not_success(monkeypatch):
    async def echo(prompt, *, max_tokens=400, attempts=2):
        return "The scheduler collects receipts every night."

    monkeypatch.setattr(w, "_ollama_generate", echo)

    with pytest.raises(w.WritingUnavailable):
        await w.assist("The scheduler collects receipts every night.", mode="summarise",
                       backend="ollama")


@pytest.mark.asyncio
async def test_a_real_answer_comes_back_with_its_provenance(monkeypatch):
    async def answer(prompt, *, max_tokens=400, attempts=2):
        return "Receipts are collected nightly, and a missed night delays the cutover."

    monkeypatch.setattr(w, "_ollama_generate", answer)

    result = await w.assist(w.CANARY, mode="summarise", backend="ollama")

    assert result["backend"] == "ollama"
    assert result["model"] == w.OLLAMA_MODEL
    assert result["passthrough"] is False
    assert result["output_chars"] > 0


@pytest.mark.asyncio
async def test_no_generating_backend_raises_and_names_them(monkeypatch):
    async def probe(url=None):
        return {
            "backends": {
                "apple-intelligence": {"available": True, "generating": False},
                "ollama": {"available": False, "generating": False, "detail": "refused"},
            },
            "preferred": "",
        }

    monkeypatch.setattr(w, "backends", probe)

    with pytest.raises(w.WritingUnavailable) as error:
        await w.assist("some text", mode="summarise")

    assert "apple-intelligence" in str(error.value)
    assert "ollama" in str(error.value)


@pytest.mark.asyncio
async def test_ollama_is_preferred_when_apple_only_passes_text_through(monkeypatch):
    async def probe(url=None):
        return {
            "backends": {
                "apple-intelligence": {"available": True, "generating": False},
                "ollama": {"available": True, "generating": True},
            },
            "preferred": "ollama",
        }

    async def answer(prompt, *, max_tokens=400, attempts=2):
        return "A genuine summary of the canary text."

    monkeypatch.setattr(w, "backends", probe)
    monkeypatch.setattr(w, "_ollama_generate", answer)

    result = await w.assist(w.CANARY, mode="summarise")

    assert result["backend"] == "ollama"
