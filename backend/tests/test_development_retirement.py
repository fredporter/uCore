"""The production route map must never dispatch retired development mutations."""
import ast
import json
from pathlib import Path

import pytest
from aiohttp.test_utils import make_mocked_request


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
