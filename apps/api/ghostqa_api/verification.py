"""Proof of ownership before any security check (safety rule R1).

The user proves they control a site in one of two ways:
  a) DNS: a TXT record on the domain containing  ghostqa-verify=<token>
  b) File: https://<site>/.well-known/ghostqa-<token>.txt whose content is <token>

Localhost and private-network targets are the user's own machine and are exempt,
except on the hosted service (GHOSTQA_HOSTED=1), where "localhost" is the server
itself: there private targets are refused and every scan needs a verified domain.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from urllib.parse import urlparse

from worker.security.targets import hosted, is_local_target, is_private_url

TXT_PREFIX = "ghostqa-verify="


def new_token() -> str:
    return secrets.token_urlsafe(18)


@dataclass
class Instructions:
    host: str
    dns_name: str
    dns_value: str
    file_url: str
    file_content: str


def instructions(base_url: str, token: str) -> Instructions:
    p = urlparse(base_url)
    host = p.hostname or ""
    return Instructions(
        host=host,
        dns_name=host,
        dns_value=f"{TXT_PREFIX}{token}",
        file_url=f"{p.scheme}://{p.netloc}/.well-known/ghostqa-{token}.txt",
        file_content=token,
    )


def check_dns(host: str, token: str, resolve=None) -> tuple[bool, str]:
    """Look for the TXT record on the host (and, for www.example.com, on example.com)."""
    import dns.exception
    import dns.resolver

    resolve = resolve or (lambda name: [b"".join(r.strings).decode() for r in dns.resolver.resolve(name, "TXT")])
    candidates = [host] + ([host.split(".", 1)[1]] if host.count(".") >= 2 else [])
    for name in candidates:
        try:
            values = resolve(name)
        except (dns.exception.DNSException, OSError):
            continue
        if f"{TXT_PREFIX}{token}" in [v.strip() for v in values]:
            return True, f"found TXT record on {name}"
    return False, f"no TXT record {TXT_PREFIX}{token[:6]}… on {' or '.join(candidates)} (DNS changes can take a while)"


def check_file(file_url: str, token: str, fetch=None) -> tuple[bool, str]:
    """Fetch the .well-known file. Redirects are not followed, so another site cannot answer for this one."""
    import httpx

    def default_fetch(url: str) -> tuple[int, str]:
        if hosted() and is_private_url(url):  # never let a user make the server fetch its own network
            raise PermissionError("private address")
        r = httpx.get(url, timeout=10, follow_redirects=False, headers={"User-Agent": "GhostQA-verification"})
        return r.status_code, r.text

    try:
        status, body = (fetch or default_fetch)(file_url)
    except Exception as e:
        return False, f"could not fetch {file_url}: {type(e).__name__}"
    if status != 200:
        return False, f"{file_url} returned HTTP {status}"
    if body.strip() != token:
        return False, f"{file_url} exists but does not contain the token"
    return True, f"found {file_url}"


def security_allowed(base_url: str, verified: bool) -> bool:
    if hosted():
        return verified and not is_private_url(base_url)
    return verified or is_local_target(base_url)


def scan_blocked_reason(base_url: str, verified: bool, mode: str, is_demo: bool = False) -> str | None:
    """Why this scan may not start, or None. Security mode has its own message in routes._start."""
    if is_demo or not hosted():
        return None
    if is_private_url(base_url):
        return (
            "The hosted GhostQA cannot scan localhost or private-network addresses. "
            "To test a site on your own machine, run GhostQA yourself (docker compose)."
        )
    if not verified and mode == "qa":
        return (
            "On the hosted GhostQA every scan needs proof that you own the site. "
            "Verify the domain first (DNS TXT record or .well-known file)."
        )
    return None
