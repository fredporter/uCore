import json

import httpx
import pytest

from app.services import local_assistant as service


def test_local_only_model_and_endpoint_boundaries(monkeypatch):
    for value in ['https://example.com', 'http://127.0.0.1:11434/other', 'http://user:password@localhost:11434']:
        monkeypatch.setattr(service.settings, 'ollama_base_url', value)
        with pytest.raises(ValueError):
            service.local_url()
    assert not service.is_local_chat({'name': 'nomic-embed-text:latest'})
    assert not service.is_local_chat({'name': 'model:latest', 'remote_host': 'https://example.com'})
    for value in ['../bad', 'https://example.com/model', 'model:cloud', 'model;command']:
        with pytest.raises(ValueError):
            service.validate_model_reference(value)
    service.validate_model_reference('example:4b')


@pytest.mark.asyncio
async def test_roundtable_is_sequential_local_preview_without_saving(monkeypatch):
    requests = []
    def respond(request):
        requests.append(request)
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': 'local:small', 'size': 123}]})
        data = json.loads(request.content)
        assert data['stream'] is False
        assert data['options']['num_predict'] == 512
        assert 'tools' not in data
        # Mock model omits sources/uncertainties/tokens: server must still
        # assemble the footer, record an honest citation check, and report
        # explicit null token counts rather than inventing numbers.
        return httpx.Response(200, json={'message': {'content': f'Draft {len(requests)}'}})
    original = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(service, 'reviewed_packs', lambda: [])
    state = await service.inventory()
    assert state['library'] == []
    assert state['models'][0]['name'] == 'local:small'
    assert state['storage']['owner'] == 'ollama'
    assert 'policy' in state and 'host_memory_bytes' in state
    result = await service.roundtable('Plan a garden', 'Source: my notes', 'local:small')
    assert [r['role'] for r in result['outputs']] == ['research', 'create', 'review']
    assert result['saved'] is False
    assert result['knowledge_layer'] == 'personal-proposal'
    assert result['deprecated'] is True
    assert len([r for r in requests if r.url.path == '/api/chat']) == 3
    # Server-assembled footer present even though the mock model omitted it.
    assert '## Sources' in result['content'] and 'Selected material' in result['content']
    assert '## Uncertainties and gaps' in result['content']
    assert result['citation_check'] == {
        'cited': [], 'unknown': [], 'uncited_sources': ['Selected material'],
    }
    assert result['tokens'] == [
        {'prompt_eval_count': None, 'eval_count': None},
    ] * 3
    assert result['sources'] == [{'label': 'Selected material', 'kind': 'material'}]
    with pytest.raises(ValueError):
        await service.roundtable('Goal', '', 'uninstalled:small')


@pytest.mark.asyncio
async def test_roundtable_runner_records_tokens_and_resumes(monkeypatch):
    """A05 subtask 1: run_passes records Ollama tokens, reports truncation,
    and resumes at the first missing pass from existing outputs."""
    calls = []

    def respond(request):
        calls.append(request)
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': 'local:small', 'size': 1}]})
        return httpx.Response(200, json={
            'message': {'content': 'Pass output [Garden Notes] and [Invented Source]'},
            'prompt_eval_count': 41, 'eval_count': 7,
        })

    original = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(service, 'reviewed_packs', lambda: [])
    sources = service.validate_roundtable_inputs(
        'Plan', 'project', sources=[{'label': 'Garden Notes', 'text': 'soil notes'}],
    )
    persisted = []
    async def on_pass(output):
        persisted.append(output['role'])

    outputs, receipt = await service.run_passes(
        goal='Plan', purpose='project', model='local:small', sources=sources,
        on_pass=on_pass,
        existing_outputs=[{'role': 'research', 'name': 'Researcher',
                           'content': 'Evidence gap: rain timing unknown'}],
    )
    assert [o['role'] for o in outputs] == ['research', 'create', 'review']
    # Resume: only the two missing passes called the model.
    assert len([c for c in calls if c.url.path == '/api/chat']) == 2
    assert persisted == ['create', 'review']
    assert receipt['tokens'][1] == {'prompt_eval_count': 41, 'eval_count': 7}
    assert receipt['citation_check']['cited'] == ['Garden Notes']
    assert receipt['citation_check']['unknown'] == ['Invented Source']
    assert '## Sources' in receipt['final_content']
    assert 'Evidence gap: rain timing unknown' in receipt['final_content']


