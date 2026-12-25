"""Logical channel failure, cancellation and parent socket disconnects."""

import asyncio
import logging
from unittest.mock import AsyncMock, Mock

import pytest

from salute_client.sboom import RawChannel, SberSpeakerClient
from salute_client.sboom._tlv import field


def _frame(mid=b"r1", request=True):
    return field(1, 0, 2) + field(2, 2, mid) + field(10, 0, int(request))


@pytest.mark.parametrize(
    "raw",
    [bytearray(b"a"), b"x" * (2**20 + 1), _frame(b"\xff")],
    ids=["non-bytes", "too-large", "non-ascii-id"],
)
async def test_invalid_frame_is_rejected_before_io(raw):
    request = AsyncMock()
    write = AsyncMock()
    channel = RawChannel(b"peer", request, write, Mock())
    with pytest.raises(ValueError):
        await channel.send(raw)
    request.assert_not_awaited()
    write.assert_not_awaited()
    assert not channel.closed
    await channel.close()


async def test_peer_reply_cancellation_does_not_close_the_channel():
    entered = asyncio.Event()

    async def write(raw):
        entered.set()
        await asyncio.Event().wait()

    channel = RawChannel(b"peer", AsyncMock(), write, Mock())
    task = asyncio.create_task(channel.send(_frame(request=False)))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not channel.closed
    await channel.close()


async def test_failed_request_with_full_receive_queue_aborts_channel():
    channel = RawChannel(b"peer", AsyncMock(side_effect=TimeoutError), AsyncMock(), Mock())
    for _ in range(256):
        channel.feed(b"event")
    await channel.send(_frame())
    assert channel.closed
    with pytest.raises(ConnectionError):
        await channel.recv()
    await channel.close()


async def test_cancelled_close_waits_for_request_cleanup_and_wakes_pending_reader():
    started = asyncio.Event()
    unwinding = asyncio.Event()
    release = asyncio.Event()
    detach = Mock()

    async def request(raw, mid):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            unwinding.set()
            await release.wait()
            raise ConnectionResetError

    channel = RawChannel(b"peer", request, AsyncMock(), detach)
    receiver = asyncio.create_task(channel.recv())
    await channel.send(_frame())
    await started.wait()
    closing = asyncio.create_task(channel.close())
    try:
        async with asyncio.timeout(1):
            await unwinding.wait()
            with pytest.raises(ConnectionError, match="closed"):
                await receiver
            for _ in range(2):
                closing.cancel()
                await asyncio.sleep(0)
                assert not closing.done()
                detach.assert_not_called()
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await closing
    detach.assert_called_once_with()


@pytest.mark.parametrize(
    ("error", "log_level"), [(OSError(), logging.INFO), (RuntimeError(), logging.ERROR)]
)
async def test_socket_error_after_text_push_releases_pending_request(error, log_level, caplog):
    sent = asyncio.Event()
    on_event = AsyncMock()
    speaker = SberSpeakerClient("speaker.local", on_event=on_event)
    socket = speaker._ws = AsyncMock()
    socket.send.side_effect = lambda raw: sent.set()

    async def incoming():
        await sent.wait()
        yield _frame(b"event").decode()
        raise error

    socket.__aiter__.side_effect = incoming
    speaker.disconnected.clear()
    speaker.start_listening()
    try:
        with caplog.at_level(logging.INFO), pytest.raises(ConnectionError, match="WS closed"):
            await speaker.send_raw_request(_frame(), "r1", timeout=1)
        assert speaker.disconnected.is_set()
        assert not speaker._pending
        on_event.assert_awaited_once_with(_frame(b"event"), {1: 2, 2: "event", 10: 1})
        assert any(record.levelno == log_level for record in caplog.records)
    finally:
        await speaker.close()


@pytest.mark.parametrize("request_frame", [False, True])
async def test_disconnected_peer_cannot_receive_a_late_write(request_frame):
    speaker = SberSpeakerClient("speaker.local")
    socket = speaker._ws = AsyncMock()
    socket.transport = Mock()
    socket.transport.get_extra_info.return_value.getpeercert.return_value = b"peer"

    async def stalled():
        await asyncio.Event().wait()
        yield b""

    socket.__aiter__.side_effect = stalled
    speaker.disconnected.clear()
    speaker.start_listening()
    try:
        channel = speaker.open_raw_channel()
        speaker.disconnected.set()
        with pytest.raises(ConnectionError, match="physical connection changed"):
            await channel.send(_frame(request=request_frame))
            if request_frame:
                await asyncio.wait_for(channel.recv(), 1)
        socket.send.assert_not_awaited()
    finally:
        await speaker.close()


async def test_reply_racing_with_cancellation_does_not_stop_listener_or_become_a_push():
    sent = asyncio.Event()
    on_event = AsyncMock()
    speaker = SberSpeakerClient("speaker.local", on_event=on_event)
    socket = speaker._ws = AsyncMock()
    socket.send.side_effect = lambda _: sent.set()

    async def frames():
        await sent.wait()
        pending.cancel()
        yield _frame(request=False)
        yield _frame(b"next")

    socket.__aiter__.side_effect = frames
    speaker.disconnected.clear()
    pending = asyncio.create_task(speaker.send_raw_request(_frame(), "r1"))
    speaker.start_listening()
    try:
        with pytest.raises(asyncio.CancelledError):
            await pending
        await asyncio.wait_for(speaker.disconnected.wait(), 1)
        assert not speaker._pending
        on_event.assert_awaited_once_with(_frame(b"next"), {1: 2, 2: "next", 10: 1})
    finally:
        await speaker.close()
