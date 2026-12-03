"""Run artifacts (screenshots, video, HAR, reports) for the browser.

Object storage is private and, in Docker, not reachable from the user's browser.
The API hands out short-lived signed links (`/files/<key>?exp=..&sig=..`) and
streams the file itself. Links work in <img>/<video> tags without a login
header, expire after an hour, and cannot be forged or pointed at another key.
Range requests are supported so videos can seek.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from urllib.parse import quote

from fastapi import APIRouter, Header, HTTPException, Response, status

from ghostqa_api.config import get_settings
from ghostqa_api.deps import StorageDep

router = APIRouter(tags=["files"])
LINK_TTL_S = 3600


def _sig(key: str, exp: int) -> str:
    msg = f"{key}|{exp}".encode()
    return hmac.new(get_settings().jwt_secret.encode(), msg, hashlib.sha256).hexdigest()[:32]


def signed_url(key: str | None, ttl_s: int = LINK_TTL_S) -> str | None:
    """A relative URL on this API (the dashboard prefixes the API base URL)."""
    if not key:
        return None
    exp = int(time.time()) + ttl_s
    return f"/files/{quote(key)}?exp={exp}&sig={_sig(key, exp)}"


def _parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    if not header or not header.startswith("bytes="):
        return None
    start_s, _, end_s = header[6:].split(",")[0].partition("-")
    if start_s == "":  # suffix range: last N bytes
        n = int(end_s)
        return max(size - n, 0), size - 1
    start = int(start_s)
    end = int(end_s) if end_s else size - 1
    if start >= size:
        raise HTTPException(status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE)
    return start, min(end, size - 1)


@router.get("/files/{key:path}")
def get_file(key: str, exp: int, sig: str, storage: StorageDep, range_: str | None = Header(None, alias="Range")):
    if not key.startswith("runs/") or ".." in key.split("/"):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if exp < time.time() or not hmac.compare_digest(sig, _sig(key, exp)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Link expired or invalid")
    try:
        size, ctype = storage.head(key)
    except Exception:
        raise HTTPException(status.HTTP_404_NOT_FOUND) from None
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600"}
    span = _parse_range(range_, size)
    if span is None:
        return Response(storage.get_bytes(key), media_type=ctype, headers=headers)
    start, end = span
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return Response(storage.get_range(key, start, end), status_code=206, media_type=ctype, headers=headers)