def test_ucode_grounding_caps_and_surfaces_inventory(monkeypatch):
    """Subtask 0: no validator exists; payload is capped and the companion
    inventory (bridges/unavailable) is surfaced honestly."""
    import app.extensions.adapters.ucode_runtime_adapter as adapter

    big = {'capability_inventory': {'registered_bridges': [], 'unavailable_integrations': ['vault', 'workflow']},
           'blob': 'x' * (service.UCODE_REFERENCE_MAX_CHARS + 100)}
    monkeypatch.setattr(adapter, '_resolve_callable', lambda _p: (lambda: big))
    fragment, receipt = service.ucode_grounding()
    assert receipt['truncated'] is True
    assert receipt['injected_chars'] <= service.UCODE_REFERENCE_MAX_CHARS
    assert receipt['registered_bridges'] == []
    assert receipt['unavailable_integrations'] == ['vault', 'workflow']
    assert receipt['validation'] == 'not-run' and receipt['validator'] is None
    assert 'draft only' in fragment and 'truncated for this bounded pass' in fragment


@pytest.mark.asyncio
async def test_chat_uses_installed_local_model_and_conversation(monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": "remote:cloud"}, {"name": "local:small"},
            ]})
        return httpx.Response(200, json={"message": {"content": "A local reply"}})

    original = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kwargs: original(
        transport=httpx.MockTransport(respond), **kwargs,
    ))
    turns = [{"role": "user", "content": "Help me plan a garden."}]
    reply = await service.chat(turns)
    assert reply["model"] == "local:small" and reply["content"] == "A local reply"
    assert "selected_reason" in reply and "fits_memory" in reply
    payload = json.loads(requests[-1].content)
    assert payload["messages"][1:] == turns
    assert payload["model"] == "local:small"
    assert "tools" not in payload
    with pytest.raises(ValueError, match="installed"):
        await service.chat(turns, "remote:cloud")
    assert sum(request.url.path == "/api/chat" for request in requests) == 1


@pytest.mark.asyncio
async def test_model_snack_updates_explicit_installed_batch(monkeypatch):
    from app.services import local_assistant as service

    models = [
        {"name": "code:small", "local_chat": True, "coding_focused": True},
        {"name": "general:small", "local_chat": True, "coding_focused": False},
    ]

    async def inventory():
        return {"models": models}

    pulled = []

    async def pull_events(name):
        pulled.append(name)
        yield '{"status":"success"}'

    monkeypatch.setattr(service, "inventory", inventory)
    monkeypatch.setattr(service, "pull_events", pull_events)
    assert service.select_model(models, "creative") == "general:small"
    assert service.select_model(models, "ucode") == "code:small"
    events = [event async for event in service.maintain_models("update", ["code:small", "general:small"])]
    assert pulled == ["code:small", "general:small"]
    assert [event["model"] for event in events] == pulled
    with pytest.raises(ValueError, match="Only installed"):
        await anext(service.maintain_models("update", ["uninstalled:small"]))


