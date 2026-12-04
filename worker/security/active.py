"""Active security checks (plan Part 4.2: S4, S5, S6, S7), Phase 7.

Unlike the passive checks, these send requests of their own. They stay bounded:

- They run only in security mode, so only on verified or local targets (R1).
- They are read-only. Every replay and probe is a GET. The one exception is S6, which sends
  at most RATE_LIMIT_ATTEMPTS wrong-password logins, and only for the owner's TEST account A.
- Every request is paced and counted against the run's request cap (R4).
- Only test accounts the owner gave us are used. User B reads user A's test data, nothing else (R7).

S5 (broken access control / IDOR) works like this:
  1. Log in as A in a fresh browser and look around. Record same-origin GET API calls
     that return JSON and carry an object id (`/api/orders/1001`, `/rest/basket/6`).
  2. Replay each one logged out. If that also works, the data is public: skip it.
  3. Replay it logged in as B. If B gets exactly A's data, B can read A's private object.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from dataclasses import dataclass, field
from statistics import median
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlparse

from playwright.sync_api import BrowserContext, Page
from playwright.sync_api import Error as PlaywrightError

from worker.browser.session import BrowserSession
from worker.security.checks import Issue

MAX_CRAWL_PAGES = 30  # pages user A visits to find private objects
PAGES_PER_PATTERN = 2  # e.g. /products/1 and /products/2, not all of them
MAX_REPLAYS = 30  # id-carrying API calls replayed as B
RATE_LIMIT_ATTEMPTS = 15  # wrong-password logins for S6 (plan: "a small, capped number")
MAX_BODY = 200_000
EXCERPT = 240
CORS_TEST_ORIGIN = "https://ghostqa-cors-check.example"
LOGIN_PATHS = ("/login", "/signin", "/sign-in", "/#/login", "/account/login", "/users/sign_in", "/auth/login")
DESTRUCTIVE = re.compile(r"log-?out|sign-?out|delete|remove|cancel|unsubscribe|destroy|reset", re.I)
ID_SEGMENT = re.compile(
    r"^(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{24}|[0-9a-f]{32,})$", re.I
)
ACCOUNT_PAGE = re.compile(
    r"order|account|profile|basket|cart|invoice|address|payment|wallet|settings|my-?|dashboard|history", re.I
)
BLOCKED_TEXT = re.compile(r"too many|rate.?limit|locked|captcha|try again later|temporarily", re.I)


@dataclass
class Account:
    label: str
    username: str
    password: str


@dataclass
class Exchange:
    """One API call recorded while logged in as user A."""

    url: str
    status: int
    body: str
    page: str  # page the browser was on


@dataclass
class LoginRequest:
    method: str
    url: str
    content_type: str
    post_data: str


@dataclass
class LoggedIn:
    account: Account
    context: BrowserContext
    page: Page
    headers: dict[str, str] = field(default_factory=dict)  # e.g. Authorization for token-based apps
    request: LoginRequest | None = None
    exchanges: dict[str, Exchange] = field(default_factory=dict)


def object_pattern(url: str) -> str | None:
    """`/api/orders/1001` -> `/api/orders/{id}`; None if the URL carries no object id."""
    p = urlparse(url)
    parts = p.path.split("/")
    found = False
    for i, seg in enumerate(parts):
        if ID_SEGMENT.match(seg):
            parts[i], found = "{id}", True
    query = []
    for k, v in parse_qsl(p.query, keep_blank_values=True):
        if ID_SEGMENT.match(v) and re.search(r"id$|^id|uuid|key$", k, re.I):
            v, found = "{id}", True
        query.append(f"{k}={v}")
    if not found:
        return None
    return "/".join(parts) + (f"?{'&'.join(query)}" if query else "")


def same_data(a: str, b: str) -> bool:
    try:
        return json.loads(a) == json.loads(b)
    except ValueError:
        return a.strip() == b.strip()


def _excerpt(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= EXCERPT else text[:EXCERPT] + "…"


def _path(url: str) -> str:
    p = urlparse(url)
    return (p.path or "/") + (f"?{p.query}" if p.query else "") + (f"#{p.fragment}" if p.fragment else "")


def wrong_password_body(req: LoginRequest, password: str, wrong: str) -> str | None:
    """The login request body with A's password swapped for a wrong one. None if we cannot find it."""
    if "json" in req.content_type:
        try:
            data = json.loads(req.post_data)
        except ValueError:
            return None

        def swap(v):
            if isinstance(v, dict):
                return {k: swap(x) for k, x in v.items()}
            if isinstance(v, list):
                return [swap(x) for x in v]
            return wrong if v == password else v

        swapped = swap(data)
        return json.dumps(swapped) if swapped != data else None
    pairs = parse_qsl(req.post_data, keep_blank_values=True)
    if not any(v == password for _, v in pairs):
        return None
    return urlencode([(k, wrong if v == password else v) for k, v in pairs])


