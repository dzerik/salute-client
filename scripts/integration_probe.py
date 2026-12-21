"""Compare synthetic cloud and local events in one isolated Home Assistant process."""

import asyncio
import json
import sys
from importlib import import_module
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from custom_components.sboom_ha.coordinator import SboomCoordinator
from homeassistant.config_entries import ConfigEntryState

# The audio package was introduced separately from the SDK extraction.
if find_spec("custom_components.sberhome.voice_coexistence") is None:
    from custom_components.sberhome.audio.voice_coexistence import async_speech_transport
else:
    from custom_components.sberhome.voice_coexistence import async_speech_transport

OLD_HOME, OLD_SBOOM, USE_WHEEL = (flag == "1" for flag in sys.argv[1:])
home = import_module(
    "salute_client.home"
    if USE_WHEEL
    else "custom_components.sberhome." + ("aiosber" if OLD_HOME else "_salute_client.home")
)
speaker = import_module(
    "salute_client.sboom"
    if USE_WHEEL
    else "custom_components.sboom_ha." + ("api" if OLD_SBOOM else "_salute_client.sboom")
)
auth = import_module(home.__name__ + ".auth")


class Socket:
    def __init__(self):
        self.transport = SimpleNamespace(
            get_extra_info=lambda key: SimpleNamespace(getpeercert=lambda binary_form: b"fixture")
        )
        self.close = AsyncMock()
        self.send = AsyncMock()
        self.queue = asyncio.Queue()

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self.queue.get()


async def compare():
    devices = [
        {"id": "demo", "name": {"name": "Lamp"}},
        {"id": "other", "name": {"name": "Sensor"}},
    ]

    def handler(request):
        return httpx.Response(200, json={"result": {"devices": devices}})

    events = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        store = auth.InMemoryTokenStore(
            initial=auth.CompanionTokens(access_token="fake", expires_in=3600)
        )
        manager = auth.AuthManager(http=http, store=store)
        async with home.SberClient(
            import_module(home.__name__ + ".transport").HttpTransport(http=http, auth=manager)
        ) as client:
            records = await client.devices.list()
            assert [(d.id, d.display_name) for d in records] == [
                ("demo", "Lamp"),
                ("other", "Sensor"),
            ]
            client.state.update_from_devices({record.id: record for record in records})
            socket = AsyncMock()
            socket.recv.return_value = json.dumps(
                {
                    "state": {
                        "device_id": "demo",
                        "reported_state": [{"key": "on_off", "type": "BOOL", "bool_value": True}],
                        "timestamp": "2026-04-16T12:00:00.000Z",
                    }
                }
            )

            async def accept(msg):
                events.extend((a.key, a.value) for a in msg.state.reported_state)
                client.state.patch_device_state(msg.target_device_id, msg.state.reported_state)
                await ws.stop()

            router = home.TopicRouter()
            router.on(home.Topic.DEVICE_STATE, accept)
            factory = AsyncMock(return_value=socket)
            ws = home.WebSocketClient(auth=manager, callback=router, factory=factory)
            await asyncio.wait_for(ws.run(), 2)
            assert events == [("on_off", True)]
            assert client.state.get_device("demo").reported("on_off").bool_value is True
            assert client.state.get_device("other").display_name == "Sensor"
            url = factory.await_args.args[0]
    parent = Socket()
    with patch("websockets.connect", AsyncMock(return_value=parent)):
        client = speaker.SberSpeakerClient(
            "speaker.local", client_id="demo-client", pin_access_token="demo-pairing-value"
        )
        await client.connect()
        client.start_listening()
        reader = client._listener_task
        controller = object.__new__(SboomCoordinator)
        controller.client = client
        controller._cast_channel_lock = asyncio.Lock()
        controller._stopping = False
        entry = SimpleNamespace(
            entry_id="entry",
            state=ConfigEntryState.LOADED,
            runtime_data=controller,
            data={"device_id": "demo"},
        )
        hass = MagicMock()
        hass.config_entries.async_entries.return_value = [entry]
        try:
            async with async_speech_transport(
                hass, "192.0.2.1", "demo", borrow_transport=True
            ) as shared:
                channel = await shared("192.0.2.1", None)
                assert channel.peer_certificate == b"fixture"
                try:
                    await shared("192.0.2.1", None)
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("second channel")
            assert channel.closed and client._listener_task is reader and not reader.done()
            parent.close.assert_not_awaited()
            assert (
                client.client_id == "demo-client"
                and client.pin_access_token == "demo-pairing-value"
            )
            with patch("uuid.uuid4", return_value="fixed"):
                await client.set_volume(27)
            parent.send.assert_awaited_once()
            result = [events, url, parent.send.await_args.args[0].hex()]
        finally:
            await client.close()
        parent.close.assert_awaited_once()
    print(json.dumps(result))


asyncio.run(compare())
