# salute-client

An unofficial async Python client for Sber Smart Home, SberBoom speakers and SberCast. Requires Python 3.11 or later.

## Installation

Install the features you need. For cloud access and local speaker control, run

```bash
python -m pip install "salute-client[home,sboom]"
```

| Extra | Python module | Use it to |
| --- | --- | --- |
| `home` | `salute_client.home` | List devices, send commands, manage scenarios and subscribe to state changes |
| `sboom` | `salute_client.sboom` | Pair with a speaker and control it over the local network |
| `cast` | `salute_client.cast` | Stream audio to a speaker over SberCast |
| `audio` | `salute_client.audio` | Download and decode audio with PyAV |

The base package has no third-party dependencies. To install all four extras, use `python -m pip install "salute-client[home,sboom,cast,audio]"`.

## List your devices

Install the `home` extra and run this example with a valid Companion token. The prompt hides the token as you type.

```python
import asyncio
from getpass import getpass

from salute_client.home import SberClient


async def main():
    token = getpass("Companion token: ")
    async with await SberClient.from_companion_token(token) as client:
        for device in await client.devices.list():
            print(device.id, device.display_name)


asyncio.run(main())
```

## Read a local speaker's state

Install the `sboom` extra. On first connection, call `await speaker.pair_with_button()` and confirm pairing on the speaker. Store the returned token and `speaker.client_id` securely. Reuse both values on subsequent connections.

```python
from salute_client.sboom import SberSpeakerClient


async def read_state(host: str, client_id: str, token: str):
    async with SberSpeakerClient(host, client_id=client_id, pin_access_token=token) as speaker:
        speaker.start_listening()
        return await speaker.get_state()
```

The [device list](https://github.com/dzerik/salute-client/blob/main/examples/list_devices.py) and [event listener](https://github.com/dzerik/salute-client/blob/main/examples/ws_listen.py) examples also run offline with `--demo`.

## Resolve a speaker for local audio

Use one `salute_client.sboom.StarOSResolver` per account. Call `await resolver.resolve(serial, product, active=live, configured=saved, probe=probe, discover=discover)` with optional `StarOSDevice` records for the connected and saved endpoints. The asynchronous `probe(host)` checks the speaker certificate without sending media and returns a boolean. The asynchronous `discover()` returns a parsed StarOS record or `None`.

The resolver tries the live endpoint first, then the last verified and configured addresses, then discovery. It returns an IPv4 string or `None` and raises `StarOSIdentityError` on a conflicting discovery record. Authenticate the selected connection before sending data. Call `resolver.remember(serial, product, host)` after successful authentication. The cache is in memory only.

## License

[MIT](https://github.com/dzerik/salute-client/blob/main/LICENSE) · [Third-party notices](https://github.com/dzerik/salute-client/blob/main/LEGAL.md)
