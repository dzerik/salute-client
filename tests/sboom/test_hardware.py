"""An isolated speaker emulator covers advertised features and connection failures."""

import asyncio
from contextlib import asynccontextmanager

import pytest

from salute_client.sboom import SpeakerHardware
from salute_client.sboom.iio import IioClient

CONTEXT = b'<context><device id="light"><channel id="illuminance0"/></device><device id="soc"><channel id="temp1"/></device></context>'
THERMAL = b'<context><device id="soc"><channel id="temp1"/></device></context>'
ZIGBEE = b"| 1 | test-id | 42 | sample | ready | Vendor | Relay | Battery | - | - | - | -52 |\n"
MATTER = b"| NodeId | XID | Serial number | Model ID | Can report RSSI | RSSI |\n| 0000000000000001 | xid | demo | Plug | yes | -61 |\n"


@asynccontextmanager
async def endpoint(handler):
    async with await asyncio.start_server(handler, "127.0.0.1", 0) as server:
        yield server.sockets[0].getsockname()[1]


class Speaker:
    def __init__(self):
        self.commands = []
        self.data = {
            "PRINT": CONTEXT,
            "READ light INPUT illuminance0 input": b"4\n123\x00",
            "READ soc INPUT temp1 input": b"6\n38700\x00",
            "zigbee version": b"Version 1",
            "zigbee list": ZIGBEE,
            "matter list": MATTER,
        }

    async def serve(self, reader, writer, hub=False):
        try:
            if hub:
                writer.write(b"CLI connection established\n")
                await writer.drain()
            while line := await reader.readline():
                command = line.decode().strip()
                self.commands.append(command)
                reply = self.data[command]
                writer.write(reply)
                await writer.drain()
                if hub or not reply:
                    break
        finally:
            writer.close()
            await writer.wait_closed()

    async def hub(self, reader, writer):
        await self.serve(reader, writer, True)

    @asynccontextmanager
    async def connect(self):
        async with endpoint(self.serve) as iio, endpoint(self.hub) as hub:
            yield SpeakerHardware("127.0.0.1", iio_port=iio, hub_port=hub)


async def test_read_only_probe_and_selected_polling():
    speaker = Speaker()
    async with speaker.connect() as hardware:
        cap = await hardware.async_probe()
        assert cap.any and cap.iio.has_illuminance and cap.iio.has_thermal
        assert cap.zigbee and cap.matter
        assert hardware.iio_reading.illuminance_lux == 123
        assert hardware.iio_reading.soc_temp_c == 38.7
        assert hardware.zigbee_devices[0].model == "Relay"
        assert hardware.matter_devices[0].rssi == -61
        assert sorted(speaker.commands) == sorted(speaker.data)
        speaker.commands.clear()
        await hardware.async_refresh(include_inventory=False)
        assert speaker.commands == [
            "READ light INPUT illuminance0 input",
            "READ soc INPUT temp1 input",
        ]


async def test_partial_sources_and_unsupported_replies():
    speaker = Speaker()
    speaker.data.update(
        {"PRINT": THERMAL, "zigbee version": b"Not found: zigbee version", "matter list": b""}
    )
    async with speaker.connect() as hardware:
        cap = await hardware.async_probe()
        assert cap.any and cap.iio.has_thermal and not cap.iio.has_illuminance
        assert not cap.zigbee and not cap.matter
        assert hardware.iio_reading.soc_temp_c == 38.7
        speaker.commands.clear()
        await hardware.async_refresh()
        assert speaker.commands == ["READ soc INPUT temp1 input"]


async def test_inventory_survives_transport_error_and_explicit_empty_clears_it():
    speaker = Speaker()
    async with speaker.connect() as hardware:
        await hardware.async_probe()
        speaker.data.update({"zigbee list": b"", "matter list": b"error: unavailable"})
        await hardware.async_refresh()
        assert hardware.zigbee_devices[0].model == "Relay"
        assert hardware.matter_devices[0].model == "Plug"
        speaker.data.update({"zigbee list": b"List empty", "matter list": b"Matter list is empty"})
        await hardware.async_refresh()
        assert hardware.zigbee_devices == hardware.matter_devices == []
        assert hardware.capabilities.zigbee and hardware.capabilities.matter


async def test_no_optional_services():
    async def closed(reader, writer):
        writer.close()
        await writer.wait_closed()

    async with endpoint(closed) as port:
        hardware = SpeakerHardware("127.0.0.1", iio_port=port, hub_port=port)
        assert not (await hardware.async_probe()).any
        await hardware.async_refresh()


async def test_cancellation_releases_stream():
    started = asyncio.Event()
    closed = asyncio.Event()

    async def wait_for_close(reader, writer):
        try:
            await reader.readline()
            started.set()
            await reader.read()
        finally:
            writer.close()
            await writer.wait_closed()
            closed.set()

    async with endpoint(wait_for_close) as port:
        async with asyncio.timeout(3):
            task = asyncio.create_task(IioClient("127.0.0.1", port).async_probe())
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await closed.wait()


async def test_only_hub_when_malformed_sensor_context():
    speaker = Speaker()
    speaker.data.update({"PRINT": b"<context><device></context>", "zigbee version": b"unavailable"})
    async with speaker.connect() as hardware:
        cap = await hardware.async_probe()
        assert cap.matter and not cap.zigbee and not cap.iio.any
        assert hardware.matter_devices[0].model == "Plug"
        assert speaker.commands.count("matter list") == 1
        assert "zigbee list" not in speaker.commands


async def test_missing_sensor_value_is_not_zero_and_does_not_hide_other_reading():
    speaker = Speaker()
    speaker.data["READ light INPUT illuminance0 input"] = b"-2\nerr\x00"
    async with speaker.connect() as hardware:
        await hardware.async_probe()
        assert hardware.iio_reading.illuminance_lux is None
        assert hardware.iio_reading.soc_temp_c == 38.7


async def test_cancel_probe_releases_all_pending_connections():
    waiting = set()
    ready = asyncio.Event()
    drained = asyncio.Event()

    async def hold(reader, writer):
        waiting.add(writer)
        if len(waiting) == 3:
            ready.set()
        try:
            await reader.read()
        finally:
            writer.close()
            await writer.wait_closed()
            waiting.remove(writer)
            if not waiting:
                drained.set()

    async with endpoint(hold) as port, asyncio.timeout(3):
        hw = SpeakerHardware("127.0.0.1", iio_port=port, hub_port=port)
        task = asyncio.create_task(hw.async_probe())
        await ready.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await drained.wait()
        assert not waiting


async def test_empty_hubs_are_supported_without_any_sensors():
    speaker = Speaker()
    speaker.data.update(
        {
            "PRINT": b"<context></context>",
            "zigbee list": b"List empty",
            "matter list": b"Matter list is empty",
        }
    )
    async with speaker.connect() as hardware:
        cap = await hardware.async_probe()
        assert not cap.iio.any
        assert cap.zigbee and cap.matter
        assert hardware.matter_devices == hardware.zigbee_devices == []


async def test_unknown_inventory_output_is_not_empty_and_bad_values_are_ignored():
    speaker = Speaker()
    async with speaker.connect() as hardware:
        await hardware.async_probe()
        speaker.data.update(
            {
                "READ light INPUT illuminance0 input": b"4\nNaN\x00",
                "zigbee list": b"connection lost",
                "matter list": b"unrecognized response",
            }
        )
        await hardware.async_refresh()
        assert hardware.iio_reading.illuminance_lux is None
        assert hardware.matter_devices[0].model == "Plug"
        assert hardware.zigbee_devices[0].model == "Relay"
