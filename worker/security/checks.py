"""Passive security checks (plan Part 4.2: S1, S2, S3, S8, S9).

Each check reads only what the browser already received while exploring (response
headers, Set-Cookie headers, downloaded scripts, the forms on the page). None of
them sends anything to the target. S8 sends a library name and version to OSV.dev.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlparse

from worker.security.osv import Vulnerabilities

# --- S1: security headers -------------------------------------------------------------------


@dataclass
class Issue:
    """A security problem before it becomes a Finding."""

    kind: str  # e.g. missing_csp
    severity: str
    title: str
    description: str
    subject: str  # what it is about: header, cookie name, library, form action... (de-duplication)
    page: str
    url: str
    evidence: str  # the raw fact: a header block, a Set-Cookie line, a redacted secret...
    repro: list[str]


def _path(url: str) -> str:
    return urlparse(url).path or "/"


def check_headers(documents: list[tuple[str, int, dict]], https: bool) -> list[Issue]:
    """S1: CSP, clickjacking protection, nosniff, and HSTS (HTTPS sites only), per HTML page."""
    pages = [(u, h) for u, status, h in documents if 200 <= status < 300]
    if not pages:
        return []
    rules = [
        ("missing_csp", "medium", "No Content-Security-Policy", lambda h: "content-security-policy" not in h),
        (
            "clickjacking",
            "medium",
            "Pages can be framed by other sites (clickjacking)",
            lambda h: "x-frame-options" not in h and "frame-ancestors" not in h.get("content-security-policy", ""),
        ),
        (
            "missing_nosniff",
            "low",
            "No X-Content-Type-Options: nosniff",
            lambda h: h.get("x-content-type-options", "").lower() != "nosniff",
        ),
    ]
    if https:
        rules.append(
            (
                "missing_hsts",
                "medium",
                "No Strict-Transport-Security (HSTS)",
                lambda h: "strict-transport-security" not in h,
            )
        )
    issues = []
    for kind, severity, title, missing in rules:
        affected = [u for u, h in pages if missing(h)]
        if not affected:
            continue
        url, headers = next((u, h) for u, h in pages if u == affected[0])
        shown = "\n".join(f"{k}: {v}" for k, v in sorted(headers.items()) if not k.startswith("x-nextjs"))
        issues.append(
            Issue(
                kind=kind,
                severity=severity,
                title=title,
                description=f"{len(affected)} of {len(pages)} pages checked are missing this protection "
                f"(e.g. {', '.join(sorted({_path(u) for u in affected})[:5])}).",
                subject=kind,
                page=_path(url),
                url=url,
                evidence=shown[:2000],
                repro=[f"Run: curl -sI {url}", "Look at the response headers: the protection is not there"],
            )
        )
    return issues


# --- S2: cookies ------------------------------------------------------------------------------

SESSION_NAME = re.compile(r"sess|sid|auth|token|jwt|login|remember", re.I)


def parse_cookie(raw: str) -> tuple[str, dict[str, str]]:
    first, *attrs = [p.strip() for p in raw.split(";")]
    name = first.split("=", 1)[0]
    flags = {}
    for a in attrs:
        k, _, v = a.partition("=")
        flags[k.strip().lower()] = v.strip()
    return name, flags


def check_cookies(cookies: list[tuple[str, str]], https: bool) -> list[Issue]:
    """S2: session-like cookies need HttpOnly and SameSite (and Secure on HTTPS sites)."""
    seen: dict[str, Issue] = {}
    for url, raw in cookies:
        name, flags = parse_cookie(raw)
        if not SESSION_NAME.search(name) or name in seen:
            continue
        if "max-age" in flags and flags["max-age"].lstrip("-") == "0" or flags.get("max-age", "1").startswith("-"):
            continue  # deleting a cookie (logout) is not a problem
        problems = []
        if "httponly" not in flags:
            problems.append("no HttpOnly (JavaScript can read it, so an XSS can steal the session)")
        if "samesite" not in flags or flags["samesite"].lower() == "none" and "secure" not in flags:
            problems.append("no SameSite (sent on cross-site requests: CSRF risk)")
        if https and "secure" not in flags:
            problems.append("no Secure (can be sent over plain HTTP)")
        if not problems:
            continue
        seen[name] = Issue(
            kind="insecure_cookie",
            severity="medium" if any("HttpOnly" in p for p in problems) else "low",
            title=f'Session cookie "{name}" is missing protection flags',
            description=f'The cookie "{name}" (set by {_path(url)}) has ' + "; ".join(problems) + ".",
            subject=name,
            page=_path(url),
            url=url,
            evidence="Set-Cookie: " + re.sub(r"=([^;]{6})[^;]*", r"=\1…", raw, count=1),
            repro=[
                f"Open {url} (or sign in) with the browser's developer tools open",
                f'Look at the Set-Cookie response header for "{name}": the flags above are missing',
            ],
        )
    return list(seen.values())


# --- S3: leaked secrets ------------------------------------------------------------------------

# Patterns are assembled from parts so this file is not itself flagged by secret scanners.
_SECRET_PATTERNS: list[tuple[str, str]] = [
    ("Stripe live secret key", "sk" + "_live_" + r"[0-9A-Za-z]{24,}"),
    ("Stripe restricted key", "rk" + "_live_" + r"[0-9A-Za-z]{24,}"),
    ("AWS access key", "AK" + r"IA[0-9A-Z]{16}"),
    ("OpenAI API key", "sk" + r"-(?:proj-)?[A-Za-z0-9_-]{32,}"),
    ("Anthropic API key", "sk" + r"-ant-[A-Za-z0-9_-]{32,}"),
    ("GitHub token", "gh" + r"[pousr]_[A-Za-z0-9]{36,}"),
    ("Slack token", "xox" + r"[baprs]-[A-Za-z0-9-]{10,}"),
    ("Private key", "-----BEGIN " + r"(?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    ("Google service account key", r'"type"\s*:\s*"service_account"'),
]
SECRET_PATTERNS = [(name, re.compile(rx)) for name, rx in _SECRET_PATTERNS]


def redact(secret: str) -> str:
    return secret[:8] + "…" + secret[-2:] if len(secret) > 14 else secret[:4] + "…"


def check_secrets(scripts: dict[str, str], pages: dict[str, str], origin: str) -> list[Issue]:
    """S3: secret keys in JavaScript or HTML that the browser downloaded from this site."""
    issues: dict[str, Issue] = {}
    sources = {u: b for u, b in scripts.items() if u.startswith(origin)} | pages
    for url, body in sources.items():
        for name, rx in SECRET_PATTERNS:
            for m in rx.finditer(body):
                fp = hashlib.sha256(m.group(0).encode()).hexdigest()[:12]
                if fp in issues:
                    continue
                issues[fp] = Issue(
                    kind="leaked_secret",
                    severity="high",
                    title=f"{name} exposed in {_path(url)}",
                    description=f"A {name} is in {_path(url)}, a file every visitor's browser downloads. "
                    f"Anyone can copy it. Treat it as compromised: rotate it.",
                    subject=f"{name}:{fp}",
                    page=_path(url),
                    url=url,
                    evidence=f"{redact(m.group(0))}  (found in {url}; full value not stored)",
                    repro=[f"Open {url}", f"Search the file for {m.group(0)[:8]}"],
                )
    return list(issues.values())


# --- S8: outdated libraries ----------------------------------------------------------------------

# (npm package, regex on file content, regex on file name)
LIBRARIES: list[tuple[str, str, str]] = [
    ("jquery", r"jQuery (?:JavaScript Library )?v(\d+\.\d+\.\d+)", r"jquery[.-](\d+\.\d+\.\d+)"),
    (
        "lodash",
        r"@license Lodash (?:<https://lodash.com/> )?(?:lodash\.com/license \| )?v?(\d+\.\d+\.\d+)|"
        r"var VERSION\s*=\s*'(\d+\.\d+\.\d+)'[^;]*;\s*/\*\* Used as the size",
        r"lodash[.-](\d+\.\d+\.\d+)",
    ),
    ("moment", r"//! version : (\d+\.\d+\.\d+)", r"moment[.-](\d+\.\d+\.\d+)"),
    ("bootstrap", r"Bootstrap v(\d+\.\d+\.\d+)", r"bootstrap[.-](\d+\.\d+\.\d+)"),
    ("angular", r"AngularJS v(\d+\.\d+\.\d+)", r"angular[.-](\d+\.\d+\.\d+)"),
    ("vue", r"Vue\.js v(\d+\.\d+\.\d+)", r"vue[.-](\d+\.\d+\.\d+)"),
    ("handlebars", r"handlebars v(\d+\.\d+\.\d+)", r"handlebars[.-](\d+\.\d+\.\d+)"),
    ("dompurify", r"DOMPurify (\d+\.\d+\.\d+)", r"purify[.-](\d+\.\d+\.\d+)"),
]


def detect_libraries(scripts: dict[str, str]) -> dict[tuple[str, str], str]:
    """{(package, version): script url}."""
    found: dict[tuple[str, str], str] = {}
    for url, body in scripts.items():
        head = body[:5000]
        name_part = urlparse(url).path.rsplit("/", 1)[-1]
        for package, content_rx, file_rx in LIBRARIES:
            m = re.search(content_rx, head, re.I) or re.search(file_rx, name_part, re.I)
            if m:
                version = next(g for g in m.groups() if g)
                found.setdefault((package, version), url)
    return found


def check_libraries(scripts: dict[str, str], lookup: Callable[[str, str], Vulnerabilities]) -> list[Issue]:
    """S8: library versions with known vulnerabilities (OSV.dev)."""
    issues = []
    for (package, version), url in detect_libraries(scripts).items():
        vulns = lookup(package, version)
        if vulns.error or not vulns.ids:
            continue
        upgrade = f" Upgrade to {vulns.fixed_in} or later." if vulns.fixed_in else ""
        issues.append(
            Issue(
                kind="vulnerable_library",
                severity="high" if vulns.severe else "medium",
                title=f"{package} {version} has {len(vulns.ids)} known "
                f"vulnerabilit{'y' if len(vulns.ids) == 1 else 'ies'}",
                description=f"The site loads {package} {version} ({_path(url)}). Known issues: "
                f"{', '.join(vulns.ids[:6])}{' …' if len(vulns.ids) > 6 else ''}.{upgrade}",
                subject=f"{package}@{version}",
                page=_path(url),
                url=url,
                evidence="\n".join(f"{i}: {s}" for i, s in zip(vulns.ids, vulns.summaries, strict=False))[:2000]
                or ", ".join(vulns.ids),
                repro=[
                    f"Open {url}",
                    f"The file is {package} {version}",
                    f"Look it up: https://osv.dev/list?ecosystem=npm&q={package}",
                ],
            )
        )
    return issues


# --- S9: plain HTTP ----------------------------------------------------------------------------


def check_forms(page_url: str, forms: list[dict], local_target: bool) -> list[Issue]:
    """S9: forms that send what users type over plain HTTP.

    forms: [{"action": absolute URL, "method": ..., "fields": [input names/types], "label": ...}]
    Posting to the same local dev server over http is fine; sending to another host over http,
    or anything over http from a public or HTTPS page, is not.
    """
    issues = []
    page = urlparse(page_url)
    for f in forms:
        action = urlparse(f["action"])
        if action.scheme != "http":
            continue
        third_party = action.netloc != page.netloc
        if not (third_party or page.scheme == "https" or not local_target):
            continue
        label = f.get("label") or "a form"
        issues.append(
            Issue(
                kind="insecure_form",
                severity="high" if any(t in ("password",) for t in f["fields"]) else "medium",
                title=f'Form "{label}" sends data over plain HTTP' + (" to another site" if third_party else ""),
                description=f'The form "{label}" on {page.path or "/"} submits ({", ".join(f["fields"]) or "fields"}) '
                f"to {f['action']}, unencrypted"
                + (f", and to a different site ({action.netloc})" if third_party else "")
                + ".",
                subject=f["action"],
                page=page.path or "/",
                url=page_url,
                evidence=f'<form action="{f["action"]}" method="{f.get("method", "get")}">',
                repro=[f"Open {page_url}", f'Inspect the form "{label}": its action is {f["action"]}'],
            )
        )
    return issues


def check_transport(base_url: str, local_target: bool, insecure: list[tuple[str, str]]) -> list[Issue]:
    """S9: a public site served over HTTP, or HTTPS pages loading HTTP resources (mixed content)."""
    issues = []
    if base_url.startswith("http://") and not local_target:
        issues.append(
            Issue(
                kind="site_not_https",
                severity="high",
                title="Site is served over plain HTTP",
                description=f"{base_url} is not using HTTPS, so everything users send travels unencrypted.",
                subject="http",
                page="/",
                url=base_url,
                evidence=f"GET {base_url} (no TLS)",
                repro=[f"Open {base_url}: the address starts with http://"],
            )
        )
    for page_url, resource in insecure[:1] if insecure else []:
        issues.append(
            Issue(
                kind="mixed_content",
                severity="medium",
                title=f"HTTPS page loads content over plain HTTP ({len(insecure)} resource(s))",
                description=f"{_path(page_url)} loads {resource} over HTTP"
                + (f" and {len(insecure) - 1} more" if len(insecure) > 1 else "")
                + ".",
                subject="mixed",
                page=_path(page_url),
                url=page_url,
                evidence="\n".join(r for _, r in insecure[:20]),
                repro=[f"Open {page_url} with developer tools: the console warns about mixed content"],
            )
        )
    return issues
