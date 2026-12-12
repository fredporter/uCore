"""The production route map must never dispatch retired development mutations.

S3 extension (c66c3): direct-call negatives against the retired endpoints —
``POST /api/developer/chat`` and every ``/api/dev-layer/*`` mutation — plus an
AST sweep of both route modules proving no mutating binding survives outside
the two documented cancel POSTs. The live GET repo reads and the two cancel
POSTs are decisions D2 in ``docs/plans/PRODUCT_REFACTOR_P0_DELTA_2026-12-12.md``;
this suite asserts their routing shape only and never contacts a real
developer manager (no NanoCoder/runtime).
"""
import ast
import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase, make_mocked_request


def test_production_bindings_retire_writes_and_keep_reads_and_cancellation():
    from app.api import routes
    tree = ast.parse(Path(routes.__file__).read_text())
    bindings = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr.startswith('add_') and len(node.args) >= 2:
            path, handler = node.args[:2]
            if isinstance(path, ast.Constant) and isinstance(path.value, str) and path.value.startswith('/api/developer/') and isinstance(handler, ast.Name):
                bindings[(node.func.attr, path.value)] = handler.id
    # All mutating routes under /api/developer/ should be removed (404)
    # Only read-only GET routes and cancellation POST routes should remain
    mutations = {key: value for key, value in bindings.items() if key[0] in {'add_post', 'add_put', 'add_delete'} and not key[1].endswith('/cancel')}
    # No mutating routes should remain except cancellation
    assert len(mutations) == 0, f"Unexpected mutating routes: {mutations}"
    # Read-only GET routes should remain
    assert bindings[('add_get', '/api/developer/repos')] == 'handle_list_repos'
    assert bindings[('add_get', '/api/developer/operations')] == 'handle_list_developer_operations'
    assert bindings[('add_get', '/api/developer/status')] == 'handle_developer_status'
    # Cancellation routes should remain
    assert bindings[('add_post', '/api/developer/operations/{operation_id}/cancel')] == 'handle_cancel_developer_operation'
    assert bindings[('add_post', '/api/developer/command-runs/{run_id}/cancel')] == 'handle_cancel_developer_command'
    # Dev chat and Dev Layer mutating routes should be gone
    assert '/api/developer/chat' not in [k[1] for k in bindings.keys()]
    assert '/api/dev-layer/state' not in [k[1] for k in bindings.keys() if k[0] in {'add_put', 'add_post'}]


@pytest.mark.asyncio
async def test_retired_status_and_capabilities_do_not_start_managers(monkeypatch):
    from app.api import developer_api
    def unexpected():
        raise AssertionError("Status started a development runtime")
    monkeypatch.setattr(developer_api, 'get_developer_operation_manager', unexpected)
    request = make_mocked_request('GET', '/api/developer/status')
    status = json.loads((await developer_api.handle_developer_status(request)).text)
    capabilities = json.loads((await developer_api.handle_developer_operation_capabilities(request)).text)
    assert status['active'] is False
    assert status['status'] == 'retired'
    assert capabilities['available'] is False
    assert capabilities['actions'] == []


@pytest.mark.asyncio
async def test_dev_mode_reads_return_retired_state(monkeypatch):
    from unittest.mock import AsyncMock

    from app.api import dev_layer_api
    # No dev_layer service should be imported/used for read-only endpoints
    request = make_mocked_request('GET', '/api/dev-layer/state')
    state = json.loads((await dev_layer_api.handle_get_dev_state(request)).text)
    hud = json.loads((await dev_layer_api.handle_get_dev_hud(request)).text)
    assert state['mode'] == 'off'
    assert state['status'] == 'retired'
    assert state['available'] is False
    assert state['owner'] == 'external-development'
    assert hud['dev_mode']['mode'] == 'off'
    assert hud['dev_mode']['status'] == 'retired'
    assert hud['quick_actions'] == []


def _route_bindings(source_path: Path) -> dict:
    """Collect (add_* method, path) -> handler name for literal route bindings."""
    tree = ast.parse(source_path.read_text())
    bindings = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr.startswith('add_') and len(node.args) >= 2:
            path, handler = node.args[:2]
            if isinstance(path, ast.Constant) and isinstance(path.value, str) and isinstance(handler, ast.Name):
                bindings[(node.func.attr, path.value)] = handler.id
    return bindings


