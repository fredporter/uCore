from __future__ import annotations

import json

import pytest
from aiohttp.test_utils import make_mocked_request

from app.api import dev_layer_api


@pytest.mark.asyncio
async def test_dev_hud_only_exposes_retired_read_only_state():
    request = make_mocked_request("GET", "/api/dev-layer/hud")
    payload = json.loads((await dev_layer_api.handle_get_dev_hud(request)).text)

    assert payload["dev_mode"]["status"] == "retired"
    assert payload["quick_actions"] == []
