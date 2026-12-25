"""Public companion commands and socket-level ordering guarantees."""

import asyncio
import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from salute_client.sboom import (
    BluetoothDevice,
    PairTimeout,
    SberSpeakerClient,
    api,
    play_deeplink,
    validate_before_send,
)
from salute_client.sboom._tlv import decode, field


@pytest.fixture
def speaker():
    client = SberSpeakerClient("speaker.local")
    client._ws = AsyncMock()
    return client


@pytest.mark.parametrize(
    ("command", "args", "code"),
    [
        ("mute", (), 0),
        ("unmute", (), 1),
        ("next", (), 2),
        ("prev", (), 3),
        ("play", (), 4),
        ("pause", (), 5),
        ("like", (), 6),
        ("remove_like", (), 7),
        ("shuffle", (True,), 9),
        ("shuffle", (False,), 10),
        ("repeat", ("none",), 11),
        ("repeat", ("off",), 11),
        ("repeat", ("unknown",), 11),
        ("repeat", ("playlist",), 12),
        ("repeat", ("ALL",), 12),
        ("repeat", ("track",), 13),
        ("repeat", ("one",), 13),
        ("dislike", (), 14),
        ("remove_dislike", (), 15),
    ],
)
async def test_media_action_wire_codes(speaker, command, args, code):
    await getattr(speaker, "media_" + command)(*args)
    speaker._ws.send.assert_awaited_once()
    packet = decode(speaker._ws.send.await_args.args[0])
    assert packet[5] == {16: {1: code}}


async def test_getters_send_distinct_operations_and_parse_their_own_replies(
    speaker, device_state_raw, real_track_money_raw, queue_raw
):
    mac = "00:00:00:00:00:01"
    paired = field(1, 2, mac.encode()) + field(2, 2, b"headset") + field(3, 0, 1)
    replies = {
        12: device_state_raw,
        10: real_track_money_raw,
        17: queue_raw,
        19: field(5, 2, field(19, 2, field(1, 2, paired))),
    }
    request_ids = set()

    async def respond(raw, msg_id, timeout):
        packet = decode(raw)
        assert packet[2] == msg_id and msg_id not in request_ids
        request_ids.add(msg_id)
        ((op, request),) = packet[5].items()
        assert request == {1: ""}
        return replies.pop(op)

    speaker.send_raw_request = respond
    assert (await speaker.get_state()).volume_percent == 3
    assert (await speaker.get_metadata()).track_id == "1001"
    assert (await speaker.get_queue())[0].track_id == "112774234"
    assert await speaker.get_paired_bt_devices() == [
        BluetoothDevice(mac=mac, name="headset", connected=True)
    ]
    assert not replies


@pytest.mark.parametrize(
    ("response", "success"),
    [
        (field(4, 2, b"OK"), True),
        (field(4, 2, field(1, 2, b"OK")), True),
        (field(4, 2, b"ParseError"), False),
        (field(4, 0, 1), False),
    ],
)
async def test_deeplink_uses_server_action_and_requires_acknowledgment(speaker, response, success):
    speaker.send_raw_request = AsyncMock(return_value=response)
    assert await play_deeplink(speaker, "livetv://hdmi") is success
    raw, msg_id = speaker.send_raw_request.await_args.args
    packet = decode(raw)
    assert packet[2] == msg_id and 3 not in packet
    body = json.loads(packet[4][1])
    assert (body["name"], body["payload"]) == ("DEEPLINK", {"deeplink": "livetv://hdmi"})


async def test_queued_command_is_revalidated_after_waiting_for_socket(speaker):
    allowed = True
    entered = asyncio.Event()

    def check():
        if not allowed:
            raise ValueError("stale target")

    async def queued():
        with validate_before_send(check):
            entered.set()
            await speaker.media_play()

    async with speaker._lock:
        task = asyncio.create_task(queued())
        await entered.wait()
        allowed = False
    with pytest.raises(ValueError, match="stale target"):
        await task
    speaker._ws.send.assert_not_awaited()


async def test_validation_scopes_nest_and_do_not_leak_into_child_tasks(speaker):
    events = []
    with validate_before_send(lambda: events.append("outer")):
        with validate_before_send(lambda: events.append("inner")):
            await asyncio.create_task(speaker.keep_alive())
            assert events == []
            await speaker.media_pause()
        await speaker.media_mute()
    await speaker.media_unmute()
    assert events == ["inner", "outer", "outer"]
    assert decode(speaker._ws.send.await_args_list[0].args[0])[5] == {18: {1: ""}}


