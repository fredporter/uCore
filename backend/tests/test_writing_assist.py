"""Writing assistance: refuse to pretend a passthrough or an empty answer is work."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import writing_assist as w


def test_an_echoed_document_is_passthrough():
    assert w._is_passthrough(w.CANARY, w.CANARY) is True


def test_the_openrouter_key_comes_from_the_secret_store(monkeypatch):
    """Keys belong to Settings > Secret Store; the environment is not a second home."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-from-env")
    monkeypatch.delenv("UCORE_ALLOW_ENV_KEYS", raising=False)

    class Store:
        def get(self, name, actor=""):
            return "sk-from-store" if name == "OPENROUTER_API_KEY" else ""

    monkeypatch.setattr("app.secret.store.get_store", lambda: Store(), raising=False)

    assert w.openrouter_key() == "sk-from-store"


def test_the_environment_is_only_a_fallback_when_a_test_opts_in(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-from-env")

    def explode():
        raise RuntimeError("store unavailable")

    monkeypatch.setattr("app.secret.store.get_store", explode, raising=False)

    monkeypatch.delenv("UCORE_ALLOW_ENV_KEYS", raising=False)
    assert w.openrouter_key() == ""
    monkeypatch.setenv("UCORE_ALLOW_ENV_KEYS", "1")
def test_an_agent_resolves_to_a_capability_not_a_model(monkeypatch, tmp_path):
    """An agent that named a model would break every time the library changed."""
    agents_file = tmp_path / "agents.json"
    agents_file.write_text(json.dumps({"agents": {
        "writer": {"capability": "writing", "skills": ["prose_edit"]},
        "coder": {"capability": "code"},
    }}), encoding="utf-8")
    monkeypatch.setattr(w, "AGENTS_FILE", agents_file)
    monkeypatch.setattr(w, "policy", lambda: {"tasks": {
        "writing": {"prefer": ["ollama", "openrouter-deepseek"]},
        "code": {"prefer": ["openrouter-deepseek", "ollama"]},
    }})

    writer = w.agent_order("writer")
    coder = w.agent_order("coder")

    assert writer["capability"] == "writing"
    assert writer["order"] == ["ollama", "openrouter-deepseek"]
    assert writer["skills"] == ["prose_edit"]
    assert coder["order"] == ["openrouter-deepseek", "ollama"]


def test_an_unknown_agent_is_refused(monkeypatch, tmp_path):
    agents_file = tmp_path / "agents.json"
    agents_file.write_text(json.dumps({"agents": {}}), encoding="utf-8")
    monkeypatch.setattr(w, "AGENTS_FILE", agents_file)

    with pytest.raises(ValueError, match="unknown agent"):
        w.agent_order("ghost")


def test_the_shipped_config_is_found_relative_to_the_code():
    """A ~/Code path resolved only on the author's machine, so CI read an empty policy."""
    source = Path(w.__file__).resolve().parents[3]

    assert source in w.AGENTS_FILE.parents
    assert source in w.POLICY_FILE.parents
    assert "writer" in w.agents()


def test_the_shipped_agents_all_name_a_capability():
    """The shipped config is data, so it is checked: a model id here would be a bug."""
    shipped = w.agents()
    assert "writer" in shipped
    for name, definition in shipped.items():
        assert definition.get("capability"), f"{name} names no capability"
        assert "model" not in definition, f"{name} names a model"


def test_a_free_tier_is_a_candidate_list_from_policy(monkeypatch):
    assert w.openrouter_key() == "sk-from-env"


def test_a_free_tier_is_a_candidate_list_from_policy(monkeypatch):
    """Free routes rotate and some answer with an empty body, so a tier is a list."""
    monkeypatch.setattr(w, "policy", lambda: {"openrouter": {"models": {
        "free": ["openrouter/free", "google/gemma-4-26b-a4b-it:free"],
        "deepseek": "deepseek/deepseek-chat",
    }}})

    assert w.openrouter_candidates("openrouter-free") == [
        "openrouter/free", "google/gemma-4-26b-a4b-it:free",
    ]
    assert w.openrouter_candidates("openrouter-deepseek") == ["deepseek/deepseek-chat"]
    # An explicit model pins exactly one, whatever the policy says.
    assert w.openrouter_candidates("openrouter:meta/llama-3:free") == ["meta/llama-3:free"]


@pytest.mark.asyncio
async def test_a_dead_free_route_falls_through_to_the_next_candidate(monkeypatch):
    """openrouter/free answered with an empty body and a 429 on the day this was written."""
    seen: list[str] = []
    bodies = {"openrouter/free": "", "google/gemma-4-26b-a4b-it:free": "",
              "nvidia/nemotron-3.5-lightning:free": "Rewritten prose."}

    class Response:
        status = 200

        def __init__(self, body):
            self.body = body

        async def text(self):
            return json.dumps({"choices": [{"message": {"content": self.body}}]})

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class Session:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def post(self, url, json=None, headers=None):  # noqa: A002 - mirrors aiohttp
            model = json["model"]
            seen.append(model)
            return Response(bodies.get(model, ""))

    monkeypatch.setattr(w, "openrouter_key", lambda: "sk-test")
    monkeypatch.setattr(w, "policy", lambda: {"openrouter": {"models": {
        "free": ["openrouter/free", "google/gemma-4-26b-a4b-it:free",
                 "nvidia/nemotron-3.5-lightning:free"],
    }}})
    monkeypatch.setattr(w.aiohttp, "ClientSession", Session)

    text = await w._openrouter("openrouter-free", "prompt")

    assert text == "Rewritten prose."
    assert seen == ["openrouter/free", "google/gemma-4-26b-a4b-it:free",
                    "nvidia/nemotron-3.5-lightning:free"]


@pytest.mark.asyncio
async def test_every_dead_candidate_is_named_when_the_tier_fails(monkeypatch):
    class Response:
        status = 200
        body = ""

        async def text(self):
            return json.dumps({"choices": [{"message": {"content": ""}}]})

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class Session:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def post(self, url, json=None, headers=None):  # noqa: A002 - mirrors aiohttp
            return Response()

    monkeypatch.setattr(w, "openrouter_key", lambda: "sk-test")
    monkeypatch.setattr(w, "policy", lambda: {"openrouter": {"models": {
        "free": ["openrouter/free", "google/gemma-4-26b-a4b-it:free"],
    }}})
    monkeypatch.setattr(w.aiohttp, "ClientSession", Session)

    with pytest.raises(w.WritingUnavailable) as caught:
        await w._openrouter("openrouter-free", "prompt")

    assert "openrouter/free: empty body" in str(caught.value)
    assert "google/gemma-4-26b-a4b-it:free: empty body" in str(caught.value)


@pytest.mark.asyncio
async def test_openrouter_without_a_key_names_the_secret_store(monkeypatch):
    monkeypatch.setattr(w, "openrouter_key", lambda: "")

    with pytest.raises(w.WritingUnavailable) as caught:
        await w._openrouter("openrouter-free", "prompt")

    assert "Settings > Secret Store" in str(caught.value)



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
    async def empty(prompt, *, max_tokens=400, attempts=2, model=""):
        return ""

    monkeypatch.setattr(w, "_ollama_generate", empty)

    with pytest.raises(w.WritingUnavailable):
        await w.assist("some text", mode="summarise", backend="ollama")


@pytest.mark.asyncio
async def test_a_backend_that_returns_the_input_is_not_success(monkeypatch):
    async def echo(prompt, *, max_tokens=400, attempts=2, model=""):
        return "The scheduler collects receipts every night."

    monkeypatch.setattr(w, "_ollama_generate", echo)

    with pytest.raises(w.WritingUnavailable):
        await w.assist("The scheduler collects receipts every night.", mode="summarise",
                       backend="ollama")


@pytest.mark.asyncio
async def test_a_real_answer_comes_back_with_its_provenance(monkeypatch):
    async def answer(prompt, *, max_tokens=400, attempts=2, model=""):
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

    async def answer(prompt, *, max_tokens=400, attempts=2, model=""):
        return "A genuine summary of the canary text."

    monkeypatch.setattr(w, "backends", probe)
    monkeypatch.setattr(w, "_ollama_generate", answer)

    result = await w.assist(w.CANARY, mode="summarise")

    assert result["backend"] == "ollama"
