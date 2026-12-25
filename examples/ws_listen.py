"""Listen for device events with salute-client[home]."""

import argparse
import asyncio
from getpass import getpass
from unittest.mock import AsyncMock

import httpx

from salute_client.home import SocketMessageDto, Topic, TopicRouter, WebSocketClient
from salute_client.home.auth import AuthManager, CompanionTokens, InMemoryTokenStore


async def main(demo: bool) -> None:
    token = "demo" if demo else getpass("Companion token > ")
    store = InMemoryTokenStore(initial=CompanionTokens(access_token=token, expires_in=3600))
    async with httpx.AsyncClient() as http:
        auth = AuthManager(http=http, store=store)
        router = TopicRouter()

        async def print_state(message: SocketMessageDto) -> None:
            if message.state:
                for attr in message.state.reported_state:
                    print(attr.key, attr.value)
            if demo:
                await ws.stop()

        router.on(Topic.DEVICE_STATE, print_state)
        if demo:
            socket = AsyncMock()
            socket.recv.return_value = '{"state":{"reported_state":[{"key":"on_off","type":"BOOL","bool_value":true}],"timestamp":"2026-04-16T12:00:00.000Z"}}'
            ws = WebSocketClient(auth=auth, callback=router, factory=AsyncMock(return_value=socket))
        else:
            ws = WebSocketClient(auth=auth, callback=router)
        async with ws:
            if demo:
                await asyncio.wait_for(ws.run(), timeout=3)
            else:
                await ws.run()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Receive one sample event offline")
    asyncio.run(main(parser.parse_args().demo))