# --- S4: exposed files -------------------------------------------------------------------------


def _not_html(body: bytes) -> bool:
    head = body[:400].lstrip().lower()
    return not (head.startswith(b"<!doctype") or head.startswith(b"<html") or b"<head" in head)


def _text(body: bytes) -> str:
    return body[:MAX_BODY].decode("utf-8", errors="replace")


@dataclass(frozen=True)
class ExposedPath:
    path: str
    severity: str
    what: str
    looks_right: object  # Callable[[bytes], bool]: the content really is that file, not a soft-404 page


_ENV = lambda b: _not_html(b) and bool(re.search(rb"^[A-Z][A-Z0-9_]{2,}=", b, re.M))  # noqa: E731
_SQL = lambda b: _not_html(b) and bool(re.search(rb"CREATE TABLE|INSERT INTO", b, re.I))  # noqa: E731
_LISTING = lambda b: bool(re.search(rb"<title>\s*(Index of /|listing directory)", b, re.I))  # noqa: E731
EXPOSED_PATHS = [
    ExposedPath("/.env", "high", "server settings file (.env)", _ENV),
    ExposedPath("/.env.local", "high", "server settings file (.env.local)", _ENV),
    ExposedPath("/.env.production", "high", "server settings file (.env.production)", _ENV),
    ExposedPath("/.git/config", "high", "Git repository config", lambda b: b"[core]" in b and _not_html(b)),
    ExposedPath("/.git/HEAD", "high", "Git repository (source code)", lambda b: b.startswith(b"ref: refs/")),
    ExposedPath("/backup.sql", "high", "database dump", _SQL),
    ExposedPath("/dump.sql", "high", "database dump", _SQL),
    ExposedPath("/database.sql", "high", "database dump", _SQL),
    ExposedPath("/backup.zip", "high", "backup archive", lambda b: b.startswith(b"PK\x03\x04")),
    ExposedPath("/backup.tar.gz", "high", "backup archive", lambda b: b.startswith(b"\x1f\x8b")),
    ExposedPath("/.DS_Store", "low", "macOS folder index (.DS_Store)", lambda b: b[4:8] == b"Bud1"),
    ExposedPath("/phpinfo.php", "medium", "phpinfo() page", lambda b: b"PHP Version" in b and b"phpinfo" in b),
    ExposedPath("/server-status", "medium", "Apache server status page", lambda b: b"Apache Server Status" in b),
    ExposedPath(
        "/debug",
        "medium",
        "debug page",
        lambda b: bool(re.search(rb"Traceback \(most recent call last\)|Werkzeug Debugger|DEBUG\s*=\s*True", b)),
    ),
    ExposedPath("/ftp", "medium", "public directory listing", _LISTING),
    ExposedPath("/backup", "medium", "public directory listing", _LISTING),
    ExposedPath("/backups", "medium", "public directory listing", _LISTING),
    ExposedPath("/uploads", "medium", "public directory listing", _LISTING),
    ExposedPath("/metrics", "low", "server metrics (Prometheus)", lambda b: b"# HELP " in b and b"# TYPE " in b),
    ExposedPath(
        "/api-docs", "low", "API documentation (Swagger)", lambda b: bool(re.search(rb"swagger|openapi", b, re.I))
    ),
    ExposedPath("/swagger.json", "low", "API specification", lambda b: bool(re.search(rb'"(swagger|openapi)"\s*:', b))),
    ExposedPath("/openapi.json", "low", "API specification", lambda b: bool(re.search(rb'"(swagger|openapi)"\s*:', b))),
]


