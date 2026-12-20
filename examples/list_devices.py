"""Показать дерево устройств через установленный salute-client[home]."""

import argparse
import asyncio
from getpass import getpass

import httpx

from salute_client.home import SberClient


def tree(request: httpx.Request) -> httpx.Response:
    assert request.url.path.endswith("/device_groups/tree")
    return httpx.Response(
        200, json={"result": {"devices": [{"id": "d1", "name": {"name": "Лампа"}}]}}
    )


async def main(demo: bool) -> None:
    token = "demo" if demo else getpass("Companion token > ")
    async with httpx.AsyncClient(transport=httpx.MockTransport(tree) if demo else None) as http:
        async with await SberClient.from_companion_token(token, http=http) as client:
            for device in await client.devices.list():
                print(device.id, device.display_name or "—")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Синтетическое дерево без сети")
    asyncio.run(main(parser.parse_args().demo))