@pytest.mark.asyncio
async def test_offline_chat_and_settings_follow_active_profile(monkeypatch, tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import make_mocked_request

    from app.api import local_assistant_api as api
    from app.services import assistant_profile

    owner = "first"
    role = "user"
    monkeypatch.setenv("UDOS_IDENTITY_DATA_FILE", str(tmp_path / "profile.json"))
    monkeypatch.setattr(api, "get_full_identity", lambda: {
        "authenticated": True, "active_profile_id": owner, "active_profile": {"role": role},
    })

    def request(payload):
        req = make_mocked_request("POST", "/api/assistant/chat")
        async def read():
            return payload
        req.json = read
        return req

    async def no_model(*args, **kwargs):
        pytest.fail("Offline input attempted to use Ollama")

    monkeypatch.setattr(service, "chat", no_model)
    replies = []

    def offline_reply(message, *, verbose):
        replies.append((message, verbose))
        return f"Offline reply: {message}"

    monkeypatch.setattr(api, "_resolve_callable", lambda _path: offline_reply)
    settings = {"verbose": True, "chat_mode": "offline", "model": ""}
    await api.update_settings(request(settings))
    chat = {"messages": [{"role": "user", "content": "calculate 6 * 7"}]}
    response = await api.chat(request(chat))
    assert json.loads(response.text)["content"] == "Offline reply: calculate 6 * 7"

    owner = "second"
    role = "guest"
    response = await api.chat(request(chat))
    assert json.loads(response.text)["content"] == "Offline reply: calculate 6 * 7"
    assert replies == [("calculate 6 * 7", True), ("calculate 6 * 7", False)]
    with pytest.raises(web.HTTPForbidden):
        await api.update_settings(request({**settings, "chat_mode": "ollama"}))
    with pytest.raises(web.HTTPForbidden):
        await api.pull(request({"model": "example:small", "confirm": True}))
    assert assistant_profile.preferences("first") == settings


@pytest.mark.asyncio
async def test_format_smith_invocation_and_preservation(monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": "format-smith", "size": 12345},
                {"name": "qwen2.5-coder:1.5b", "size": 98765},
            ]})
        data = json.loads(request.content)
        assert data["options"]["temperature"] == 0.1
        assert "Format Smith" in data["messages"][0]["content"]
        assert "Retain all source facts" in data["messages"][0]["content"]
        return httpx.Response(200, json={"message": {
            "content": "# Sprint Notes 2026-11-21\n* attendee: Alice and Bob\n* budget: $1,250 (estimated?)"
        }})

    original = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kwargs: original(
        transport=httpx.MockTransport(respond), **kwargs,
    ))

    turns = [{"role": "user", "content": "sprint notes 2026-11-21 Alice Bob budget $1250 (estimated?)"}]
    result = await service.chat(turns, specialist="format-smith")
    assert result["specialist"] == "format-smith"
    assert result["model"] == "format-smith"
    assert "$1,250" in result["content"]
    assert "2026-11-21" in result["content"]
    assert "estimated?" in result["content"]

    inv = await service.inventory()
    assert any(s["id"] == "format-smith" and s["installed"] for s in inv["specialists"])


@pytest.mark.asyncio
async def test_format_smith_missing_model_and_timeout_errors(monkeypatch):
    def respond(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(200, json={})

    original = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kwargs: original(
        transport=httpx.MockTransport(respond), **kwargs,
    ))

    turns = [{"role": "user", "content": "raw notes"}]
    with pytest.raises(ValueError, match="No local model installed for Format Smith"):
        await service.chat(turns, specialist="format-smith")

    # Test timeout error
    def timeout_respond(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5-coder:1.5b"}]})
        raise httpx.ReadTimeout("Request timed out")

    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kwargs: original(
        transport=httpx.MockTransport(timeout_respond), **kwargs,
    ))
    with pytest.raises(TimeoutError, match="timed out"):
        await service.chat(turns, specialist="format-smith")


@pytest.mark.asyncio
def test_model_blockers_name_every_guard():
    policy = {
        "keep": ["pinned:1b"], "prefer": {"writing": "pref:1b"},
        "writing_model": "writer:1b",
    }
    assert "pinned in config/model-policy.json" in service.model_blockers("pinned:1b", policy=policy)[0]
    assert any("policy-preferred" in b for b in service.model_blockers("pref:1b", policy=policy))
    assert any("writing model" in b for b in service.model_blockers("writer:1b", policy=policy))
    assert any("specialist" in b for b in service.model_blockers("format-smith:latest", policy={}))
    assert any("currently loaded" in b for b in service.model_blockers("x:1b", policy={}, running={"x:1b"}))
    assert any("reviewed pack" in b for b in service.model_blockers("x:1b", policy={}, pack_refs={"x:1b"}))
    assert any("selected chat model" in b for b in service.model_blockers("x:1b", policy={}, chat_selected="x:1b"))
    # A coder-named model with no evidence against it has no blockers: names don't decide.
    assert service.model_blockers("qwen2.5-coder:7b", policy={}) == []


