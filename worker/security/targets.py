"""Which targets count as "the user's own machine" (safety rule R1).

Localhost, private network addresses and single-label hostnames (Docker service
names like `bugshop`) may be security-scanned without ownership verification.
Every public domain must be verified first (DNS TXT record or .well-known file).
"""

from __future__ import annotations

import ipaddress
import os
import socket
from functools import lru_cache
from urllib.parse import urlparse


def is_local_target(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    if not host:
        return False
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".internal"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host  # single-label name: only resolvable on the local network
    return ip.is_loopback or ip.is_private or ip.is_link_local


# --- the hosted service (GHOSTQA_HOSTED=1) ----------------------------------------------------
# On a public server, "the user's own machine" is the server: localhost and private addresses
# reach GhostQA's own database, storage and the cloud metadata service. So there, private
# targets are refused, every scan needs a verified domain, and the scan browser may not load
# anything from a private address.


def hosted() -> bool:
    return os.environ.get("GHOSTQA_HOSTED") == "1"


def _private_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value.split("%")[0])
    except ValueError:
        return False
    return not ip.is_global


@lru_cache(maxsize=1024)
def _resolves_private(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False  # does not resolve: nothing to reach
    return any(_private_ip(info[4][0]) for info in infos)


def is_private_url(url: str) -> bool:
    """Local by name or address, or a public-looking name that resolves to a private address."""
    if is_local_target(url):
        return True
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    return bool(host) and (_private_ip(host) or _resolves_private(host))
