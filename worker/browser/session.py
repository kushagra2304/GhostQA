"""A Playwright browser session the agent drives one action at a time.

Besides acting, it records what the page did (console errors, failed requests,
slow requests, blocked off-site navigations) and what each action changed, so the
detectors can turn facts into findings. It also offers small read-only probes the
detectors use: link status checks, broken-image scans and a phone-width render.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from worker.browser.elements import Element, PageSummary, extract_elements, selector_for, summarize_page
from worker.tracing import trace_tool

VIEWPORT = {"width": 1280, "height": 800}
MOBILE_VIEWPORT = {"width": 375, "height": 812}
ACTION_TIMEOUT_MS = 5_000
NAV_TIMEOUT_MS = 20_000
SETTLE_TIMEOUT_MS = 8_000  # longest we wait for an action's own requests
SLOW_REQUEST_MS = 5_000
QUIET_S = 0.35  # network quiet time that counts as 'the page has settled'
DOM_STABLE_MAX_S = 2.0  # then wait at most this long for the page to stop changing
MIN_ACTION_INTERVAL_S = 0.5  # safety rule R4: human-like pace, at most ~2 actions per second
MIN_PROBE_INTERVAL_S = 0.5  # same pace for link checks
MAX_REQUESTS_PER_RUN = 3000  # safety rules R3/R4: hard cap on requests to the target in one run
MAX_SCRIPTS = 120
MAX_SCRIPT_BYTES = 5_000_000
TRACKED_TYPES = ("fetch", "xhr", "document")


@dataclass
class PageEvent:
    """Something the page did that a detector may care about."""

    # console_error | page_error | http_error | request_failed | slow_request | blocked_navigation | popup_closed
    kind: str
    message: str
    url: str  # page URL when it happened
    status: int | None = None
    request: str | None = None  # "METHOD path?query" for network events
    resource_type: str | None = None
    prefetch: bool = False
    duration_ms: float | None = None


@dataclass
class SecurityCapture:
    """What security mode keeps from normal browsing. Nothing here required an extra request."""

    documents: list[tuple[str, int, dict]] = field(default_factory=list)  # (url, status, headers)
    cookies: list[tuple[str, str]] = field(default_factory=list)  # (url, raw Set-Cookie header)
    scripts: dict[str, str] = field(default_factory=dict)  # url -> body (any origin: the browser ran it)
    pages: dict[str, str] = field(default_factory=dict)  # same-origin HTML (inline scripts)
    insecure_requests: list[tuple[str, str]] = field(default_factory=list)  # (page, http:// resource)
    api_urls: dict[str, int] = field(default_factory=dict)  # same-origin fetch/XHR URL -> status


@dataclass
class Observation:
    url: str
    summary: PageSummary
    elements: list[Element]
    screenshot: bytes  # JPEG
    fingerprint: str  # changes when visible text or form values change

    def element(self, element_id: int | None) -> Element | None:
        return next((e for e in self.elements if e.id == element_id), None)


@dataclass
class ActionOutcome:
    ok: bool
    error: str | None = None
    url_before: str = ""
    url_after: str = ""
    dom_changed: bool = False
    requests: list[str] = field(default_factory=list)  # "METHOD path -> status" for requests the action started
    messages_after: list[str] = field(default_factory=list)  # alert/status messages on screen afterwards
    validation_blocked: bool = False  # the browser's own form validation stopped a submit
    crash_text: str | None = None  # error page / blank page text after the action
    text_length: int = 0  # visible text on the page after the action
    duration_ms: int = 0

    @property
    def navigated(self) -> bool:
        return self.url_before != self.url_after

    @property
    def pending(self) -> list[str]:
        """Requests this action started that were still running when we stopped waiting."""
        return [r for r in self.requests if r.endswith("-> pending")]

    @property
    def no_effect(self) -> bool:
        """The action ran but nothing happened: no navigation, no DOM change, no request."""
        return self.ok and not self.navigated and not self.dom_changed and not self.requests

    def describe(self) -> str:
        if not self.ok:
            return f"failed: {self.error}"
        if self.navigated:
            return f"navigated to {urlparse(self.url_after).path or '/'}"
        if self.validation_blocked:
            return "the browser blocked the form (a field is invalid)"
        if self.dom_changed:
            return "page content changed" + (f" ({len(self.requests)} requests)" if self.requests else "")
        if self.requests:
            return f"sent {len(self.requests)} request(s), page did not change"
        return "no visible effect"


_FINGERPRINT_JS = r"""
() => {
  const values = [...document.querySelectorAll('input, textarea, select')]
    .map(e => (e.type === 'checkbox' || e.type === 'radio') ? e.checked : e.value);
  return (document.body ? document.body.innerText : '') + '\u0000' + JSON.stringify(values);
}
"""

# After an action: on-screen messages, and signs that the page crashed.
_AFTER_JS = r"""
() => {
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const messages = [...document.querySelectorAll('[role=alert], [role=status], .error, .toast')]
    .map(m => clean(m.innerText)).filter(Boolean).slice(0, 5);
  const text = clean(document.body ? document.body.innerText : '');
  const crash = new RegExp(['application error', 'unhandled runtime error', 'internal server error',
    'a client-side exception has occurred', "this page isn.t working", "this page couldn.t load"].join('|'), 'i');
  let crashText = null;
  if (crash.test(text)) crashText = text.slice(0, 200);
  else if (text.length < 5 && document.readyState !== 'loading') crashText = '(blank page)';
  return {messages, crashText, textLength: text.length};
}
"""

_BROKEN_IMAGES_JS = r"""
() => [...document.images]
  .filter(i => i.complete && i.naturalWidth === 0 && i.currentSrc && !i.currentSrc.startsWith('data:'))
  .map(i => ({src: i.currentSrc, alt: i.alt || ''}))
