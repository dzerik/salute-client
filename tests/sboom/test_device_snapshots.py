"""GET_STATE snapshots and partial updates from the companion protocol."""

import json

import pytest

from salute_client.sboom import (
    DeviceState,
    SberSpeakerClient,
    SpeakerState,
    merge_stereo_device_state,
    state_has_stereo_update,
    track_from_state,
)


def _snapshot(**fields):
    state = SberSpeakerClient.parse_state(json.dumps(fields).encode())
    assert state is not None and state.device is not None
    return state


def test_get_state_distinguishes_false_flags_from_unknown(device_state_raw):
    state = SberSpeakerClient.parse_state(device_state_raw)
    assert (state.volume_percent, state.muted) == (3, False)
    device = state.device
    assert (device.led_brightness, device.led_on, device.sleep_state) == (100, True, "working")
    assert (device.alarms_count, device.timers_count, device.alarm_ringing) == (0, 0, False)
    assert (device.assistant_character, device.assistant_auto_volume) == ("afina", False)
    assert device.app_stack == ["music", "voice_auth"]
    assert device.active_app == "music"
    assert device.foreground_app is None
    assert (device.network_type, device.network_ip) == ("WIFI", "0.0.0.0")
    assert device.multiroom_mode == "NONE"
    assert device.stereo_pair_active is False
    assert device.proactivity_notification is False
    assert device.is_subscription_device is False
    assert device.home_security is False
    assert device.in_morning_show is False
    assert device.morning_show_from is False
    assert device.sbercast_enabled is None


def test_linked_devices_and_foreground_are_independent_of_active_player():
    device = _snapshot(
        sbercast={"enabled": True, "devices": [{"id": "tv"}]},
        deviceGroups={"soundBar": {"id": "bar"}},
        deviceSelector={"castGroup": ["tv"], "roomGroup": [], "dsGroup": "invalid", "other": [1]},
        current_app={"app_info": {"systemName": "settings"}},
        background_apps=[
            None,
            {},
            {"app_info": {"systemName": "music"}, "state": {"player": {"playing": False}}},
            {"app_info": {"systemName": "radio"}, "state": {"player": {"playing": True}}},
        ],
    ).device
    assert device.sbercast_enabled is True
    assert device.sbercast_devices == [{"id": "tv"}]
    assert device.soundbar_group == {"id": "bar"}
    assert device.selector_groups == {"castGroup": ["tv"]}
    assert device.app_stack == ["music", "radio"]
    assert (device.active_app, device.foreground_app) == ("radio", "settings")


def test_time_location_and_user_settings_keep_zero_values():
    device = _snapshot(
        time={"timezone_id": "UTC", "timezone_offset_sec": 0},
        timesync={"unixtime": 1700000000.5},
        location={"lat": 0, "lon": -12.5, "accuracy": 3.8, "source": "wifi"},
        device_segments=["stable", "test"],
        user_settings={
            "age_mode": "child",
            "multi_profile": True,
            "enable_child_voice_explicit": False,
        },
        reminders={"reminders": [{"id": "r1"}]},
    ).device
    assert (device.timezone_id, device.timezone_offset_sec) == ("UTC", 0)
    assert device.device_unixtime == 1700000000.5
    assert (device.latitude, device.longitude) == (0.0, -12.5)
    assert (device.location_accuracy, device.location_source) == (4, "wifi")
    assert device.firmware_channel == "stable, test"
    assert device.age_mode == "child" and device.multi_profile is True
    assert device.child_voice_explicit is False
    assert device.reminders == {"reminders": [{"id": "r1"}]}


def test_incomplete_subsystems_preserve_unknown_values():
    device = _snapshot(
        alarm={"alarms": [{"id": 5}], "timers": [{}, {}]},
        sbercast={"devices": "unknown"},
        assistant={},
        morning_show={},
        user_settings={},
        time={"timezone_offset_sec": "3600"},
        timesync={"unixtime": None},
        location={"lat": 45, "accuracy": "unknown"},
    ).device
    assert (device.alarms_count, device.timers_count) == (1, 2)
    assert device.alarm_ringing is None
    assert device.sbercast_devices == []
    assert device.assistant_auto_volume is device.morning_show_from is None
    assert device.multi_profile is device.child_voice_explicit is None
    assert device.device_unixtime is device.timezone_offset_sec is None
    assert device.latitude is device.longitude is device.location_accuracy is None


def test_stereo_rejects_malformed_updates_without_refreshing_or_erasing_trusted_fields():
    valid = _snapshot(
        multiroom={
            "mode": "STEREO",
            "stereoPair": {
                "active": True,
                "channelFromConfig": " Left ",
                "pairDeviceFromConfig": " peer ",
            },
        }
    )
    invalid = _snapshot(
        multiroom={
            "mode": 0,
            "stereoPair": {
                "active": 1,
                "channelFromConfig": "middle",
                "pairDeviceFromConfig": "x" * 257,
            },
        }
    )
    assert state_has_stereo_update(valid)
    assert not state_has_stereo_update(invalid)
    assert invalid.device.stereo_fields_present == {
        "invalid_multiroom_mode",
        "invalid_stereo_pair_active",
        "invalid_stereo_pair_channel",
        "invalid_stereo_pair_device",
    }
    merged = merge_stereo_device_state(valid.device, invalid.device)
    assert (merged.multiroom_mode, merged.stereo_pair_active) == ("STEREO", True)
    assert (merged.stereo_pair_channel, merged.stereo_pair_device) == ("left", "peer")
    assert (
        merged.stereo_fields_present
        == valid.device.stereo_fields_present | invalid.device.stereo_fields_present
    )
    assert invalid.device.stereo_pair_device is None

    correction = _snapshot(multiroom={"stereoPair": {"active": False}})
    assert state_has_stereo_update(correction)
    repaired = merge_stereo_device_state(merged, correction.device)
    assert repaired.stereo_pair_active is False
    assert merged.stereo_pair_active is True
    assert repaired.stereo_fields_present == merged.stereo_fields_present - {
        "invalid_stereo_pair_active"
    }


