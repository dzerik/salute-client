"""Неполные подэкраны StarOS и значения графического эквалайзера."""

from unittest.mock import AsyncMock

import httpx
import pytest

from salute_client.home.api.settings import StarosSettingsAPI
from salute_client.home.dto.settings import SettingNodeDto
from salute_client.home.transport import HttpTransport


def test_equalizer_normalizes_frequencies_and_keeps_user_curve_separate():
    equalizer = SettingNodeDto.from_dict(
        {
            "type": "EQUALIZER",
            "frequencies": [60, "300 Гц", False, " 1,4 кГц ", "3.5 kHz", "12K", "bass", None],
            "activePreset": "voice",
            "presets": {"voice": [-1, 0, 3.5, 0, 1], "empty": [], "broken": [True]},
            "userPreset": {"user": [3, 0, -0.5, 1, 2]},
        }
    )

    assert equalizer.frequencies == [60, 300, 1400, 3500, 12000]
    assert equalizer.preset_bands == {"voice": (-1, 0, 3.5, 0, 1)}
    assert equalizer.user_bands == [3, 0, -0.5, 1, 2]


@pytest.mark.parametrize("raw", [True, False])
async def test_unavailable_subscreen_preserves_inline_settings_and_is_requested_only_once(raw):
    card = {"type": "CARD", "id": "lights", "action": "openScreen"}
    nested = {"type": "SETTINGS_GROUP", "includedSettings": [None, card]}
    root = {"settings": [{"items": [nested]}, card]}
    transport = AsyncMock(spec=HttpTransport)
    transport.post.side_effect = [httpx.Response(200, json=root), httpx.Response(204)]
    api = StarosSettingsAPI(transport)

    if raw:
        assert await api.get_settings_raw_deep("box", "serial") == root
    else:
        screen = await api.get_settings_deep("box", "serial")
        section, repeated = screen.settings
        assert section.children[0].children == [repeated]
        assert repeated.id == "lights"
        assert repeated.children == []

    assert [call.kwargs["json"].get("screen") for call in transport.post.await_args_list] == [
        None,
        "lights",
    ]


async def test_raw_diagnostics_preserve_unknown_screen_without_nodes():
    transport = AsyncMock(spec=HttpTransport)
    root = {"header": "Settings", "experimental": {"id": "new"}}
    transport.post.return_value = httpx.Response(200, json=root)
    assert await StarosSettingsAPI(transport).get_settings_raw_deep("box", "serial") == root
    transport.post.assert_awaited_once()