"""

# Elements that stick out past the right edge of a phone-width viewport.
_OVERFLOW_JS = r"""
() => {
  const vw = document.documentElement.clientWidth;
  const scrolls = document.documentElement.scrollWidth > vw + 1;
  if (!scrolls) return {scrolls, vw, offenders: []};
  const describe = el => {
    if (el.dataset && el.dataset.testid) return `[data-testid=${el.dataset.testid}]`;
    if (el.id) return `#${el.id}`;
    const cls = [...el.classList].slice(0, 3).join('.');
    return el.tagName.toLowerCase() + (cls ? '.' + cls : '');
  };
  const all = [...document.body.querySelectorAll('*')].filter(el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && (r.right > vw + 1);
  });
  const outer = all.filter(el => !all.some(o => o !== el && o.contains(el) && o.getBoundingClientRect().right > vw + 1
                                               && o.getBoundingClientRect().width > vw));
  const wide = outer.filter(el => el.getBoundingClientRect().width > vw * 0.6);
  return {scrolls, vw, offenders: (wide.length ? wide : outer).slice(0, 3).map(el => ({
    selector: describe(el), width: Math.round(el.getBoundingClientRect().width),
    text: (el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60)}))};
}
"""

_VALIDATION_JS = "el => !!(el.form && !el.form.checkValidity())"


def _is_prefetch(request) -> bool:
    """Speculative requests the browser or framework makes on its own (not user actions)."""
    try:
        headers = request.headers
    except PlaywrightError:
        return False
    if headers.get("next-router-prefetch"):
        return True
    return any("prefetch" in (headers.get(h) or "").lower() for h in ("purpose", "sec-purpose"))


class BrowserSession:
    """One browser, one tab, one origin."""

    def __init__(
        self,
        base_url: str,
        *,
        headless: bool = True,
        viewport: dict | None = None,
        record_dir: Path | None = None,
        capture_security: bool = False,
        max_requests: int = MAX_REQUESTS_PER_RUN,
    ):
        parsed = urlparse(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"not an http(s) URL: {base_url}")
        self.base_url = base_url
        self.origin = f"{parsed.scheme}://{parsed.netloc}"
        # Hosted service: the scan browser must not reach the server's own network (SSRF).
        from worker.security.targets import hosted, is_private_url  # (worker.security imports this module)

        self._is_private_url = is_private_url
        self.block_private = hosted() and not is_private_url(base_url)
        # Safety rules R3/R4: a hard cap on requests to the target per run.
        self.max_requests = max_requests
        self.request_count = 0
        self.request_cap_reached = False
        # Security mode: keep what the browser already received (headers, cookies, scripts).
        self.capture_security = capture_security
        self.captured = SecurityCapture()
        self.headless = headless
        self.viewport = viewport or VIEWPORT
        self.record_dir = record_dir  # when set: video of the run + HAR network log
        self.events: list[PageEvent] = []
        self.started_at = 0.0
        self._action_requests: dict[object, str] = {}  # requests started by the current action -> label
        self._started: dict[object, float] = {}
        self._last_action = 0.0
        self._last_probe = 0.0
        self._last_request_at = 0.0
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.page: Page | None = None
        self.video_path: Path | None = None
        self.har_path: Path | None = None

    # --- lifecycle --------------------------------------------------------------

    def __enter__(self) -> BrowserSession:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def start(self) -> None:
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.headless)
        options: dict = {"viewport": self.viewport}
        if self.record_dir:
            self.record_dir.mkdir(parents=True, exist_ok=True)
            self.har_path = self.record_dir / "network.har"
            options.update(
                record_video_dir=str(self.record_dir / "video"),
                record_video_size=self.viewport,
                record_har_path=str(self.har_path),
                record_har_content="omit",
            )
        self._context = self._browser.new_context(**options)
        self._context.set_default_timeout(ACTION_TIMEOUT_MS)
        self._context.set_default_navigation_timeout(NAV_TIMEOUT_MS)
        self._context.route("**/*", self._guard_navigation)
        self.page = self._context.new_page()
        self.started_at = time.monotonic()
        self._listen(self.page)
        # Registered after our own tab exists, so only extra tabs/popups are closed.
        self._context.on("page", self._on_new_page)

    def close(self) -> None:
        video = None
        try:
            video = self.page.video if self.page else None
        except PlaywrightError:
            pass
        for closer in (self._context, self._browser):
            try:
                if closer:
                    closer.close()  # closing the context writes the video and HAR files
            except PlaywrightError:
                pass
        if video is not None:
            try:
                self.video_path = Path(video.path())
            except PlaywrightError:
                pass
        if self._pw:
            self._pw.stop()

    def elapsed_s(self) -> float:
        """Seconds since the browser started, i.e. the position in the run video."""
        return round(time.monotonic() - self.started_at, 1)

    # --- event capture ------------------------------------------------------------

    def _same_origin(self, url: str) -> bool:
        p = urlparse(url)
        return f"{p.scheme}://{p.netloc}" == self.origin

    def _guard_navigation(self, route, request) -> None:
        """Safety rule R5: never leave the target's origin. R3/R4: cap requests to the target."""
        if request.is_navigation_request() and not self._same_origin(request.url):
            self._record("blocked_navigation", f"blocked navigation to another site: {request.url}")
            route.fulfill(status=204, body="")  # 204 keeps the browser on the current page
            return
        if self.block_private and not self._same_origin(request.url) and self._is_private_url(request.url):
            self._record("blocked_private", f"blocked a request to a private address: {request.url}")
            route.abort("blockedbyclient")
            return
        if self._same_origin(request.url):
            self.request_count += 1
            if self.request_count > self.max_requests:
                if not self.request_cap_reached:
                    self._record("request_cap", f"stopped sending requests: per-run cap of {self.max_requests}")
                self.request_cap_reached = True
                route.abort("blockedbyclient")
                return
        route.continue_()

    def _on_new_page(self, page: Page) -> None:
        if page is self.page:
            return
        self._record("popup_closed", f"closed a new tab/window ({page.url or 'about:blank'})")
        try:
            page.close()
        except PlaywrightError:
            pass

    def _record(self, kind: str, message: str, **extra) -> None:
        url = self.page.url if self.page else ""
        self.events.append(PageEvent(kind=kind, message=message[:500], url=url, **extra))

    def _listen(self, page: Page) -> None:
        page.on("console", lambda m: self._record("console_error", m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self._record("page_error", str(e)))
        page.on("request", self._on_request)
        page.on("requestfinished", self._on_finished)
        page.on("requestfailed", self._on_failed)
        page.on("response", self._on_response)

    def _on_response(self, response) -> None:
        """Security mode only: remember headers, cookies and script bodies the browser received."""
        if not self.capture_security:
            return
        try:
            request = response.request
            same_origin = self._same_origin(response.url)
            if same_origin:
                cookies = [h["value"] for h in response.headers_array() if h["name"].lower() == "set-cookie"]
                self.captured.cookies += [(response.url, c) for c in cookies]
                if request.resource_type == "document" and request.method == "GET":
                    self.captured.documents.append((response.url, response.status, dict(response.headers)))
                if request.resource_type in ("fetch", "xhr") and len(self.captured.api_urls) < 200:
                    self.captured.api_urls.setdefault(response.url, response.status)
            if request.resource_type == "script" and response.ok and len(self.captured.scripts) < MAX_SCRIPTS:
                body = response.body()
                if len(body) <= MAX_SCRIPT_BYTES:
                    self.captured.scripts[response.url] = body.decode("utf-8", errors="replace")
            if request.resource_type == "document" and same_origin and response.ok and request.method == "GET":
                body = response.body()
                if len(body) <= MAX_SCRIPT_BYTES:
                    self.captured.pages[response.url] = body.decode("utf-8", errors="replace")
            if self.base_url.startswith("https://") and response.url.startswith("http://"):
                self.captured.insecure_requests.append((self.page.url if self.page else "", response.url))
        except PlaywrightError:
            pass  # the page navigated away before the body arrived; nothing to keep

    @staticmethod
    def label(url: str, method: str = "GET") -> str:
        p = urlparse(url)
        return f"{method} {p.path or '/'}" + (f"?{p.query}" if p.query else "")

    def _on_request(self, request) -> None:
        self._started[request] = time.monotonic()
        if request.resource_type in TRACKED_TYPES and not _is_prefetch(request):
            self._last_request_at = time.monotonic()
        if self._same_origin(request.url) and request.resource_type in TRACKED_TYPES and not _is_prefetch(request):
            self._action_requests[request] = self.label(request.url, request.method) + " -> pending"

    def _elapsed(self, request) -> float | None:
        start = self._started.pop(request, None)
        return round((time.monotonic() - start) * 1000) if start is not None else None

    def _net_event(self, kind: str, request, message: str, **extra) -> None:
        self._record(
            kind,
            message,
            request=self.label(request.url, request.method),
            resource_type=request.resource_type,
            prefetch=_is_prefetch(request),
            **extra,
        )

    def _on_finished(self, request) -> None:
        ms = self._elapsed(request)
        try:
            response = request.response()
        except PlaywrightError:
            response = None
        if request in self._action_requests:
            status = response.status if response is not None else "?"
            self._action_requests[request] = f"{self.label(request.url, request.method)} -> {status}"
        if not self._same_origin(request.url):
            return
        if response is not None and response.status >= 400:
            self._net_event(
                "http_error",
                request,
                f"{request.method} {request.url} -> {response.status}",
                status=response.status,
                duration_ms=ms,
            )
        elif ms is not None and ms >= SLOW_REQUEST_MS:
            self._net_event(
                "slow_request",
                request,
                f"{request.method} {request.url} took {ms} ms",
                status=response.status if response else None,
                duration_ms=ms,
            )

    def _on_failed(self, request) -> None:
        ms = self._elapsed(request)
        failure = request.failure or "failed"
        if request in self._action_requests:
            self._action_requests[request] = f"{self.label(request.url, request.method)} -> failed"
        if "blockedbyclient" in failure.lower() or not self._same_origin(request.url):
            return  # our own off-site block, already recorded
        self._net_event("request_failed", request, f"{request.method} {request.url}: {failure}", duration_ms=ms)

    def drain_events(self) -> list[PageEvent]:
        events, self.events = self.events, []
        return events

    # --- observing ----------------------------------------------------------------

    def fingerprint(self) -> str:
        try:
            text = self.page.evaluate(_FINGERPRINT_JS)
        except PlaywrightError:
            text = ""
        return hashlib.sha1(f"{self.page.url}\0{text}".encode()).hexdigest()

    def observe(self) -> Observation:
        page = self.page
        try:
            summary = summarize_page(page)
            elements = extract_elements(page)
        except PlaywrightError:  # page mid-navigation or crashed
            summary, elements = PageSummary(), []
        return Observation(
            url=page.url,
            summary=summary,
            elements=elements,
            screenshot=self.screenshot(),
            fingerprint=self.fingerprint(),
        )

    def screenshot(self) -> bytes:
        try:
            return self.page.screenshot(type="jpeg", quality=55, timeout=10_000)
        except PlaywrightError:
            return b""

    # --- probes (read-only; used by detectors) ------------------------------------

    def broken_images(self) -> list[dict]:
        try:
            return self.page.evaluate(_BROKEN_IMAGES_JS)
        except PlaywrightError:
            return []

    def check_link(self, path: str) -> int | None:
        """HTTP status of a same-site link, using the session's cookies. None if it timed out."""
        url = self.resolve(path)
        if not self.spend_request():
            return None
        try:
            return self._context.request.get(url, timeout=10_000, max_redirects=5).status
        except PlaywrightError:
            return None

    def spend_request(self) -> bool:
        """Pace and count one request GhostQA sends itself (link checks, active security checks).

        These do not pass through the browser's router, so they are counted here against the
        same per-run cap (R4). False once the cap is reached: do not send it.
        """
        if self.request_count >= self.max_requests:
            if not self.request_cap_reached:
                self._record("request_cap", f"stopped sending requests: per-run cap of {self.max_requests}")
            self.request_cap_reached = True
            return False
        wait = MIN_PROBE_INTERVAL_S - (time.monotonic() - self._last_probe)
        if wait > 0:
            time.sleep(wait)
        self._last_probe = time.monotonic()
        self.request_count += 1
        return True

    def isolated_context(self) -> BrowserContext:
        """A fresh browser context (no cookies) under the same guards: same-origin only, request cap."""
        ctx = self._browser.new_context(viewport=self.viewport)
        ctx.set_default_timeout(ACTION_TIMEOUT_MS)
        ctx.set_default_navigation_timeout(NAV_TIMEOUT_MS)
        ctx.route("**/*", self._guard_navigation)
        return ctx

    def api_client(self):
        """A cookie-less HTTP client for logged-out probes. Count each request with spend_request()."""
        return self._pw.request.new_context(ignore_https_errors=False)

    def mobile_check(self, url: str) -> tuple[dict, bytes]:
        """Render `url` at phone width in a separate tab with the same cookies.

        Returns the overflow report and a screenshot. The main tab is untouched.
        """
        ctx = self._browser.new_context(viewport=MOBILE_VIEWPORT, storage_state=self._context.storage_state())
        ctx.route("**/*", self._guard_navigation)
        try:
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=10_000)
            try:
                page.wait_for_load_state("networkidle", timeout=3_000)
            except PlaywrightTimeout:
                pass
            return page.evaluate(_OVERFLOW_JS), page.screenshot(type="jpeg", quality=55, full_page=False)
        except PlaywrightError:
            return {"scrolls": False, "offenders": []}, b""
        finally:
            ctx.close()

    # --- acting -------------------------------------------------------------------

    def _pace(self) -> None:
        wait = MIN_ACTION_INTERVAL_S - (time.monotonic() - self._last_action)
        if wait > 0:
            time.sleep(wait)
        self._last_action = time.monotonic()

    def _settle(self) -> None:
        """Wait for the page to finish reacting to an action.

        Playwright's "networkidle" load state fires once per page load, so it does not
        wait for a fetch that a click starts later. Instead: give the action a moment to
        start requests, then wait until every request it started has finished.
        """
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT_MS)
            deadline = time.monotonic() + SETTLE_TIMEOUT_MS / 1000
            # Pages often fetch their data after loading, so wait until nothing is pending AND no
            # new request has started for QUIET_S (apps that render after a fetch need this).
            while time.monotonic() < deadline:
                self.page.wait_for_timeout(50)  # also lets Playwright deliver pending events
                busy = any(v.endswith("pending") for v in self._action_requests.values())
                if not busy and time.monotonic() - self._last_request_at >= QUIET_S:
                    break
            # Some apps chain fetches (session, then data) with gaps longer than QUIET_S, and render
            # after the last one. Also wait until the visible page stops changing.
            stable_until = min(deadline, time.monotonic() + DOM_STABLE_MAX_S)
            previous = self.fingerprint()
            while time.monotonic() < stable_until:
                self.page.wait_for_timeout(250)
                current = self.fingerprint()
                if current == previous:
                    break
                previous = current
        except PlaywrightError:
            pass  # page closed or crashed mid-action; the outcome reports what we saw

    def _after(self) -> dict:
        try:
            return self.page.evaluate(_AFTER_JS)
        except PlaywrightError:
            return {"messages": [], "crashText": None, "textLength": 0}

    def _perform(self, fn, element_id: int | None = None) -> ActionOutcome:
        self._pace()
        started = time.monotonic()
        before_url, before_fp = self.page.url, self.fingerprint()
        self._action_requests = {}
        self._last_request_at = time.monotonic()  # give the action time to start requests
        error = None
        try:
            fn()
        except PlaywrightTimeout as e:
            error = "timed out: " + str(e).splitlines()[0][:160]
        except PlaywrightError as e:
            error = str(e).splitlines()[0][:200]
        self._settle()
        after = self._after()
        outcome = ActionOutcome(
            ok=error is None,
            error=error,
            url_before=before_url,
            url_after=self.page.url,
            dom_changed=self.fingerprint() != before_fp,
            requests=list(self._action_requests.values()),
            messages_after=after["messages"],
            crash_text=after["crashText"],
            text_length=after.get("textLength", 0),
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        if element_id is not None and outcome.ok and not outcome.navigated and not outcome.requests:
            try:
                outcome.validation_blocked = self._locator(element_id).evaluate(_VALIDATION_JS, timeout=1_000)
            except PlaywrightError:
                pass
        return outcome

    def _locator(self, element_id: int):
        return self.page.locator(selector_for(element_id)).first

    def resolve(self, url_or_path: str) -> str:
        url = urljoin(self.base_url, url_or_path)
        if not self._same_origin(url):
            raise ValueError(f"{url} is outside {self.origin}")
        return url

    @trace_tool(name="navigate")
    def navigate(self, url_or_path: str) -> ActionOutcome:
        try:
            url = self.resolve(url_or_path)
        except ValueError as e:
            return ActionOutcome(ok=False, error=str(e), url_before=self.page.url, url_after=self.page.url)
        return self._perform(lambda: self.page.goto(url, wait_until="domcontentloaded"))

    @trace_tool(name="click")
    def click(self, element_id: int, target: str | None = None) -> ActionOutcome:
        # `target` (page + element label) is only for traces: element ids are renumbered on every page,
        # so click(9) on two pages is not the same action, but click('/cart "Checkout"') twice is.
        return self._perform(lambda: self._locator(element_id).click(), element_id)

    @trace_tool(name="type")
    def type_text(self, element_id: int, text: str, target: str | None = None) -> ActionOutcome:
        return self._perform(lambda: self._locator(element_id).fill(text))

    @trace_tool(name="select")
    def select(self, element_id: int, option: str, target: str | None = None) -> ActionOutcome:
        return self._perform(lambda: self._locator(element_id).select_option(label=option))

    @trace_tool(name="press")
    def press(self, key: str, element_id: int | None = None, target: str | None = None) -> ActionOutcome:
        if element_id is not None:
            return self._perform(lambda: self._locator(element_id).press(key), element_id if key == "Enter" else None)
        return self._perform(lambda: self.page.keyboard.press(key))

    @trace_tool(name="scroll")
    def scroll(self, direction: str = "down") -> ActionOutcome:
        dy = -600 if direction == "up" else 600
        return self._perform(lambda: self.page.mouse.wheel(0, dy))

    @trace_tool(name="back")
    def back(self) -> ActionOutcome:
        return self._perform(lambda: self.page.go_back(wait_until="domcontentloaded"))
