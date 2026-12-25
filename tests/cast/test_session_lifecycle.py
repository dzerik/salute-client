"""Проверка команд, отмены и закрытия локальной сессии без настоящей колонки."""

import asyncio
import errno
from unittest.mock import AsyncMock

import pytest

from salute_client.cast import voice, wire
from salute_client.cast.errors import CastProtocolError
from salute_client.cast.session import CastTransportError

from .test_session import Harness
from .test_voice import Receiver, reply


async def test_unpaired_surrogate_is_rejected_before_connection():
    harness = Harness()
    with pytest.raises(CastProtocolError) as raised:
        await harness.session.async_speak("text\ud800")
    assert raised.value.diagnostic_code == "invalid_tts_message"
    assert not harness.opens


async def test_speech_ignores_unrelated_rejection_then_waits_for_matching_ack():
    harness = Harness()
    stale = wire.field(1, 3) + wire.field(2, b"old") + wire.field(3, 5)
    harness.ws.replies.put_nowait(stale)

    await harness.session.async_speak("test")

    assert len(harness.ws.sent) == 1
    assert harness.ws.replies.empty()
    assert harness.ws.closed


async def test_speech_receive_failure_preserves_errno_without_exposing_peer_reason():
    harness = Harness()
    harness.ws.recv = AsyncMock(side_effect=ConnectionResetError(errno.ECONNRESET, "private"))

    with pytest.raises(CastTransportError) as raised:
        await harness.session.async_speak("test")

    assert raised.value.errno == errno.ECONNRESET
    assert raised.value.__context__ is None
    assert "private" not in str(raised.value)
    assert harness.ws.closed
    assert len(harness.ws.sent) == 1


async def test_cancellation_during_ack_cleanup_holds_session_until_socket_is_closed():
    harness = Harness()
    closing, release = asyncio.Event(), asyncio.Event()
    close = harness.ws.close

    async def delayed_close():
        closing.set()
        await release.wait()
        await close()

    harness.ws.close = delayed_close
    task = asyncio.create_task(harness.session.async_speak("first"))
    try:
        await asyncio.wait_for(closing.wait(), timeout=3)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        with pytest.raises(RuntimeError, match="busy"):
            await harness.session.async_speak("second")
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert harness.ws.closed
    assert len(harness.opens) == 1


async def test_closed_session_cannot_be_reopened():
    harness = Harness()
    await harness.session.async_close()
    with pytest.raises(RuntimeError, match="closed"):
        async with harness.session:
            pytest.fail("A closed session must not be reopened")


async def test_empty_iterator_without_aclose_stops_receiver_and_releases_resources():
    class EmptyFrames:
        def __aiter__(self):
            return self

        async def __anext__(self):
            raise StopAsyncIteration

    harness = Harness()
    await harness.session.async_play(EmptyFrames())

    start, stop = harness.ws.commands
    assert 4 in start and 5 in stop
    assert harness.session.counters.frames_sent == 0
    assert not harness.udp.packets
    assert harness.ws.closed and harness.udp.closed and harness.clock.leases[0].closed


async def test_final_voice_status_cannot_acknowledge_a_lost_earlier_request(monkeypatch):
    monkeypatch.setattr(voice, "ANSWER_GRACE", 0)

    def respond(receiver, message_id, action):
        if action == 1:  # START
            receiver.enqueue(reply(message_id, action, 2))
        elif len(receiver.requests) == 3:  # Подтверждён только второй SEND.
            receiver.enqueue(reply(message_id, action, 4))

    receiver = Receiver(respond)
    with pytest.raises(CastProtocolError, match="completion acknowledgment timed out"):
        await receiver.session.async_send_voice(bytes(2 * voice.FRAME_BYTES))

    assert [request[1] for request in receiver.requests] == [1, 2, 2, 3]
    assert receiver.ws.closed
