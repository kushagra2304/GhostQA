"""Which targets count as "the user's own machine" (safety rule R1).

Localhost, private network addresses and single-label hostnames (Docker service
names like `bugshop`) may be security-scanned without ownership verification.
Every public domain must be verified first (DNS TXT record or .well-known file).
"""

from __future__ import annotations

import ipaddress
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
