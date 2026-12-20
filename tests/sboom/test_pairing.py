"""Pairing is the sole reader until the saved identity can be used."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from salute_client.sboom import PairTimeout, SberSpeakerClient
from salute_client.sboom._tlv import field
from salute_client.sboom.const import (
    ENVELOPE_FIELD_REQUEST_DATA,
    PAIR_CONFIRM_OK,
    PAIR_CONFIRM_REJECTED,
    PAIR_STATUS_WAITING,
)


def reply(step, status, token=b""):
    data = field(1, 0, status)
    if token:
        data += field(2, 2, token)
    return field(ENVELOPE_FIELD_REQUEST_DATA, 2, field(step, 2, data))


async def test_pair_reconnect_without_new_pairing(monkeypatch, caplog):
    token = b"example-pairing-value"
    first, second = AsyncMock(), AsyncMock()
    first.recv.side_effect = [reply(4, PAIR_STATUS_WAITING), reply(6, PAIR_CONFIRM_OK, token)]
    connect = AsyncMock(side_effect=[first, second])
    monkeypatch.setattr("websockets.connect", connect)
    async with SberSpeakerClient("speaker.local") as speaker:
        saved = await speaker.pair_with_button()
        assert saved == token.decode()
    assert saved not in caplog.text
    async with SberSpeakerClient(
        "speaker.local", client_id=speaker.client_id, pin_access_token=saved
    ) as resumed:
        assert resumed.pin_access_token == saved
        assert resumed.client_id == speaker.client_id
        resumed.start_listening()
        reader = resumed._listener_task
        resumed.start_listening()
        assert resumed._listener_task is reader
        second.send.assert_not_awaited()
    first.close.assert_awaited_once()
    second.close.assert_awaited_once()


async def test_pair_rejected(monkeypatch):
    socket = AsyncMock()
    socket.recv.return_value = reply(6, PAIR_CONFIRM_REJECTED)
    monkeypatch.setattr("websockets.connect", AsyncMock(return_value=socket))
    async with SberSpeakerClient("speaker.local") as speaker:
        with pytest.raises(PairTimeout, match="rejected"):
            await speaker.pair_with_button()
        assert speaker.pin_access_token is None


async def test_no_second_reader_during_pairing(monkeypatch):
    socket = AsyncMock()
    busy = asyncio.Event()

    async def waiting():
        busy.set()
        await asyncio.Event().wait()

    socket.recv.side_effect = waiting
    monkeypatch.setattr("websockets.connect", AsyncMock(return_value=socket))
    async with SberSpeakerClient("speaker.local") as speaker:
        pending = asyncio.create_task(speaker.pair_with_button())
        try:
            await asyncio.wait_for(busy.wait(), 1)
            with pytest.raises(RuntimeError, match="pairing"):
                speaker.start_listening()
            with pytest.raises(RuntimeError, match="pairing"):
                await asyncio.wait_for(speaker.pair_with_button(), 1)
        finally:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        speaker.start_listening()
