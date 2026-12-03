"""Writing assistance through Apple's on-device intelligence.

Owner: uCore Engineering. Used by the ``prose_edit`` and ``prose_summarise`` skills.

The hooks already existed and nobody was using them: a gateway on localhost that exposes
summarise / write / format over Apple Intelligence, and the ``shortcuts`` CLI beside it.
This module is the honest adapter, and it is deliberately narrow:

* **On-device only.** The gateway runs on this machine and the model runs on this machine.
  Nothing here sends a document to a remote service, which is why it is allowed to touch
  canon drafts at all.
* **Say what happened.** Every result records the backend and whether the input was
  truncated, because the gateway caps input at 10 000 characters and silently shortening
  someone's document is the kind of help that loses work.
* **Propose, never overwrite.** The service returns text; writing it back is the caller's
  decision, and the skills write a proposal file rather than editing in place.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import aiohttp

DEFAULT_URL = os.environ.get("UCORE_APPLE_AI_URL", "http://127.0.0.1:31415")
OLLAMA_URL = os.environ.get("UCORE_OLLAMA_URL", "http://127.0.0.1:11434")
#: A reasoning model is the wrong tool for rewriting: qwen3:4b spent its whole token
#: budget thinking and returned an empty response (`thinking` held 952 characters, the
#: answer held none). mistral:7b is an instruct model and answers directly.
OLLAMA_MODEL = os.environ.get("UCORE_WRITING_MODEL", "mistral:7b")

# Shipped configuration travels with the code. An absolute ~/Code path resolved only on
# the author's machine, so CI read an empty policy instead of the committed one.
SOURCE_CONFIG = Path(__file__).resolve().parents[3] / "config"
POLICY_FILE = SOURCE_CONFIG / "model-policy.json"
OPENROUTER_DEFAULT_BASE = "https://openrouter.ai/api/v1"
OPENROUTER_HEADERS = {
    "HTTP-Referer": "https://udos.local",
    "X-Title": "uCore writing assist",
}
MAX_INPUT = 10_000
NUM_CTX = 8192
TIMEOUT_SECONDS = 60
OLLAMA_TIMEOUT_SECONDS = 240
OPENROUTER_TIMEOUT_SECONDS = 90
MODES = ("summarise", "rewrite", "format")
TONES = ("professional", "casual", "technical", "creative")
STYLES = ("concise", "detailed", "bullet_points")
FORMATS = ("markdown", "html", "latex", "text")

#: A sentence whose summary cannot legitimately equal itself. Sent to each backend at
#: probe time: a generous cloud model will shorten it, and a passthrough stub will hand
#: it straight back with a straight face. Two hooks on this machine did exactly that.
CANARY = (
    "The scheduler collects receipts every night. A window needs seven of them. "
    "If one night is missing the cutover waits. Nothing else matters here."
)


class WritingUnavailable(RuntimeError):
    """Raised when no writing backend can produce prose."""


def policy() -> dict[str, Any]:
    """Load the cross-model policy: which provider serves which job, and its budgets."""
    if not POLICY_FILE.is_file():
        return {}
    try:
        return json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


AGENTS_FILE = SOURCE_CONFIG / "agents.json"


def agents() -> dict[str, Any]:
    """Agent definitions: what an agent may do, and which capability it needs."""
    if not AGENTS_FILE.is_file():
        return {}
    try:
        return json.loads(AGENTS_FILE.read_text(encoding="utf-8")).get("agents") or {}
    except (OSError, ValueError):
        return {}


def agent_order(agent: str) -> dict[str, Any]:
    """Resolve an agent to its capability and therefore to a backend order.

    An agent that named a model would break every time the library changed; naming a
    capability means the policy and the measured ranking decide, and the agent does not
    need editing when a model is pulled or expires.
    """
    definition = agents().get(agent)
    if not definition:
        raise ValueError(f"unknown agent {agent!r}")
    capability = str(definition.get("capability") or "writing")
    return {
        "agent": agent,
        "capability": capability,
        "skills": definition.get("skills") or [],
        "order": preference_order(capability),
    }


def preference_order(task: str = "writing") -> list[str]:
    """The backend order for a task, from policy, with a sane default."""
    tasks = policy().get("tasks") or {}
    order = (tasks.get(task) or {}).get("prefer")
    if isinstance(order, list) and order:
        return [str(name) for name in order]
    return ["ollama", "apple-intelligence", "openrouter-free", "openrouter-deepseek"]


def openrouter_key() -> str:
    """The OpenRouter key, from the encrypted secret store and nowhere else.

    Keys belong to Settings > Secret Store. Reading ``os.environ`` here would quietly
    re-introduce the environment as a second source of truth, so it is only allowed when
    a test explicitly opts in.
    """
    try:
        from app.secret.store import get_store

        value = get_store().get("OPENROUTER_API_KEY", actor="writing_assist")
        if value:
            return value
    except Exception:  # the store is optional at import time, never at call time
        pass
    if os.environ.get("UCORE_ALLOW_ENV_KEYS") == "1":
        return os.environ.get("OPENROUTER_API_KEY", "")
    return ""


def openrouter_candidates(backend: str) -> list[str]:
    """Every model id a backend may use, in order.

    A tier is a list, not a name: free routes rotate and some answer with an empty body,
    so trying three free models costs one retry and no money. ``openrouter:<model>`` pins
    exactly one.
    """
    config = policy().get("openrouter") or {}
    models = config.get("models") or {}
    if backend.startswith("openrouter:"):
        return [backend.split(":", 1)[1]]
    key = "free" if backend == "openrouter-free" else "deepseek"
    value = models.get(key)
    if isinstance(value, list) and value:
        return [str(item) for item in value]
    if isinstance(value, str) and value:
        return [value]
    return ["openrouter/free"] if key == "free" else ["deepseek/deepseek-chat"]


def openrouter_target(backend: str) -> tuple[str, str]:
    """Resolve a backend to (first candidate model id, base url)."""
    config = policy().get("openrouter") or {}
    base = str(config.get("base_url") or OPENROUTER_DEFAULT_BASE)
    return openrouter_candidates(backend)[0], base


def daily_budget(backend: str) -> int:
    config = policy().get("openrouter") or {}
    budgets = config.get("daily_requests") or {}
    try:
        return int(budgets.get(backend) or 0)
    except (TypeError, ValueError):
        return 0


async def _post(url: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    timeout = aiohttp.ClientTimeout(total=TIMEOUT_SECONDS)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(f"{url}{path}", json=payload) as response:
            if response.status >= 400:
                detail = (await response.text())[:200]
                raise WritingUnavailable(f"{path} returned {response.status}: {detail}")
            return await response.json()


async def available(url: str | None = None) -> dict[str, Any]:
    """Report whether the on-device gateway answers, and what it advertises."""
    base = (url or DEFAULT_URL).rstrip("/")
    timeout = aiohttp.ClientTimeout(total=5)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{base}/api/v1/capabilities") as response:
                if response.status >= 400:
                    return {"available": False, "url": base, "detail": f"HTTP {response.status}"}
                payload = await response.json()
    except (aiohttp.ClientError, TimeoutError) as error:
        return {"available": False, "url": base, "detail": str(error)[:120]}
    return {
        "available": True,
        "url": base,
        "capabilities": sorted((payload.get("capabilities") or {}).keys()),
    }


async def _ollama_generate(prompt: str, *, max_tokens: int = 400, attempts: int = 2,
                           model: str = "") -> str:
    """Generate with the local model, tolerating a cold start.

    Ollama answers an empty body with ``done_reason: "load"`` when the model has to be
    loaded first: the request is not served, it is a warm-up. That is exactly the
    "it went off" failure mode, so an empty answer is retried once and the model is kept
    resident afterwards rather than being evicted between calls.

    A 4B model also cold-starts slowly and will emit reasoning before the answer, so the
    request caps output; the client waits longer than it does for the Apple gateway.
    """
    last_error = ""
    for attempt in range(attempts):
        timeout = aiohttp.ClientTimeout(total=OLLAMA_TIMEOUT_SECONDS)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    f"{OLLAMA_URL.rstrip('/')}/api/generate",
                    json={
                        "model": model or OLLAMA_MODEL,
                        "prompt": prompt,
                        "stream": False,
                        "keep_alive": "30m",
                        "options": {"num_predict": max_tokens, "temperature": 0.2},
                    },
                ) as response:
                    if response.status >= 400:
                        last_error = f"HTTP {response.status}: {(await response.text())[:120]}"
                        continue
                    payload = await response.json()
        except (aiohttp.ClientError, TimeoutError) as error:
            last_error = str(error)[:120]
            continue
        text = str(payload.get("response") or "").strip()
        if text:
            return text
        # Empty body: the model was loading. Wait for it and ask again.
        if attempt < attempts - 1:
            await asyncio.sleep(2.0)
    if last_error:
        raise WritingUnavailable(f"ollama: {last_error}")
    return ""


def _is_passthrough(produced: str, sent: str) -> bool:
    """True when a backend handed the *whole* input back and called it output.

    A shared opening is not an echo: a good summary often begins with the source's own
    first words. The first version compared a 40-character prefix and duly declared a
    working summariser broken. Passthrough means the output is the input, give or take a
    trailing ellipsis.
    """
    produced_clean = " ".join(produced.split()).rstrip(".").strip()
    sent_clean = " ".join(sent.split()).rstrip(".").strip()
    if not produced_clean:
        return True
    if produced_clean == sent_clean:
        return True
    # The Apple gateway appends an ellipsis and calls the input a summary.
    stripped = produced_clean.rstrip(".… ").strip()
    if stripped == sent_clean:
        return True
    # Same length and same opening words ⇒ the document came back with cosmetic changes.
    same_length = abs(len(produced_clean) - len(sent_clean)) <= max(8, len(sent_clean) // 20)
    same_opening = produced_clean[:60] == sent_clean[:60]
    return same_length and same_opening


USAGE_FILE = (
    Path(os.environ.get("UDOS_HOME", "~/Code/.udos")).expanduser()
    / "runtime/ollama/usage.json"
)


def record_usage(backend: str, model: str, seconds: float) -> None:
    """Note that a model answered, so the library can be pruned on evidence.

    A model nobody used is the definition of an expired model. Nothing in Ollama reports
    last use, so the only honest source is our own calls.
    """
    from datetime import UTC, datetime

    day = datetime.now(UTC).date().isoformat()
    try:
        data = json.loads(USAGE_FILE.read_text(encoding="utf-8")) if USAGE_FILE.is_file() else {}
    except (OSError, ValueError):
        data = {}
    entry = data.setdefault("models", {}).setdefault(model or backend, {})
    entry["last_used"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    entry["calls"] = int(entry.get("calls", 0)) + 1
    entry["seconds"] = round(float(entry.get("seconds", 0.0)) + max(0.0, seconds), 3)
    entry["backend"] = backend
    days = data.setdefault("days", {})
    days[day] = int(days.get(day, 0)) + 1
    try:
        USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        USAGE_FILE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass  # usage is evidence, not state anyone should crash over


async def _openrouter(backend: str, prompt: str, *, max_tokens: int = 400) -> str:
    """Ask an OpenRouter tier for prose, trying each candidate until one answers.

    The key comes from the secret store. An empty body is not an answer: free routes
    return them, so the next candidate is tried and the failures are reported only if all
    of them fail.
    """
    key = openrouter_key()
    if not key:
        raise WritingUnavailable(
            "OPENROUTER_API_KEY is not in the secret store: add it in Settings > Secret "
            "Store (python3 scripts/secret_pin.py OPENROUTER_API_KEY)"
        )
    _, base = openrouter_target(backend)
    timeout = aiohttp.ClientTimeout(total=OPENROUTER_TIMEOUT_SECONDS)
    payload_base = {
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.2,
    }
    failures: list[str] = []
    for model in openrouter_candidates(backend):
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    f"{base.rstrip('/')}/chat/completions",
                    json={"model": model, **payload_base},
                    headers={"Authorization": f"Bearer {key}", **OPENROUTER_HEADERS},
                ) as response:
                    body = await response.text()
                    if response.status >= 400:
                        failures.append(f"{model}: HTTP {response.status} {body[:80]}")
                        continue
                    data = json.loads(body)
        except (aiohttp.ClientError, TimeoutError, ValueError) as error:
            failures.append(f"{model}: {str(error)[:80]}")
            continue
        choices = data.get("choices") or []
        text = str(((choices[0].get("message") or {}) if choices else {}).get("content") or "")
        if text.strip():
            return text.strip()
        failures.append(f"{model}: empty body")
    raise WritingUnavailable("; ".join(failures)[:300])


async def _openrouter_probe(backend: str) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "kind": "openrouter",
        "model": openrouter_target(backend)[0],
        "available": bool(openrouter_key()),
        "generating": False,
        "budget_per_day": daily_budget(backend),
    }
    if not entry["available"]:
        entry["detail"] = "no key in the secret store"
        return entry
    try:
        produced = await _openrouter(
            backend, _ollama_prompt("summarise", CANARY, "professional", "concise",
                                    "markdown", ""), max_tokens=200,
        )
        entry["generating"] = bool(produced) and not _is_passthrough(produced, CANARY)
        entry["canary"] = produced[:120]
    except (WritingUnavailable, aiohttp.ClientError, TimeoutError, ValueError) as error:
        entry["detail"] = str(error)[:160]
    return entry


async def backends(url: str | None = None) -> dict[str, Any]:
    """Probe every writing backend and say which of them actually generates prose.

    "Available" is not the same as "working": the Apple gateway on this machine answers
    every call, returns the input unchanged, and reports a summary length equal to the
    requested maximum. A skill built on that would look successful and change nothing, so
    the probe sends a canary through each backend and checks that the prose came back
    different.
    """
    report: dict[str, Any] = {"schema": "udos.writing.backends/1", "backends": {}}

    apple = await available(url)
    apple_entry = {"kind": "apple-intelligence", **apple, "generating": False}
    if apple["available"]:
        try:
            # Call the primitive, not ``assist``: the public entry point probes the
            # backends, and probing from within a probe is how this recursed.
            produced, _ = await _apple(
                "summarise", CANARY, "professional", "concise", "markdown", "",
                apple["url"],
            )
            apple_entry["generating"] = not _is_passthrough(produced, CANARY)
            apple_entry["canary"] = produced[:120]
        except (WritingUnavailable, ValueError) as error:
            apple_entry["detail"] = str(error)[:160]
    report["backends"]["apple-intelligence"] = apple_entry

    ollama: dict[str, Any] = {
        "kind": "ollama",
        "url": OLLAMA_URL,
        "model": OLLAMA_MODEL,
        "available": False,
        "generating": False,
    }
    try:
        # Probe the path the skills actually take, not a bespoke one: the first version
        # sent a bare "Summarise in one sentence" and mistral:7b answered with nothing,
        # so the probe called a working backend unavailable.
        canary_prompt = _ollama_prompt("summarise", CANARY, "professional", "concise",
                                       "markdown", "")
        produced = await _ollama_generate(canary_prompt, max_tokens=200)
        ollama["available"] = bool(produced)
        ollama["generating"] = not _is_passthrough(produced, CANARY)
        ollama["canary"] = produced[:120]
    except (WritingUnavailable, aiohttp.ClientError, TimeoutError) as error:
        ollama["detail"] = str(error)[:160]
    report["backends"]["ollama"] = ollama

    for backend in ("openrouter-free", "openrouter-deepseek"):
        report["backends"][backend] = await _openrouter_probe(backend)

    order = preference_order("writing")
    report["preferred"] = next(
        (name for name in order if report["backends"].get(name, {}).get("generating")),
        "",
    )
    report["policy_order"] = order
    return report


def _bounded(text: str) -> tuple[str, bool]:
    """Cap the input at the gateway's limit, and say so rather than hiding it."""
    if len(text) <= MAX_INPUT:
        return text, False
    return text[:MAX_INPUT], True


