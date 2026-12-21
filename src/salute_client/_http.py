"""Read identity-encoded responses without mutating shared HTTPX clients."""

from typing import Any

import httpx


def check_encoding(response: httpx.Response) -> None:
    """Reject compression and repeated encodings before HTTPX decodes the body."""
    if response.headers.get("content-encoding", "identity").strip().lower() != "identity":
        raise httpx.DecodingError("Unsupported Content-Encoding", request=response.request)


async def request(
    client: httpx.AsyncClient, method: str, url: str, *, headers: dict[str, str], **kwargs: Any
) -> httpx.Response:
    """Keep redirects under caller control and close rejected network streams."""
    outgoing = httpx.Headers(headers)
    outgoing["Accept-Encoding"] = "identity"
    async with client.stream(
        method, url, headers=outgoing, follow_redirects=False, **kwargs
    ) as response:
        check_encoding(response)
        await response.aread()
        return response
