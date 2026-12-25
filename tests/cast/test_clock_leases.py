"""Общий PTP-сокет, повторные запросы и завершение работы владельца."""

import asyncio
import struct

import pytest

from salute_client.cast.clock import StarPtpClock
from salute_client.cast.errors import CastClockError

from .test_clock import ClockEndpoint


@pytest.fixture
def shared_clock():
    now = [1_000_000]
    endpoints = []

    async def factory(protocol):
        endpoint = ClockEndpoint(protocol, now)
        endpoints.append(endpoint)
        return endpoint

    clock = StarPtpClock(endpoint_factory=factory, now_us=lambda: now[0], probe_interval=0.001)
    return clock, now, endpoints


async def test_same_host_leases_share_endpoint_and_reply_limit(shared_clock):
    clock, now, endpoints = shared_clock
    address = ("10.0.0.1", 10001)
    first = await clock.async_acquire(address[0])
    second = await clock.async_acquire(address[0])
    try:
        (endpoint,) = endpoints
        await first.async_close()
        assert not endpoint.closed
        assert second.estimate.offset_us == 100_000

        before = len(endpoint.sent)
        for sequence, elapsed in enumerate((0, 19_999, 20_000)):
            now[0] = 1_000_000 + elapsed
            clock.datagram_received(struct.pack("<BH", 0x11, sequence), address)
        assert endpoint.sent[before:] == [
            (struct.pack("<BHQ", 0x12, 0, 1_000_000), address),
            (struct.pack("<BHQ", 0x12, 2, 1_020_000), address),
        ]
    finally:
        await clock.async_close()
        await second.async_close()

    assert endpoint.closed
    clock.connection_lost(None)
    with pytest.raises(CastClockError) as raised:
        clock.estimate(address[0])
    assert raised.value.diagnostic_code == "clock_not_ready"


async def test_impossible_sync_delay_uses_round_trip_midpoint():
    now = [1_000_000]

    class SkewedSyncEndpoint(ClockEndpoint):
        def sendto(self, packet, address):
            if packet[0] != 0x11:
                return
            _, seq = struct.unpack("<BH", packet)
            # Метка SYNC отстаёт на 100 мс при времени обмена 2 мс.
            sent = self.now[0]
            self.clock.datagram_received(struct.pack("<BHQ", 0x10, 0, sent - 100_000), address)
            self.now[0] += 2_000
            self.clock.datagram_received(struct.pack("<BHQ", 0x12, seq, sent + 1_000), address)

    async def factory(protocol):
        return SkewedSyncEndpoint(protocol, now)

    clock = StarPtpClock(endpoint_factory=factory, now_us=lambda: now[0], probe_interval=0.001)
    lease = await clock.async_acquire("10.0.0.1")
    try:
        assert lease.estimate.offset_us == 0
        assert lease.estimate.delay_us == 1_000
    finally:
        await lease.async_close()


async def test_old_lease_cannot_read_or_release_reopened_peer(shared_clock):
    clock, _, endpoints = shared_clock
    host = "10.0.0.1"
    old = await clock.async_acquire(host)
    await clock.async_close()
    current = await clock.async_acquire(host)
    try:
        assert endpoints[0].closed
        with pytest.raises(CastClockError):
            _ = old.estimate
        with pytest.raises(CastClockError):
            _ = old.running_estimate

        await old.async_close()
        assert not endpoints[1].closed
        assert current.estimate.offset_us == 100_000
    finally:
        await current.async_close()
        await clock.async_close()
    assert endpoints[1].closed


async def test_pending_acquire_cleanup_cannot_release_reopened_peer():
    now = [1_000_000]
    endpoints = []
    opened = asyncio.Event()

    async def factory(protocol):
        endpoint = ClockEndpoint(protocol, now)
        endpoint.reply = bool(endpoints)  # Первый запрос остаётся без синхронизации.
        endpoints.append(endpoint)
        opened.set()
        return endpoint

    clock = StarPtpClock(endpoint_factory=factory, now_us=lambda: now[0], probe_interval=0.001)
    host = "10.0.0.1"
    pending = asyncio.create_task(clock.async_acquire(host))
    try:
        await asyncio.wait_for(opened.wait(), timeout=2)
        # Новый захват конкурирует с завершением первой операции.
        _, current = await asyncio.gather(clock.async_close(), clock.async_acquire(host))
        with pytest.raises(CastClockError) as raised:
            await asyncio.wait_for(pending, timeout=1)
        assert raised.value.diagnostic_code == "clock_closed"

        assert not endpoints[1].closed
        assert current.estimate.offset_us == 100_000
        await current.async_close()
        assert endpoints[1].closed
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
        await clock.async_close()


async def test_shutdown_wakes_pending_acquire_without_waiting_for_timeout():
    opened = asyncio.Event()

    class SilentEndpoint:
        def sendto(self, packet, address):
            opened.set()

        def close(self):
            pass

    async def factory(protocol):
        return SilentEndpoint()

    clock = StarPtpClock(endpoint_factory=factory)
    pending = asyncio.create_task(clock.async_acquire("10.0.0.1"))
    await asyncio.wait_for(opened.wait(), 1)
    await clock.async_close()
    with pytest.raises(CastClockError) as raised:
        await asyncio.wait_for(pending, 1)
    assert raised.value.diagnostic_code == "clock_closed"
