"""A local speaker can be used without a SberHome account."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from salute_client.sboom import SberSpeakerClient


async def test_context_manager_owns_one_connection(monkeypatch):
    socket = AsyncMock()
    connect = AsyncMock(return_value=socket)
    monkeypatch.setattr("websockets.connect", connect)
    speaker = SberSpeakerClient("speaker.local", pin_access_token="saved")
    async with speaker as active:
        assert active is speaker
        with pytest.raises(RuntimeError, match="connected"):
            await speaker.connect()
        await speaker.set_volume(15)
    await speaker.close()
    connect.assert_awaited_once()
    socket.send.assert_awaited_once()
    socket.close.assert_awaited_once()


async def test_cancellation_releases_the_connection(monkeypatch):
    socket = AsyncMock()
    monkeypatch.setattr("websockets.connect", AsyncMock(return_value=socket))
    with pytest.raises(asyncio.CancelledError):
        async with SberSpeakerClient("speaker.local", pin_access_token="saved"):
            raise asyncio.CancelledError
    socket.close.assert_awaited_once()
