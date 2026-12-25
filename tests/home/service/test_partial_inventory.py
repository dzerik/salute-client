"""Обновление частичной выдачи и точечные изменения в кэше устройств."""

from unittest.mock import AsyncMock

import httpx
import pytest

from salute_client.home.api.devices import DeviceAPI
from salute_client.home.dto import AttributeValueDto, DeviceDto
from salute_client.home.dto.union import UnionDto, UnionTreeDto, UnionType
from salute_client.home.service.device_service import DeviceService
from salute_client.home.service.state_cache import StateCache
from salute_client.home.transport import HttpTransport


def test_devices_only_refresh_rebuilds_memberships_without_losing_group_metadata():
    cache = StateCache()
    room = UnionDto(id="room", name="Kitchen", group_type=UnionType.ROOM)
    cache.update_from_flat([], [room], [], [DeviceDto(id="old", group_ids=["room"])])
    revision = cache.devices_revision
    devices = {"new": DeviceDto(id="new", group_ids=["room", "lights"])}

    cache.update_from_devices(devices)
    devices.clear()

    assert cache.devices_revision == revision + 1
    assert cache.device_ids() == {"new"}
    assert cache.get_group_devices("room") == ["new"]
    assert cache.get_group_devices("lights") == ["new"]
    assert cache.get_group("room") == room


def test_partial_groups_retain_available_location_ids_without_inventing_names():
    cache = StateCache()
    cache.update_from_flat(
        [UnionDto(), UnionDto(id="home")],
        [UnionDto(), UnionDto(id="room"), UnionDto(id="orphan", parent_id="absent")],
        [UnionDto(), UnionDto(id="extra")],
        [
            DeviceDto(id="speaker", group_ids=["home"]),
            DeviceDto(id="lamp", group_ids=["room", "extra"]),
            DeviceDto(id="sensor", group_ids=["orphan"]),
        ],
    )

    assert set(cache.get_all_groups()) == {"home", "room", "orphan", "extra"}
    assert cache.device_home_id("speaker") == "home"
    assert cache.device_home_name("speaker") is None
    assert cache.device_room_id("lamp") == "room"
    assert cache.device_room("lamp") is None
    assert cache.device_home_id("lamp") is None
    assert cache.device_home_id("sensor") == "absent"
    assert cache.device_home_name("sensor") is None


def test_tree_with_anonymous_room_keeps_name_and_ignores_devices_without_id():
    cache = StateCache()
    cache.update_from_tree(
        UnionTreeDto(
            union=UnionDto(group_type=UnionType.ROOM, name="Kitchen"),
            devices=[DeviceDto(), DeviceDto(id="lamp")],
        )
    )

    assert cache.device_ids() == {"lamp"}
    assert cache.device_room("lamp") == "Kitchen"
    assert cache.device_room_id("lamp") is None
    assert cache.device_home_id("lamp") is None


def test_unkeyed_changes_are_ignored_in_commands_and_device_confirmations():
    cache = StateCache()
    cache.update_from_devices({"lamp": DeviceDto(id="lamp")})
    invalid = AttributeValueDto(bool_value=True)
    desired = AttributeValueDto.of_bool("on_off", True)
    reported = AttributeValueDto.of_bool("on_off", False)

    cache.patch_device_desired("lamp", [invalid, desired])
    assert cache.get_device("lamp").desired_state == [desired]
    updated = cache.patch_device_state("lamp", [reported, invalid])
    assert updated.reported_state == updated.desired_state == [reported]


async def test_refresh_accepts_bare_list_and_reuses_cached_enums():
    transport = AsyncMock(spec=HttpTransport)
    cache = StateCache()
    cache.set_enums({"mode": ["auto"]})
    device = {"id": "fan", "vendor_field": 5}

    async def get(path, *, params):
        if path == "/devices":
            return httpx.Response(200, json=[device])
        assert path == "/device_groups"
        return httpx.Response(200, json=[])

    transport.get.side_effect = get
    service = DeviceService(DeviceAPI(transport), cache, transport)
    await service.refresh()

    assert not service.last_refresh_degraded
    assert cache.get_raw_payload("fan") == device
    assert cache.get_enum_values("mode") == ["auto"]
    assert transport.get.await_count == 4


@pytest.mark.parametrize("tree", [[], {"result": None}])
async def test_invalid_fallback_tree_preserves_last_good_inventory(tree):
    transport = AsyncMock(spec=HttpTransport)
    cache = StateCache()
    cache.update_from_devices({"lamp": DeviceDto(id="lamp")})
    revision = cache.devices_revision

    async def get(path, **kwargs):
        if path == "/devices":
            raise TimeoutError
        if path == "/device_groups/tree":
            return httpx.Response(200, json=tree)
        assert path == "/device_groups"
        return httpx.Response(200, json=[])

    transport.get.side_effect = get
    service = DeviceService(DeviceAPI(transport), cache, transport)
    await service.refresh()

    assert service.last_refresh_degraded
    assert cache.devices_revision == revision
    assert cache.device_ids() == {"lamp"}