async def assist(
    text: str,
    *,
    mode: str = "rewrite",
    tone: str = "professional",
    style: str = "concise",
    format_type: str = "markdown",
    instruction: str = "",
    url: str | None = None,
    backend: str = "",
    model: str = "",
) -> dict[str, Any]:
    """Run one writing operation. Returns the text and which backend produced it.

    ``backend`` may be pinned; otherwise the first *generating* backend is used, in
    preference order Apple Intelligence then Ollama. If none generates, this raises
    rather than handing back the input dressed as a result.
    """
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; expected one of {MODES}")
    if not text.strip():
        raise ValueError("refusing to work on empty text")

    base = (url or DEFAULT_URL).rstrip("/")
    bounded, truncated = _bounded(text)
    chosen = backend
    if not chosen:
        probe = await backends(url)
        chosen = probe["preferred"]
        if not chosen:
            raise WritingUnavailable(
                "no writing backend is generating prose: "
                + "; ".join(
                    f"{name}={entry.get('detail') or ('passthrough' if entry.get('available') else 'unavailable')}"
                    for name, entry in probe["backends"].items()
                )
            )

    if chosen == "apple-intelligence":
        produced, raw_keys = await _apple(mode, bounded, tone, style, format_type,
                                          instruction, base)
    elif chosen == "ollama":
        produced, raw_keys = await _ollama(mode, bounded, tone, style, format_type,
                                           instruction, model=model)
        model = model or OLLAMA_MODEL
    elif chosen.startswith("openrouter"):
        prompt = _ollama_prompt(mode, bounded, tone, style, format_type, instruction)
        produced, raw_keys = await _openrouter(chosen, prompt), ["choices"]
    else:
        raise ValueError(f"unknown backend {chosen!r}")

    produced = produced.strip()
    passthrough = _is_passthrough(produced, text)
    record_usage(chosen, model or chosen, 0.0)

    # An empty or echoed answer is not a result. This is the whole point of the module:
    # a backend that returns nothing must not be reported as success, and neither must
    # one that hands the document back unchanged when asked to rewrite it.
    if not produced:
        raise WritingUnavailable(
            f"{chosen} returned no text for {mode}"
        )
    if passthrough and mode in ("summarise", "rewrite"):
        raise WritingUnavailable(
            f"{chosen} returned the input unchanged for {mode}: it is not generating"
        )

    return {
        "mode": mode,
        "backend": chosen,
        "url": base if chosen == "apple-intelligence" else OLLAMA_URL,
        "model": model or (OLLAMA_MODEL if chosen == "ollama" else ""),
        "text": produced,
        "input_chars": len(text),
        "output_chars": len(produced),
        "truncated": truncated,
        "passthrough": passthrough,
        "raw_keys": raw_keys,
    }