# --- the checks ---------------------------------------------------------------------------------

_LINKS_JS = r"""
() => {
  const out = [...document.querySelectorAll('a[href]')].map(a => a.href);
  // Angular-style links on buttons (routerLink="/basket") never appear as <a href>.
  const hash = location.hash.startsWith('#/');
  for (const el of document.querySelectorAll('[routerlink], [ng-reflect-router-link]')) {
    const to = el.getAttribute('routerlink') || el.getAttribute('ng-reflect-router-link');
    if (to && to.startsWith('/')) out.push(location.origin + '/' + (hash ? '#' + to : to.slice(1)));
  }
  return out;
}
"""

_FIND_FIELDS_JS = r"""
() => {
  const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const pw = [...document.querySelectorAll('input[type=password]')].find(visible);
  if (!pw) return null;
  const scope = pw.form || document;
  const inputs = [...scope.querySelectorAll('input')].filter(visible)
    .filter(e => !['password', 'hidden', 'checkbox', 'radio', 'submit', 'button'].includes(e.type));
  const score = e => {
    const s = [e.type, e.name, e.id, e.autocomplete, e.placeholder, e.getAttribute('aria-label')]
      .join(' ').toLowerCase();
    return (e.type === 'email' ? 4 : 0) + (/user|login/.test(s) ? 3 : 0) + (/mail/.test(s) ? 3 : 0);
  };
  inputs.sort((a, b) => score(b) - score(a));
  const mark = (e, v) => { e.setAttribute('data-ghostqa', v); };
  mark(pw, 'password');
  if (inputs[0]) mark(inputs[0], 'username');
  const submit = [...scope.querySelectorAll('button, input[type=submit]')].filter(visible)
    .find(b => b.type === 'submit' || /log ?in|sign ?in|continue/i.test(b.innerText || b.value || ''));
  if (submit) mark(submit, 'submit');
  return { username: !!inputs[0], submit: !!submit };
}
"""


