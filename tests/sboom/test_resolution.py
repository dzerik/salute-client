"""Casting must never choose a speaker by its display name or IP alone."""

from dataclasses import replace
from unittest.mock import AsyncMock, call

import pytest

from salute_client.sboom import StarOSDevice, StarOSIdentityError, StarOSResolver

AURA = StarOSDevice("192.0.2.1", 20000, "SN1", "aura", "Kitchen", None)


async def resolve(resolver, *, active=None, saved=None, probe=None, discover=None):
    return await resolver.resolve(
        "SN1",
        "aura",
        active=active,
        configured=saved,
        probe=probe or AsyncMock(side_effect=AssertionError),
        discover=discover or AsyncMock(side_effect=AssertionError),
    )


@pytest.mark.parametrize("device_id", ["SN1", "aura_SN1"])
async def test_live_exact_peer_precedes_all_lookups(device_id):
    resolver = StarOSResolver()
    resolver.remember("SN1", "aura", "192.0.2.2")
    active = replace(AURA, device_id=device_id, model=None)
    assert await resolve(resolver, active=active, saved=AURA) == AURA.host


@pytest.mark.parametrize(
    "change",
    [
        {"device_id": "wrong_SN1"},
        {"device_id": "SN2"},
        {"model": "other"},
        {"port": 1234},
        {"host": "::1"},
        {"host": "0.0.0.0"},
        {"host": "127.0.0.1"},
        {"host": "224.0.0.1"},
        {"host": "speaker.local"},
        {"host": "169.254.1.1"},
    ],
)
async def test_unrelated_or_invalid_endpoints_are_skipped(change):
    wrong = replace(AURA, **change)
    assert (
        await resolve(
            StarOSResolver(), active=wrong, saved=wrong, discover=AsyncMock(return_value=None)
        )
        is None
    )


async def test_failed_probe_evicts_old_address_and_tries_each_ip_once():
    resolver = StarOSResolver()
    probe = AsyncMock(side_effect=[False, True, True, False])
    resolver.remember("SN1", "aura", "192.0.2.2")
    assert await resolve(resolver, saved=AURA, probe=probe) == AURA.host
    assert await resolve(resolver, probe=probe) == AURA.host
    new = replace(AURA, host="192.0.2.3")
    assert (
        await resolve(resolver, saved=AURA, probe=probe, discover=AsyncMock(return_value=new))
        == new.host
    )
    assert probe.await_args_list == [
        call("192.0.2.2"),
        call(AURA.host),
        call(AURA.host),
        call(AURA.host),
    ]
    # An unverified response never populates the cache.
    assert await resolve(resolver, discover=AsyncMock(return_value=None)) is None


async def test_saved_ip_must_be_verified_and_cache_is_per_identity():
    resolver = StarOSResolver()
    resolver.remember("SN2", "aura", "192.0.2.2")
    resolver.remember("SN1", "other", "192.0.2.3")
    assert (
        await resolve(
            resolver,
            saved=AURA,
            probe=AsyncMock(return_value=False),
            discover=AsyncMock(return_value=None),
        )
        is None
    )


@pytest.mark.parametrize(
    "change", [{"model": None}, {"device_id": "aura_SN1"}, {"device_id": "SN2"}]
)
async def test_fresh_record_requires_exact_txt_identity(change):
    with pytest.raises(StarOSIdentityError):
        await resolve(StarOSResolver(), discover=AsyncMock(return_value=replace(AURA, **change)))


@pytest.mark.parametrize(("serial", "model"), [("", "aura"), ("SN", ""), ("SN", "stereopair")])
async def test_virtual_or_missing_identity_is_never_resolved(serial, model):
    with pytest.raises(StarOSIdentityError):
        await StarOSResolver().resolve(
            serial,
            model,
            active=AURA,
            configured=None,
            probe=AsyncMock(side_effect=AssertionError),
            discover=AsyncMock(side_effect=AssertionError),
        )