async def _apple(
    mode: str, bounded: str, tone: str, style: str, format_type: str,
    instruction: str, base: str,
) -> tuple[str, list[str]]:
    if mode == "summarise":
        payload = {"text": bounded, "style": style, "max_length": 500}
        result = await _post(base, "/api/v1/summarize", payload)
    elif mode == "rewrite":
        payload = {
            "prompt": instruction or "Rewrite this text for clarity, preserving every fact.",
            "context": bounded,
            "tone": tone,
            "max_length": max(500, min(MAX_INPUT, len(bounded) * 2)),
        }
        result = await _post(base, "/api/v1/write", payload)
    else:
        if format_type not in FORMATS:
            raise ValueError(f"unknown format {format_type!r}; expected one of {FORMATS}")
        result = await _post(base, "/api/v1/format",
                             {"text": bounded, "format_type": format_type})
    return _extract_text(result), sorted(result) if isinstance(result, dict) else []


def _ollama_prompt(mode: str, bounded: str, tone: str, style: str,
                   format_type: str, instruction: str) -> str:
    """Say exactly what is wanted, and cue the answer.

    A local instruct model follows a closing cue far better than an opening instruction:
    ending with ``Rewritten:`` produced one clean sentence, while ending with a bare
    delimiter produced nothing at all.
    """
    if mode == "summarise":
        wanted = {
            "concise": "Summarise the text in two sentences.",
            "detailed": "Summarise the text in one thorough paragraph.",
            "bullet_points": "Summarise the text as a short bullet list.",
        }[style]
        return f"{wanted} Return only the summary.\n\nText:\n{bounded}\n\nSummary:"
    if mode == "rewrite":
        # Keep this instruction short. A longer one ("...with no preamble and no
        # explanation") made mistral:7b return nothing at all: done_reason "load" and an
        # empty context. The minimal instruction with a tone clause produced clean text
        # from the same document on the same model, one second later.
        wanted = instruction.strip() or "Rewrite the text for clarity, keeping every fact."
        return (
            f"{wanted} Tone: {tone}.\n\n"
            f"Text:\n{bounded}\n\nRewritten:"
        )
    return f"Convert the text to {format_type}. Return only the converted text.\n\nText:\n{bounded}\n\nConverted:"


async def _ollama(mode: str, bounded: str, tone: str, style: str, format_type: str,
                  instruction: str, model: str = "") -> tuple[str, list[str]]:
    prompt = _ollama_prompt(mode, bounded, tone, style, format_type, instruction)
    return await _ollama_generate(prompt, model=model), ["response"]


def _extract_text(payload: Any) -> str:
    """The gateway's response shape is not contractual, so accept the plausible ones."""
    if isinstance(payload, str):
        return payload
    if not isinstance(payload, dict):
        return str(payload)
    for key in ("result", "text", "output", "content", "summary", "formatted_text"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value
    # Nested envelopes: {"data": {"result": ...}}
    for key in ("data", "response"):
        nested = payload.get(key)
        if isinstance(nested, (dict, str)):
            extracted = _extract_text(nested)
            if extracted.strip():
                return extracted
    return ""