class ActiveChecks:
    def __init__(
        self,
        session: BrowserSession,
        accounts: list[Account],
        seeds: list[str] | None = None,
        login_path: str | None = None,
    ):
        self.session = session
        self.accounts = accounts
        self.seeds = seeds or []
        self.login_path = login_path
        self.notes: list[str] = []  # what was skipped and why (shown in the run log, not as findings)
        self.base = session.base_url
        self.origin = session.origin

    # --- helpers ------------------------------------------------------------------------------

    def _same_origin(self, url: str) -> bool:
        p = urlparse(url)
        return f"{p.scheme}://{p.netloc}" == self.origin

    def _get(self, client, url: str, headers: dict | None = None):
        """One paced, counted GET. None if the request cap is reached or the request failed."""
        if not self.session.spend_request():
            return None
        try:
            return client.get(url, headers=headers or {}, timeout=15_000, max_redirects=0)
        except PlaywrightError:
            return None

    @staticmethod
    def _settle(page: Page, ms: int = 3_000) -> None:
        try:
            page.wait_for_load_state("networkidle", timeout=ms)
        except PlaywrightError:
            pass
        page.wait_for_timeout(400)

    # --- logging in ---------------------------------------------------------------------------

    def login(self, account: Account, record: bool = False) -> LoggedIn | None:
        ctx = self.session.isolated_context()
        page = ctx.new_page()
        state = LoggedIn(account=account, context=ctx, page=page)
        encoded = (account.password, quote_plus(account.password), json.dumps(account.password)[1:-1])
        login_req: dict = {}

        def on_request(req) -> None:
            if not self._same_origin(req.url):
                return
            if req.method == "POST" and not login_req:
                data = req.post_data or ""
                if any(e and e in data for e in encoded):
                    login_req["req"] = req
            elif login_req and (auth := req.headers.get("authorization")):
                state.headers["Authorization"] = auth  # token apps send this after logging in

        def on_response(res) -> None:
            req = res.request
            if not (
                record
                and req.method == "GET"
                and req.resource_type in ("fetch", "xhr")
                and self._same_origin(res.url)
                and 200 <= res.status < 300
                and "json" in res.headers.get("content-type", "")
                and res.url not in state.exchanges
            ):
                return
            try:
                body = res.text()
            except PlaywrightError:
                return
            if len(body) <= MAX_BODY:
                state.exchanges[res.url] = Exchange(res.url, res.status, body, page.url)

        page.on("request", on_request)
        page.on("response", on_response)
        try:
            if not self._open_login_form(page):
                self.notes.append(f"Could not find a login form to sign in as {account.label}.")
                ctx.close()
                return None
            page.fill('[data-ghostqa="username"]', account.username)
            page.fill('[data-ghostqa="password"]', account.password)
            page.press('[data-ghostqa="password"]', "Enter")
            self._wait_for(page, lambda: "req" in login_req, 2_000)
            if "req" not in login_req and page.locator('[data-ghostqa="submit"]').count():
                page.eval_on_selector('[data-ghostqa="submit"]', "b => b.click()")  # works under overlays too
            self._wait_for(page, lambda: "req" in login_req, 6_000)
            self._settle(page)
            req = login_req.get("req")
            try:
                response = req.response() if req else None
            except PlaywrightError:
                response = None
            if response is None or response.status >= 400:
                status = response.status if response else "no request"
                self.notes.append(f"Signing in as {account.label} failed ({status}); check the test account.")
                ctx.close()
                return None
            state.request = LoginRequest(req.method, req.url, req.headers.get("content-type", ""), req.post_data or "")
            # Load the home page logged in, so token-based apps show which header they authenticate with.
            page.goto(self.base, wait_until="domcontentloaded")
            self._settle(page)
            return state
        except PlaywrightError as e:
            self.notes.append(f"Signing in as {account.label} failed: {str(e).splitlines()[0][:120]}")
            ctx.close()
            return None

    def _open_login_form(self, page: Page) -> bool:
        paths = [self.login_path] if self.login_path else []
        paths += ["/", *LOGIN_PATHS]
        for path in paths:
            try:
                page.goto(urljoin(self.base, path), wait_until="domcontentloaded")
                self._settle(page, 2_500)
                page.keyboard.press("Escape")  # close a welcome dialog, if any
                fields = page.evaluate(_FIND_FIELDS_JS)
            except PlaywrightError:
                continue
            if fields and fields["username"]:
                return True
        return False

    @staticmethod
    def _wait_for(page: Page, cond, ms: int) -> None:
        # page.wait_for_timeout, not time.sleep: Playwright delivers events only during its own calls.
        end = time.monotonic() + ms / 1000
        while not cond() and time.monotonic() < end:
            page.wait_for_timeout(100)

    # --- S5: broken access control (IDOR) -----------------------------------------------------

    def explore_as(self, user: LoggedIn) -> None:
        """Visit up to MAX_CRAWL_PAGES same-origin pages as this user; their API calls are recorded.

        Account pages (orders, profile, basket...) go first, and at most PAGES_PER_PATTERN pages of
        one kind (/products/1, /products/2...) are visited, so private objects are reached early.
        """
        # Seeds with an object id (/orders/1004) came from the explorer's own account, not A's:
        # skip them, so every object A records was reached through A's own pages (A owns it).
        queue = list(dict.fromkeys([self.base, *(u for u in self.seeds if object_pattern(u) is None)]))
        seen: set[str] = set()
        per_pattern: dict[str, int] = {}
        while queue and len(seen) < MAX_CRAWL_PAGES and not self.session.request_cap_reached:
            queue.sort(key=lambda u: 0 if ACCOUNT_PAGE.search(urlparse(u).path + urlparse(u).fragment) else 1)
            url = queue.pop(0)
            key = url.split("#")[0] if "#/" not in url else url
            pattern = object_pattern(url) or key
            if key in seen or DESTRUCTIVE.search(url) or not self._same_origin(url):
                continue
            if per_pattern.get(pattern, 0) >= PAGES_PER_PATTERN:
                continue
            seen.add(key)
            per_pattern[pattern] = per_pattern.get(pattern, 0) + 1
            try:
                user.page.goto(url, wait_until="domcontentloaded")
                self._settle(user.page)
                links = user.page.evaluate(_LINKS_JS)
            except PlaywrightError:
                continue
            for link in links:
                if self._same_origin(link) and link not in queue:
                    queue.append(link)

    def check_idor(self, a: LoggedIn, b: LoggedIn) -> list[Issue]:
        candidates: dict[str, Exchange] = {}
        for ex in a.exchanges.values():
            pattern = object_pattern(ex.url)
            if pattern and pattern not in candidates:
                candidates[pattern] = ex
        if not candidates:
            self.notes.append(
                f"Access control: no API call with an object id was seen as {a.account.label}; nothing to replay."
            )
            return []
        anon = self.session.api_client()
        issues = []
        try:
            for pattern, ex in list(candidates.items())[:MAX_REPLAYS]:
                logged_out = self._get(anon, ex.url)
                if logged_out is None:
                    break
                if logged_out.status < 300 and same_data(ex.body, logged_out.text()):
                    continue  # public data: anyone may read it
                as_b = self._get(b.context.request, ex.url, b.headers)
                if as_b is None:
                    break
                if not (200 <= as_b.status < 300 and same_data(ex.body, as_b.text())):
                    continue
                issues.append(self._idor_issue(pattern, ex, logged_out.status, a.account, b.account))
        finally:
            anon.dispose()
        return issues

    def _idor_issue(self, pattern: str, ex: Exchange, anon_status: int, a: Account, b: Account) -> Issue:
        path = _path(ex.url)
        return Issue(
            kind="idor",
            severity="critical",
            title=f"Other users' data is readable: {pattern}",
            description=(
                f"Logged in as {b.label}, GhostQA requested {path}, which belongs to {a.label}, and got "
                f"{a.label}'s data back. Logged out, the same request is refused ({anon_status}), so the data "
                "is private, but the server never checks who owns it. Changing the id in the URL is enough "
                "to read other people's data."
            ),
            subject=pattern,
            page=_path(ex.page),
            url=ex.url,
            evidence=(
                f"As {a.label} ({a.username}), the owner:\n  GET {path} -> {ex.status}\n  {_excerpt(ex.body)}\n\n"
                f"Logged out:\n  GET {path} -> {anon_status}\n\n"
                f"As {b.label} ({b.username}), another user:\n  GET {path} -> 200, exactly the same data"
            ),
            repro=[
                f"Log in as {a.label} ({a.username}) and open the page that loads {path} ({_path(ex.page)}).",
                f"Log out, then log in as {b.label} ({b.username}).",
                f"Open {urljoin(self.base, path)} directly (or replay the request with {b.label}'s session).",
                f"{a.label}'s data is shown, although it belongs to another user.",
            ],
        )

    # --- S6: login rate limit -------------------------------------------------------------------

    def check_rate_limit(self, a: LoggedIn) -> list[Issue]:
        req = a.request
        wrong = "ghostqa-wrong-" + secrets.token_hex(4)
        body = wrong_password_body(req, a.account.password, wrong) if req else None
        if body is None:
            self.notes.append("Login rate limit: could not rebuild the login request with a wrong password; skipped.")
            return []
        client = self.session.api_client()
        results: list[tuple[int, float, str]] = []
        try:
            for _ in range(RATE_LIMIT_ATTEMPTS):
                if not self.session.spend_request():
                    break
                started = time.monotonic()
                try:
                    res = client.fetch(
                        req.url,
                        method=req.method,
                        data=body,
                        headers={"Content-Type": req.content_type or "application/x-www-form-urlencoded"},
                        timeout=15_000,
                        max_redirects=0,
                    )
                except PlaywrightError:
                    results.append((0, (time.monotonic() - started) * 1000, "timed out"))
                    break
                ms = (time.monotonic() - started) * 1000
                text = res.text()[:500]
                results.append((res.status, ms, text))
                if res.status in (429, 423) or res.headers.get("retry-after") or BLOCKED_TEXT.search(text):
                    return []  # the site pushes back: protected
        finally:
            client.dispose()
        if len(results) < RATE_LIMIT_ATTEMPTS or any(s == 0 or s < 300 for s, _, _ in results):
            self.notes.append("Login rate limit: inconclusive (a request failed or was accepted); no finding.")
            return []
        first = median(ms for _, ms, _ in results[:3])
        last = median(ms for _, ms, _ in results[-3:])
        if last > 3 * first + 1000:
            return []  # it slows attackers down: also a defense
        statuses = sorted({s for s, _, _ in results})
        path = _path(req.url)
        return [
            Issue(
                kind="no_rate_limit",
                severity="medium",
                title=f"Unlimited login attempts: {req.method} {urlparse(req.url).path}",
                description=(
                    f"GhostQA sent {len(results)} wrong passwords in a row for the test account "
                    f"{a.account.label}. Every one was answered normally ({', '.join(map(str, statuses))}) "
                    "and none was blocked, slowed down or asked for a CAPTCHA, so an attacker can guess "
                    "passwords as fast as the server answers."
                ),
                subject=urlparse(req.url).path,
                page=path,
                url=req.url,
                evidence=(
                    f"{req.method} {path} with a wrong password for {a.account.username}, {len(results)} times "
                    f"(~2 per second):\n"
                    + "\n".join(f"  #{i + 1:>2} -> {s} in {ms:.0f} ms" for i, (s, ms, _) in enumerate(results))
                    + f"\nFirst answer: {_excerpt(results[0][2])}"
                ),
                repro=[
                    f"Send {req.method} {path} with the test account and a wrong password, "
                    f"{RATE_LIMIT_ATTEMPTS} times in a row.",
                    "Every attempt gets the same 'wrong password' answer; none is blocked (no 429) or slowed down.",
                ],
            )
        ]

    # --- S4: exposed files ----------------------------------------------------------------------

    def check_exposed_files(self) -> list[Issue]:
        client = self.session.api_client()
        issues = []
        try:
            baseline = self._get(client, urljoin(self.origin, f"/ghostqa-missing-{secrets.token_hex(4)}"))
            soft404 = baseline.body() if baseline is not None and baseline.status < 300 else None
            for item in EXPOSED_PATHS:
                res = self._get(client, urljoin(self.origin, item.path))
                if res is not None and res.status in (301, 302, 307, 308):
                    # e.g. /ftp -> /ftp/; follow only a redirect that stays on the same site (R5)
                    target = urljoin(urljoin(self.origin, item.path), res.headers.get("location", ""))
                    res = self._get(client, target) if self._same_origin(target) else res
                if res is None:
                    break
                if res.status != 200:
                    continue
                body = res.body()[:MAX_BODY]
                if (soft404 is not None and body == soft404[:MAX_BODY]) or not item.looks_right(body):
                    continue
                issues.append(self._exposed_issue(item, res.headers.get("content-type", ""), body))
        finally:
            client.dispose()
        return issues

    def _exposed_issue(self, item: ExposedPath, content_type: str, body: bytes) -> Issue:
        url = urljoin(self.origin, item.path)
        text = _text(body)
        if item.path.startswith("/.env"):  # show the keys, never the values (R7)
            preview = "\n".join(
                re.sub(r"=.*", "=…", line) for line in text.splitlines() if re.match(r"[A-Z][A-Z0-9_]+=", line)
            )[:600]
        elif _not_html(body):
            preview = _excerpt(text)
        elif _LISTING(body):
            hrefs = re.findall(r"<a [^>]*href=[\"']([^\"']+)[\"']", text)
            names = [h.rstrip("/").rsplit("/", 1)[-1] for h in hrefs]
            skip = {"", "..", ".", item.path.strip("/")}
            preview = "Files listed: " + ", ".join(n for n in dict.fromkeys(names) if n not in skip)[:600]
        else:
            visible = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
            preview = _excerpt(re.sub(r"<[^>]+>", " ", visible))
        return Issue(
            kind="exposed_file",
            severity=item.severity,
            title=f"Exposed {item.what}: {item.path}",
            description=(
                f"Anyone can download {item.path}, the site's {item.what}, without logging in. "
                "Files like this should never be served to the public."
            ),
            subject=item.path,
            page=item.path,
            url=url,
            evidence=f"GET {item.path} -> 200 ({content_type or 'no content type'}), logged out\n{preview}",
            repro=[f"Open {url} in a private window.", f"The {item.what} is shown or downloaded."],
        )

    # --- S7: CORS -------------------------------------------------------------------------------

    def check_cors(self, api_urls: list[str]) -> list[Issue]:
        client = self.session.api_client()
        targets = list(dict.fromkeys([*api_urls[:5], self.base]))
        try:
            for url in targets:
                res = self._get(client, url, {"Origin": CORS_TEST_ORIGIN})
                if res is None:
                    break
                allow = res.headers.get("access-control-allow-origin", "")
                creds = res.headers.get("access-control-allow-credentials", "").lower() == "true"
                if allow == CORS_TEST_ORIGIN and creds:
                    return [self._cors_issue(url, allow)]
        finally:
            client.dispose()
        return []

    def _cors_issue(self, url: str, allow: str) -> Issue:
        path = _path(url)
        return Issue(
            kind="cors_misconfig",
            severity="high",
            title=f"Any website can read logged-in users' data (CORS): {urlparse(url).path}",
            description=(
                "The server copies whatever Origin it is sent into Access-Control-Allow-Origin and also "
                "allows credentials. A page on any other website can therefore call this API with the "
                "visitor's cookies and read the answer."
            ),
            subject="Access-Control-Allow-Origin",
            page=path,
            url=url,
            evidence=(
                f"GET {path}\nOrigin: {CORS_TEST_ORIGIN}\n\n"
                f"Access-Control-Allow-Origin: {allow}\nAccess-Control-Allow-Credentials: true"
            ),
            repro=[
                f"curl -i -H 'Origin: {CORS_TEST_ORIGIN}' {url}",
                "The response allows that origin, with credentials.",
            ],
        )

    # --- all together ---------------------------------------------------------------------------

    def run(self) -> list[Issue]:
        issues: list[Issue] = []
        issues += self.check_exposed_files()
        a = b = None
        try:
            if len(self.accounts) >= 2:
                a = self.login(self.accounts[0], record=True)
                b = self.login(self.accounts[1]) if a else None
                if a and b:
                    self.explore_as(a)
                    issues += self.check_idor(a, b)
            else:
                self.notes.append("Access control and login rate limit need two test accounts (user A and user B).")
            api_urls = list(a.exchanges) if a else []
            api_urls += [u for u, status in self.session.captured.api_urls.items() if status < 400]
            issues += self.check_cors(api_urls)
            if a:  # last: a site that does rate-limit may lock test account A for a while
                issues += self.check_rate_limit(a)
        finally:
            for user in (a, b):
                if user:
                    try:
                        user.context.close()
                    except PlaywrightError:
                        pass
        return issues
