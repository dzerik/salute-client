"""Local speaker control. Pair once, then reuse the saved client identity."""

from ._deeplink import play_deeplink, send_server_action
from ._models import BluetoothDevice, DeviceState, QueueTrack, SpeakerState, TrackInfo
from ._parsers import merge_stereo_device_state, state_has_stereo_update, track_from_state
from .api import PairTimeout, SberSpeakerClient, validate_before_send
from .capabilities import SpeakerCapabilities, SpeakerHardware
from .discovery import (
    STAROS_SERVICE_TYPE,
    StarOSDevice,
    StarOSIdentityError,
    StarOSResolver,
    parse_discovery,
)
from .hub import HubClient, MatterDevice, ZigbeeDevice
from .iio import IioCapability, IioClient, IioReading
from .raw_channel import RawChannel

__all__ = [
    "STAROS_SERVICE_TYPE",
    "BluetoothDevice",
    "DeviceState",
    "HubClient",
    "IioCapability",
    "IioClient",
    "IioReading",
    "MatterDevice",
    "PairTimeout",
    "QueueTrack",
    "RawChannel",
    "SberSpeakerClient",
    "SpeakerCapabilities",
    "SpeakerHardware",
    "SpeakerState",
    "StarOSDevice",
    "StarOSIdentityError",
    "StarOSResolver",
    "TrackInfo",
    "ZigbeeDevice",
    "merge_stereo_device_state",
    "parse_discovery",
    "play_deeplink",
    "send_server_action",
    "state_has_stereo_update",
    "track_from_state",
    "validate_before_send",
]
