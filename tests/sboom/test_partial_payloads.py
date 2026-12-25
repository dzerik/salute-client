"""Companion responses with truncated fields and partially valid JSON."""

import json

import pytest

from salute_client.sboom import BluetoothDevice, QueueTrack, SberSpeakerClient
from salute_client.sboom._tlv import decode, decode_repeated, field


@pytest.mark.parametrize(
    "tail", [b"\x80", b"\x10\x80", b"\x12\x80"], ids=["key", "value", "length"]
)
def test_truncated_varint_keeps_complete_fields(tail):
    raw = field(1, 0, 7) + tail
    assert decode(raw) == {1: 7}
    assert decode_repeated(raw) == {1: [7]}


def test_repeated_fixed32_fields_preserve_raw_payloads_in_order():
    raw = field(1, 5, 1.0) + field(1, 5, 1.5)
    assert decode_repeated(raw) == {1: [b"\x00\x00\x80?", b"\x00\x00\xc0?"]}


def test_length_delimited_field_rejects_numeric_payload():
    with pytest.raises(TypeError, match="bytes"):
        field(5, 2, 42)


def test_json_after_binary_brace_ignores_nested_non_state_fields():
    body = rb'{"volume":{"percent":null},"background_apps":[],"name":"\"}"}'
    state = SberSpeakerClient.parse_state(b'{bad}{"id":7}' + body)
    assert state.raw_state_json == body.decode()
    assert state.device.app_stack == []
    assert state.volume_percent is state.muted is None


@pytest.mark.parametrize("prefix", [b"", b"{" * 8])
def test_volume_fallback_skips_nested_json_in_incomplete_snapshot(prefix):
    payload = prefix + b'{"network":{},"volume":{"muted":true,"percent":12}'
    state = SberSpeakerClient.parse_state(payload)
    assert (state.muted, state.volume_percent) == (True, 12)
    assert state.device is None


@pytest.mark.parametrize("raw", [b'{"trackId":3,}', b'{"trackId":3', b'{"extra":"trackId":3}'])
def test_numeric_id_alone_does_not_make_a_valid_track(raw):
    assert SberSpeakerClient.parse_track(raw) is None


@pytest.mark.parametrize("tail", [b"", b",}"])
def test_broken_player_keeps_complete_track_but_discards_playback_status(tail):
    raw = b'{"player":{"playing":true,"info":{"trackId":3,"releases":[{"title":"Album"}]}' + tail
    track = SberSpeakerClient.parse_track(raw)
    assert track.track_id == "3" and track.album == "Album"
    assert track.release_id is None
    assert not track.playing_known


def test_empty_position_and_unreadable_speed_do_not_imply_defaults():
    raw = b'{"trackId":3,"position":{},"playbackSpeedRate":"unknown"}'
    track = SberSpeakerClient.parse_track(raw)
    assert track.position_sec is track.position_ts_ms is track.playback_speed is None


@pytest.mark.parametrize("position", [None, 0])
def test_outer_position_is_independent_of_timestamp(position):
    raw = json.dumps({"player": {"info": {"trackId": 3}, "position": position}}).encode()
    track = SberSpeakerClient.parse_track(raw)
    assert track.position_sec == position
    assert track.position_ts_ms is None


@pytest.mark.parametrize("arr", [field(5, 0, 1), field(5, 2, b"["), field(5, 2, b'{"trackId":5}')])
def test_queue_requires_json_array(arr):
    assert SberSpeakerClient.parse_queue(field(5, 2, field(17, 2, arr))) == []


def test_queue_skips_invalid_entries_without_losing_order_or_duplicates():
    arr = field(5, 2, b'[null,{"trackId":5},{},{"trackId":null},{"trackId":"5","explicit":true}]')
    body = field(4, 2, b"\x04\x05") + arr + field(6, 0, 0)
    raw = field(5, 2, field(17, 2, body))
    assert SberSpeakerClient.parse_queue(raw) == [QueueTrack("5", False), QueueTrack("5", True)]


def test_paired_devices_skip_invalid_entries_and_ignore_other_operations():
    invalid = field(1, 0, 42) + field(1, 2, field(2, 2, b"no mac"))
    valid = field(1, 2, field(1, 2, b"00:00:00:00:00:01"))
    raw = field(5, 2, field(19, 2, invalid + valid))
    assert SberSpeakerClient.parse_scanned_bt(raw) == []
    assert SberSpeakerClient.parse_paired_bt(raw) == [
        BluetoothDevice(mac="00:00:00:00:00:01", name="", connected=False)
    ]