@pytest.mark.parametrize("clear", [None, "  "])
def test_explicit_peer_clear_survives_unrelated_snapshots(clear):
    original = DeviceState(
        stereo_pair_active=True, stereo_pair_device="peer", stereo_pair_channel="right"
    )
    removal = _snapshot(
        multiroom={
            "mode": None,
            "stereoPair": {
                "pairDeviceFromConfig": clear,
                "channelFromConfig": clear,
            },
        }
    )
    assert state_has_stereo_update(removal)
    cleared = merge_stereo_device_state(original, removal.device)
    unrelated = _snapshot(multiroom={}, network={"ip": "192.0.2.1"})
    assert not state_has_stereo_update(unrelated)
    updated = merge_stereo_device_state(cleared, unrelated.device)
    assert updated.network_ip == "192.0.2.1"
    assert updated.stereo_pair_active is True
    assert updated.stereo_pair_device is updated.stereo_pair_channel is None
    assert updated.stereo_fields_present == {
        "stereo_pair_active",
        "stereo_pair_device",
        "stereo_pair_channel",
        "multiroom_mode",
    }


def test_invalid_first_snapshot_survives_until_valid_peer_arrives():
    broken = _snapshot(multiroom={"stereoPair": {"pairDeviceFromConfig": 42}})
    state = merge_stereo_device_state(None, broken.device)
    partial = _snapshot(multiroom={"stereoPair": {}})
    state = merge_stereo_device_state(state, partial.device)
    assert state.stereo_fields_present == {"invalid_stereo_pair_device"}
    peer = "x" * 256
    valid = _snapshot(multiroom={"stereoPair": {"pairDeviceFromConfig": peer}})
    state = merge_stereo_device_state(state, valid.device)
    assert state.stereo_fields_present == {"stereo_pair_device"}
    assert state.stereo_pair_device == peer


def test_absent_and_manual_device_snapshots_have_distinct_merge_semantics():
    old = DeviceState(stereo_pair_device="peer")
    assert not state_has_stereo_update(SpeakerState(volume_percent=50))
    assert merge_stereo_device_state(old, None) == old
    complete = DeviceState()
    assert state_has_stereo_update(SpeakerState(device=complete))
    assert merge_stereo_device_state(old, complete) == complete


def _app(name="music", **player):
    return {"app_info": {"systemName": name}, "state": {"player": player}}


def test_track_prefers_playing_bluetooth_over_paused_music():
    track = track_from_state(
        {
            "background_apps": [
                _app(playing=False, info={"title": "old"}),
                _app(
                    "bluetooth_media_control",
                    playing=True,
                    playingPending=True,
                    position=4.5,
                    duration=60,
                    info={"title": "current", "artists": "Artist", "releases": "Album"},
                ),
            ]
        }
    )
    assert track.playing and track.playing_known and track.buffering
    assert track.title == "current"
    assert track.media_source == "BLUETOOTH"
    assert (track.artists, track.album) == (["Artist"], "Album")
    assert (track.position_sec, track.duration_sec) == (4, 60)


def test_paused_radio_keeps_station_without_progress_or_track_id():
    track = track_from_state(
        {
            "background_apps": [
                _app(playing=False, info={"title": "", "stationName": "FM"}, duration=0),
                _app("bluetooth_media_control", playing=False, info={"title": "older"}),
            ]
        }
    )
    assert track.playing_known and not track.playing
    assert (track.media_source, track.station_name) == ("RADIO", "FM")
    assert track.track_id is track.title is track.duration_sec is None


def test_missing_playing_flag_is_not_an_explicit_pause():
    track = track_from_state(
        {
            "background_apps": [
                _app(
                    info={
                        "trackId": 15,
                        "artists": [{}, None, {"name": "A"}],
                        "releases": [{"name": "B"}],
                        "playlistTitle": "Collection",
                        "playlistType": "album",
                        "mediaSource": "MUSIC",
                    }
                )
            ]
        }
    )
    assert not track.playing_known
    assert (track.track_id, track.media_source, track.artists, track.album) == (
        "15",
        "MUSIC",
        ["A"],
        "B",
    )
    assert (track.playlist_title, track.playlist_type) == ("Collection", "album")


def test_ignore_non_media_and_unidentifiable_players():
    assert track_from_state({}) is None
    assert (
        track_from_state(
            {
                "background_apps": [
                    None,
                    _app("morning_show", playing=True, info={"title": "show"}),
                    {"app_info": {"systemName": "music"}},
                    _app(),
                    _app(info={"artists": "A"}),
                ]
            }
        )
        is None
    )
