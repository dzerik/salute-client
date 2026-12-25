"""Fragmented, incomplete and oversized hub and IIO replies."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from salute_client.sboom import (
    HubClient,
    IioCapability,
    IioClient,
    IioReading,
    MatterDevice,
    ZigbeeDevice,
)


@pytest.fixture
def stream(monkeypatch):
    reader = AsyncMock(spec=asyncio.StreamReader)
    writer = Mock(spec=asyncio.StreamWriter)
    monkeypatch.setattr(asyncio, "open_connection", AsyncMock(return_value=(reader, writer)))
    return reader, writer


async def test_zigbee_list_joins_chunks_and_keeps_device_without_signal(stream):
    reader, writer = stream
    reader.read.side_effect = [
        b"CLI connection established\n",
        TimeoutError(),
        b"| # | IEEE Address | NWK | XID | State | Manufacturer name | Model ID | Pwr src | OTA | App | Update | RSSI |\n",
        b"| broken |\n| 1 | abc | 13 | xid | ready | Vendor | Re",
        b"lay | Battery | - | - | - | N/A |\n",
        TimeoutError(),
    ]
    assert await HubClient("speaker.local").async_list_devices() == [
        ZigbeeDevice(
            ieee="abc",
            nwk="13",
            state="ready",
            manufacturer="Vendor",
            model="Relay",
            power_source="Battery",
            rssi=None,
        )
    ]
    writer.write.assert_called_once_with(b"zigbee list\n")
    writer.wait_closed.assert_awaited_once()


async def test_matter_without_rssi_returns_both_rows_and_original_table(stream):
    reader, writer = stream
    table = "| NodeId | XID | Serial number | Model ID |\n| 000000000000abcd | x | ABC | Plug |\n"
    reader.read.side_effect = [TimeoutError(), table.encode(), b""]
    devices, original = await HubClient("speaker.local").async_matter_list()
    assert devices == [
        MatterDevice(node_id="000000000000abcd", xid="x", serial="ABC", model="Plug", rssi=None)
    ]
    assert original == table.strip()
    writer.write.assert_called_once_with(b"matter list\n")


async def test_unreachable_hub_is_not_a_supported_matter_service(monkeypatch):
    monkeypatch.setattr(asyncio, "open_connection", AsyncMock(side_effect=ConnectionRefusedError))
    assert not await HubClient("speaker.local").async_matter_probe()


async def test_oversized_hub_reply_does_not_clear_inventory(stream):
    reader, writer = stream
    reader.read.side_effect = [TimeoutError(), b"list is empty\n", *([b"x" * 4096] * 256)]
    assert await HubClient("speaker.local").async_list_devices() is None
    writer.wait_closed.assert_awaited_once()


async def test_probe_ignores_invalid_device_ids_and_reads_until_context_closes(stream):
    reader, writer = stream
    reader.read.side_effect = [
        b'<context><device id="no spaces"><channel id="temp1"/></device>',
        b'<device id="iio:device0"><channel id="illuminance0"/></device></context>',
    ]
    capability = await IioClient("speaker.local").async_probe()
    assert capability == IioCapability(illuminance_device="iio:device0")
    writer.write.assert_called_once_with(b"PRINT\r\n")
    writer.wait_closed.assert_awaited_once()


@pytest.mark.parametrize("reply", [b"", TimeoutError(), b"3\n\x00", b"bad\n24\x00", b"4\nabc\x00"])
async def test_missing_or_unreadable_light_value_is_not_zero(stream, reply):
    reader, writer = stream
    reader.read.side_effect = [reply]
    cap = IioCapability(illuminance_device="light")
    assert await IioClient("speaker.local").async_read(cap) == IioReading()
    writer.write.assert_called_once_with(b"READ light INPUT illuminance0 input\r\n")
    writer.wait_closed.assert_awaited_once()


async def test_oversized_iio_reply_discards_even_a_numeric_prefix_and_closes_stream(stream):
    reader, writer = stream
    reader.read.side_effect = [b"3\n45", *([b" " * 4096] * 256)]
    cap = IioCapability(illuminance_device="light")
    assert await IioClient("speaker.local").async_read(cap) == IioReading()
    writer.wait_closed.assert_awaited_once()


async def test_empty_iio_probe_returns_no_capabilities(stream):
    reader, _ = stream
    reader.read.return_value = b""
    assert await IioClient("speaker.local").async_probe() == IioCapability()
