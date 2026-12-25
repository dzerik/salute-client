"""Проверки на имитации декодера без звуковых данных и внешних источников."""

import asyncio
import io
import sys
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from salute_client.audio.stream import AudioSourceError, AudioStream
from salute_client.audio.voice import decode_voice_audio


@pytest.fixture
def decoder(monkeypatch):
    codec = MagicMock(time_base=1_000_000)
    container = codec.open.return_value.__enter__.return_value
    container.streams.audio = [SimpleNamespace(duration=None, metadata={})]
    container.decode.return_value = []
    monkeypatch.setitem(sys.modules, "av", codec)
    return codec, container


def test_nested_external_reference_is_rejected_without_leaking_url(decoder):
    codec, _ = decoder

    def open_container(source, *, io_open, **kwargs):
        return io_open("https://example.invalid/private", 0, {})

    codec.open.side_effect = open_container
    with pytest.raises(AudioSourceError, match="External audio references") as raised:
        decode_voice_audio(b"container")
    assert "private" not in str(raised.value)


@pytest.mark.parametrize(("rate", "samples"), [(0, 1), (16_000, 28 * 16_000 + 1)])
def test_invalid_frame_duration_closes_container_before_resampling(decoder, rate, samples):
    codec, container = decoder
    container.decode.return_value = [SimpleNamespace(sample_rate=rate, samples=samples)]

    with pytest.raises(AudioSourceError, match="exceeds"):
        decode_voice_audio(b"container")
    codec.AudioResampler.return_value.resample.assert_not_called()
    codec.open.return_value.__exit__.assert_called_once()


def test_passthrough_flush_sentinel_does_not_count_as_audio(decoder):
    codec, _ = decoder
    codec.AudioResampler.return_value.resample.return_value = [None]

    with pytest.raises(AudioSourceError, match="no audio samples"):
        decode_voice_audio(b"container")
    codec.AudioResampler.return_value.resample.assert_called_once_with(None)


async def test_stop_while_decoding_still_joins_worker_if_decoder_fails(decoder):
    codec, container = decoder
    container.duration = 1_500_000
    entered, release = threading.Event(), threading.Event()

    def decode(stream):
        entered.set()
        if not release.wait(5):
            raise TimeoutError
        raise OSError("decoder interrupted")

    container.decode.side_effect = decode
    stream = AudioStream(io.BytesIO(b"container"))
    pending = asyncio.create_task(anext(stream))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        assert stream.duration == 1.5
        closing = asyncio.create_task(stream.async_aclose())
        async with asyncio.timeout(2):
            while not stream.closed:
                await asyncio.sleep(0)
        assert not closing.done()
    finally:
        release.set()
        await stream.async_aclose()

    await closing
    with pytest.raises(StopAsyncIteration):
        await pending
    codec.open.return_value.__exit__.assert_called_once()
    assert stream.closed and stream.position == 0