def test_route_map_has_no_developer_mutations_beyond_cancels():
    """AST sweep: the only POSTs under /api/developer/ are the two cancels."""
    from app.api import routes
    bindings = _route_bindings(Path(routes.__file__))
    mutating = {
        key: value for key, value in bindings.items()
        if key[0] in {'add_post', 'add_put', 'add_patch', 'add_delete'}
        and key[1].startswith('/api/developer/')
    }
    assert set(mutating) == {
        ('add_post', '/api/developer/operations/{operation_id}/cancel'),
        ('add_post', '/api/developer/command-runs/{run_id}/cancel'),
    }, f"Unexpected mutating developer routes: {mutating}"
    assert ('add_post', '/api/developer/chat') not in bindings
    assert ('add_put', '/api/developer/chat') not in bindings
    assert ('add_delete', '/api/developer/chat') not in bindings
    # Retired chat must not be reachable under any alias either.
    assert not [p for (_m, p) in bindings if 'chat' in p and p.startswith('/api/developer/')]


def test_dev_layer_module_binds_only_retired_reads():
    """dev_layer_api registers exactly two GETs; no enable/toggle/state write."""
    from app.api import dev_layer_api
    bindings = _route_bindings(Path(dev_layer_api.__file__))
    assert bindings == {
        ('add_get', '/api/dev-layer/state'): 'handle_get_dev_state',
        ('add_get', '/api/dev-layer/hud'): 'handle_get_dev_hud',
    }
    assert not [p for (_m, p) in bindings if 'enable' in p or 'toggle' in p]


class DevLayerDirectCallTest(AioHTTPTestCase):
    """Direct-call negatives: retired mutations must 404/405 on the wire."""

    async def get_application(self):
        from app.api import routes
        app = web.Application()
        app.router.add_get('/healthz', lambda r: web.json_response({'ok': True}))
        routes.register_routes(app)
        return app

    async def test_retired_developer_chat_rejects_all_writes(self):
        for method in ('post', 'put', 'delete'):
            resp = await getattr(self.client, method)('/api/developer/chat', json={})
            assert resp.status in (404, 405), f'{method} /api/developer/chat -> {resp.status}'

    async def test_retired_dev_layer_mutations_reject_on_wire(self):
        for method in ('post', 'put', 'delete'):
            resp = await getattr(self.client, method)('/api/dev-layer/state', json={})
            assert resp.status in (404, 405), f'{method} /api/dev-layer/state -> {resp.status}'
            resp = await getattr(self.client, method)('/api/dev-layer/hud', json={})
            assert resp.status in (404, 405), f'{method} /api/dev-layer/hud -> {resp.status}'
        for path in ('/api/dev-layer/enable', '/api/dev-layer/toggle'):
            resp = await self.client.post(path, json={})
            assert resp.status == 404, f'POST {path} -> {resp.status}'

    async def test_retired_gets_still_answer(self):
        resp = await self.client.get('/api/dev-layer/state')
        assert resp.status == 200
        body = await resp.json()
        assert body['status'] == 'retired' and body['available'] is False
        resp = await self.client.get('/api/dev-layer/hud')
        assert resp.status == 200
        assert (await resp.json())['dev_mode']['status'] == 'retired'


@pytest.mark.asyncio
async def test_developer_scope_refused_before_any_provider_contact(monkeypatch):
    """Refusal precedes the health probe: even offline, developer scope is denied."""
    from app.core.execution_context import ExecutionContext
    from app.services.executor_selector import ExecutorSelector

    async def _unhealthy():
        return False

    selector = ExecutorSelector()
    monkeypatch.setattr(selector, 'check_ollama_health', _unhealthy)
    ctx = ExecutionContext(
        task_id='task-retired-1', scope='developer', lane='dev',
        provider_eligibility=['ollama'],
    )
    with pytest.raises(PermissionError, match='retired'):
        await selector.select(ctx, task_type='developer-chat')
