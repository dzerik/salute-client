"""Совместимость со старыми ответами шлюза и неполными result."""

from unittest.mock import AsyncMock

import httpx
import pytest

from salute_client.home.api.devices import DeviceAPI
from salute_client.home.api.groups import GroupAPI
from salute_client.home.api.pairing import PairingAPI
from salute_client.home.api.scenarios import ScenarioAPI
from salute_client.home.service.group_service import GroupService
from salute_client.home.service.state_cache import StateCache
from salute_client.home.transport import HttpTransport


async def test_group_creation_list_and_tree_support_unwrapped_responses():
    group = {"id": "lights", "name": "Lights", "group_type": "GROUP"}
    transport = AsyncMock(spec=HttpTransport)
    transport.post.return_value = httpx.Response(200, json=group)
    transport.get.side_effect = [
        httpx.Response(200, json=[group]),
        httpx.Response(200, json={"group": group}),
        httpx.Response(200, json={"result": []}),
    ]
    api = GroupAPI(transport)
    created = await GroupService(api, StateCache()).create("Lights")

    assert created.id == "lights"
    assert await api.list() == [created]
    assert (await api.tree()).union == created
    with pytest.raises(ValueError, match="Expected tree object"):
        await api.tree_raw()


async def test_unwrapped_enums_skip_missing_or_non_string_values():
    transport = AsyncMock(spec=HttpTransport)
    transport.get.return_value = httpx.Response(
        200,
        json={
            "mode": {"values": ["auto", None, {}, {"value": 2}, {"id": "warm"}]},
            "empty": [False, {}],
        },
    )

    assert await DeviceAPI(transport).enums() == {"mode": ["auto", "warm"]}


async def test_matter_accepts_bare_category_list_but_rejects_null_completion():
    transport = AsyncMock(spec=HttpTransport)
    categories = [{"id": "light"}]
    transport.get.return_value = httpx.Response(200, json=categories)
    transport.post.return_value = httpx.Response(200, json={"result": None})
    api = PairingAPI(transport)

    assert await api.list_matter_categories() == categories
    with pytest.raises(ValueError, match="Expected dict"):
        await api.matter_complete({})


async def test_scenarios_fall_back_to_top_level_presence_and_empty_history():
    transport = AsyncMock(spec=HttpTransport)
    transport.get.side_effect = [
        httpx.Response(200, json={"variable": None, "at_home": True}),
        httpx.Response(200, json={"result": None}),
    ]
    api = ScenarioAPI(transport)

    assert await api.get_at_home("home") is True
    assert await api.history("home") == []
