"""Discovery uses public StarOS TXT fields and never contacts the announced host."""

import pytest

from salute_client.sboom import STAROS_SERVICE_TYPE, parse_discovery


@pytest.mark.parametrize(
    ("code", "label"),
    [
        ("sberboom-r2", "SberBoom Home"),
        ("aura", "СберБум 2.0"),
        ("TV", "TV"),
        ("unknown", "SberBoom"),
    ],
)
def test_staros_announcement(code, label):
    device = parse_discovery(
        "speaker.local",
        20005,
        {b"id": b"unit-2", b"type": code.encode(), b"name": b"", b"v": b"1.0"},
        service_type="_STAROS._TCP.local",
        product_name={"sberboom-r2": "SberBoom Home", "aura": "СберБум 2.0"}.get,
    )
    assert device is not None
    assert (device.device_id, device.model, device.name) == ("unit-2", code, label)
    assert (device.host, device.port, device.firmware) == ("speaker.local", 20005, "1.0")
    assert STAROS_SERVICE_TYPE == "_staros._tcp.local."


def test_announcement_with_mixed_fields_preserves_identity_and_name():
    info = parse_discovery(
        "speaker.local",
        None,
        {"id": b"ID", b"name": "Комната", "type": "aura", b"v": None, bytes([255]): "skip"},
        product_name=lambda code: "СберБум 2.0",
    )
    assert info is not None
    assert info.name == "Комната"
    assert info.model == "aura"
    assert info.port == 20000 and info.firmware is None
    other = parse_discovery("other.local", 0, {"id": b"other", "type": "aura"})
    assert other is not None and other.device_id != info.device_id


def test_skip_incomplete_or_unrelated_announcements():
    assert parse_discovery("host", 20000, None) is None
    assert parse_discovery("host", 20000, {"name": "TV"}) is None
    assert parse_discovery("host", 20000, {"id": ""}) is None
    assert parse_discovery("host", 20000, {"id": "id"}, service_type="_http._tcp.local.") is None


def test_binary_id_uses_same_stable_hex_value():
    device = parse_discovery("host", 0, {b"id": bytes([251, 222]), b"type": b"r2"})
    assert device is not None
    assert device.device_id == "fbde"
