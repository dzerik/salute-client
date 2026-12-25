"""Regression cases for speaker-specific queue and track payloads."""

import json

import pytest

from salute_client.sboom import QueueTrack, SberSpeakerClient
from salute_client.sboom._tlv import field


@pytest.mark.parametrize("size", [31, 32, 126, 127, 128])
def test_queue_does_not_depend_on_json_length(size):
    # A printable length byte can make the complete nested message look like text.
    data = b'[{"trackId":7,"explicit":true}]'.ljust(size)
    raw = field(5, 2, field(17, 2, field(5, 2, data)))
    assert SberSpeakerClient.parse_queue(raw) == [QueueTrack("7", True)]


@pytest.mark.parametrize(
    ("artist", "release", "artists", "album"),
    [("Test Artist", "Test Album", ["Test Artist"], "Test Album"), ("", "", [], None)],
)
def test_parse_track_accepts_bluetooth_artist_and_release_strings(artist, release, artists, album):
    raw = json.dumps(
        {"trackId": 15, "provider": "bluetooth", "artists": artist, "releases": release}
    ).encode()
    track = SberSpeakerClient.parse_track(raw)
    assert track.track_id == "15"
    assert (track.artists, track.album) == (artists, album)
    assert track.artist_ids == [] and track.release_id is None


def test_parse_track_skips_bad_entries_without_losing_valid_metadata():
    raw = json.dumps(
        {
            "trackId": 15,
            "artists": [None, {"name": "Test Artist", "id": 1}],
            "releases": [None, {"name": "Test Album", "id": 2}],
        }
    ).encode()
    track = SberSpeakerClient.parse_track(raw)
    assert (track.artists, track.artist_ids) == (["Test Artist"], ["1"])
    assert (track.album, track.release_id) == ("Test Album", "2")


@pytest.mark.parametrize("releases", [[], [None, False]])
def test_track_without_a_usable_release_keeps_its_identity(releases):
    raw = json.dumps({"trackId": 15, "title": "Single", "releases": releases}).encode()
    track = SberSpeakerClient.parse_track(raw)
    assert (track.track_id, track.title) == ("15", "Single")
    assert track.album is track.release_id is None