def test_selection_is_resident_first_and_policy_wins():
    models = [
        {"name": "qwen2.5-coder:7b", "local_chat": True, "coding_focused": True, "running": True, "size": 4 * 1024**3},
        {"name": "general:3b", "local_chat": True, "coding_focused": False, "running": False, "size": 2 * 1024**3},
    ]
    # Resident coder model is not demoted for writing merely by name.
    assert service.select_model(models, "project") == "qwen2.5-coder:7b"
    assert service.select_model(models, "ucode") == "qwen2.5-coder:7b"
    assert service.select_model(models, "project", policy_prefer="general:3b") == "general:3b"
    # Existing snack preference still holds when nothing is resident.
    cold = [{**m, "running": False} for m in models]
    assert service.select_model(cold, "creative") == "general:3b"
    reason = service.selection_reason(models, "project", host_memory=16 * 1024**3)
    assert reason["model"] == "qwen2.5-coder:7b" and reason["fits_memory"] is True
    oversized = service.selection_reason(models, "project", host_memory=1024**3)
    assert oversized["fits_memory"] is False  # labelled, never refused
    unknown = service.selection_reason(models, "project", host_memory=None)
    assert unknown["fits_memory"] is None


@pytest.mark.asyncio
async def test_one_inventory_shape_serves_library_status_and_server_models(monkeypatch):
    """S0: one read model behind /api/assistant/library, /api/ollama/status, /api/server/models."""
    import json as _json

    def respond(request):
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [
                {'name': 'local:small', 'size': 1000, 'digest': 'abc', 'modified_at': '2026-01-01T00:00:00Z'},
            ]})
        if request.url.path == '/api/ps':
            return httpx.Response(200, json={'models': [
                {'name': 'local:small', 'size_vram': 900, 'expires_at': '2026-01-01T00:05:00Z'},
            ]})
        if request.url.path == '/api/show':
            return httpx.Response(200, json={
                'details': {'family': 'llama', 'parameter_size': '1B', 'quantization_level': 'Q4_K_M'},
                'context_length': 8192, 'capabilities': ['completion', 'tools'],
            })
        return httpx.Response(404, json={})

    original = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(service, 'reviewed_packs', lambda: [])
    monkeypatch.setattr(service, 'usage_records', lambda: {'local:small': {'calls': 3, 'last_used': '2026-01-01T00:00:00Z'}})

    state = await service.inventory()
    model = state['models'][0]
    assert model['running'] is True and model['size_vram'] == 900
    assert model['context_length'] == 8192 and model['supports_tools'] is True
    assert model['details']['family'] == 'llama' and model['calls'] == 3

    from app.api.ollama import get_available_models, get_ollama_status
    status = await get_ollama_status()
    assert status['online'] is True and status['models'][0]['name'] == 'local:small'
    assert status['models'][0]['running'] is True and status['models'][0]['calls'] == 3
    available = await get_available_models()
    assert available['installed'][0]['name'] == 'local:small' and available['packs'] == []

    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    from app.surfaces.server import ServerStore, register_server_routes

    app = web.Application()
    register_server_routes(app, ServerStore())
    async with TestClient(TestServer(app)) as client:
        resp = await client.get('/api/server/models')
        body = await resp.json()
        assert resp.status == 200
        assert body['models'][0]['name'] == 'local:small'
        assert body['models'][0]['calls'] == 3 and body['models'][0]['pct'] == 100.0


@pytest.mark.asyncio
async def test_remove_requires_confirmation_and_clears_active_selection(monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import make_mocked_request

    from app.api import local_assistant_api as api
    from app.services import assistant_profile

    preferences = {"model": "qwen3:4b", "chat_mode": "ollama", "verbose": True}
    removed = []
    monkeypatch.setattr(api, "active_assistant_profile", lambda request, capability: ("owner", {}))
    monkeypatch.setattr(assistant_profile, "preferences", lambda owner: preferences)
    monkeypatch.setattr(assistant_profile, "save_preferences", lambda owner, value: preferences.update(value))

    async def remove_model(name):
        removed.append(name)

    monkeypatch.setattr(service, "remove_model", remove_model)
    request = make_mocked_request("DELETE", "/api/assistant/models")
    supplied = {"model": "qwen3:4b"}

    async def read_body():
        return supplied

    request.json = read_body
    with pytest.raises(web.HTTPBadRequest):
        await api.remove(request)
    assert removed == []

    supplied["confirm"] = True
    response = await api.remove(request)
    assert response.status == 200
    assert removed == ["qwen3:4b"]
    assert preferences == {"model": "", "chat_mode": "offline", "verbose": True}