async def test_rejected_request_does_not_register_a_waiter_or_poison_subsequent_writes(speaker):
    def reject():
        raise ValueError("stale target")

    with pytest.raises(ValueError, match="stale target"), validate_before_send(reject):
        await speaker.get_queue()
    assert not speaker._pending
    speaker._ws.send.assert_not_awaited()
    await speaker.keep_alive()
    speaker._ws.send.assert_awaited_once()


@pytest.mark.parametrize("command", ["pair_with_button", "keep_alive", "get_state"])
async def test_disconnected_client_refuses_commands(command):
    client = SberSpeakerClient("speaker.local")
    with pytest.raises(RuntimeError, match="not connected"):
        await getattr(client, command)()


async def test_pairing_refuses_to_compete_with_listener(speaker):
    speaker.start_listening()
    try:
        with pytest.raises(RuntimeError, match="listen-loop"):
            await speaker.pair_with_button()
        speaker._ws.send.assert_not_awaited()
    finally:
        await speaker.close()


def _pair_response(step, status, token=b""):
    body = field(1, 0, status) + field(2, 2, token)
    return field(5, 2, field(step, 2, body))


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (_pair_response(4, 3), "already active"),
        (_pair_response(4, 5), "disabled"),
        (TimeoutError(), "timed out"),
    ],
)
async def test_pairing_failure_allows_retry_on_same_socket(speaker, failure, message):
    token = b"a-valid-test-value"
    speaker._ws.recv.side_effect = [failure, _pair_response(4, 2, token)]
    with pytest.raises(PairTimeout, match=message):
        await speaker.pair_with_button()
    assert speaker.pin_access_token is None
    assert await speaker.pair_with_button() == token.decode()
    assert speaker.pin_access_token == token.decode()


async def test_pairing_skips_unrelated_frames_and_short_tokens(speaker, caplog):
    token = b"example-test-pairing-value"
    speaker._ws.recv.side_effect = [
        "notice",
        _pair_response(4, 99),
        _pair_response(6, 99),
        _pair_response(4, 2, b"short"),
        _pair_response(6, 1, b"short"),
        _pair_response(6, 1, token),
    ]
    with caplog.at_level(logging.DEBUG):
        assert await speaker.pair_with_button() == token.decode()
    assert token.decode() not in caplog.text
    assert "short" not in caplog.text


@pytest.mark.parametrize(("percent", "encoded"), [(-1, 0), (30, 30), (101, 100)])
async def test_volume_is_bounded_before_varint_encoding(speaker, percent, encoded):
    await speaker.set_volume(percent)
    assert decode(speaker._ws.send.await_args.args[0])[5] == {14: {1: encoded}}


async def test_repeated_connect_preserves_current_socket(speaker):
    current = speaker._ws
    with pytest.raises(RuntimeError, match="already connected"):
        await speaker.connect()
    assert speaker._ws is current
    current.close.assert_not_awaited()


async def test_expired_pairing_deadline_skips_receive(monkeypatch, speaker):
    monkeypatch.setattr("salute_client.sboom.api.PAIR_BUTTON_TIMEOUT_SEC", 0)
    with pytest.raises(PairTimeout, match="timed out"):
        await speaker.pair_with_button()
    speaker._ws.recv.assert_not_awaited()


@pytest.mark.parametrize("backend", ["legacy", "modern", "opaque"])
async def test_user_agent_uses_compatible_websocket_keyword(monkeypatch, backend):
    socket = AsyncMock()
    received = {}

    async def legacy(url, *, extra_headers, **kwargs):
        received.update(extra_headers)
        return socket

    async def modern(url, *, additional_headers, **kwargs):
        received.update(additional_headers)
        return socket

    monkeypatch.setattr(api.websockets, "connect", modern if backend == "modern" else legacy)
    if backend == "opaque":
        # Some wrappers do not expose an inspectable signature.
        monkeypatch.setattr(api, "inspect", SimpleNamespace(signature=Mock(side_effect=ValueError)))
    monkeypatch.setattr(api, "_HEADERS_KWARG", api._detect_headers_kwarg())
    async with SberSpeakerClient("speaker.local"):
        assert received["User-Agent"] == "WebSocket++/0.8.2"
    socket.close.assert_awaited_once()
