"""Network address checks shared by discovery and audio transports."""

import ipaddress


def validate_host(host: str) -> str:
    """Only a discovered individual LAN IPv4 is a valid audio peer."""
    address = ipaddress.IPv4Address(host)
    if (
        address.is_multicast
        or address.is_unspecified
        or address.is_reserved
        or address.is_loopback
        or address.is_link_local
    ):
        raise ValueError("An individual LAN IPv4 address is required")
    return str(address)
