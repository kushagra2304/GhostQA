"""Known-vulnerability lookup for frontend libraries via OSV.dev (https://osv.dev, free, no key).

Only the library name and version are sent, never anything about the scanned site.
"""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field
from functools import lru_cache

OSV_URL = "https://api.osv.dev/v1/query"


@dataclass
class Vulnerabilities:
    ids: list[str] = field(default_factory=list)  # CVE ids where known, else OSV/GHSA ids
    summaries: list[str] = field(default_factory=list)
    fixed_in: str | None = None  # lowest version that fixes all of them, when OSV says
    severe: bool = False  # any HIGH/CRITICAL advisory
    error: str | None = None


def _version_key(v: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in v.split("-")[0].split("."))


@lru_cache(maxsize=256)
def query_osv(package: str, version: str, ecosystem: str = "npm") -> Vulnerabilities:
    body = json.dumps({"package": {"name": package, "ecosystem": ecosystem}, "version": version}).encode()
    req = urllib.request.Request(OSV_URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.load(resp)
    except Exception as e:
        return Vulnerabilities(error=f"{type(e).__name__}: {e}")
    out = Vulnerabilities()
    needed: list[str] = []  # per vulnerability: the smallest fixed version above the one in use
    current = _version_key(version)
    for v in data.get("vulns", []):
        cves = [a for a in v.get("aliases", []) if a.startswith("CVE-")]
        out.ids.append(cves[0] if cves else v["id"])
        if v.get("summary"):
            out.summaries.append(v["summary"])
        sev = str(v.get("database_specific", {}).get("severity", "")).upper()
        out.severe |= sev in ("HIGH", "CRITICAL")
        fixes = [
            e["fixed"]
            for affected in v.get("affected", [])
            if affected.get("package", {}).get("name", package).lower() == package.lower()
            for rng in affected.get("ranges", [])
            for e in rng.get("events", [])
            if "fixed" in e and _version_key(e["fixed"]) > current
        ]
        if fixes:
            needed.append(min(fixes, key=_version_key))
    if needed:
        out.fixed_in = max(needed, key=_version_key)  # upgrading to this fixes every one of them
    out.ids = sorted(set(out.ids))
    return out
