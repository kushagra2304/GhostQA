"""A Playwright browser session the agent drives one action at a time.

Besides acting, it records what the page did (console errors, failed requests,
blocked off-site navigations) so the detectors in Phase 2 can turn them into
findings, and it reports whether an action changed anything at all, which is how
we notice "the page didn't change".
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from worker.browser.elements import Element, PageSummary, extract_elements, selector_for, summarize_page
from worker.tracing import trace_tool

VIEWPORT = {"width": 1280, "height": 800}
ACTION_TIMEOUT_MS = 5_000
NAV_TIMEOUT_MS = 20_000
SETTLE_TIMEOUT_MS = 8_000  # longest we wait for an action's own requests
MIN_ACTION_INTERVAL_S = 0.5  # safety rule R4: human-like pace, at most ~2 actions per second


@dataclass
class PageEvent:
    """Something the page did that a detector may care about."""

    kind: str  # console_error | page_error | http_error | request_failed | blocked_navigation | popup_closed
    message: str
    url: str  # page URL when it happened
    status: int | None = None
    request: str | None = None  # "METHOD url" for network events
    duration_ms: float | None = None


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
    requests: list[str] = field(default_factory=list)  # same-origin requests the action caused

    @property
    def navigated(self) -> bool:
        return self.url_before != self.url_after

    @property
    def no_effect(self) -> bool:
        """The action ran but nothing happened: no navigation, no DOM change, no request."""
        return self.ok and not self.navigated and not self.dom_changed and not self.requests

    def describe(self) -> str:
        if not self.ok:
            return f"failed: {self.error}"
        if self.navigated:
            return f"navigated to {urlparse(self.url_after).path or '/'}"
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


class BrowserSession:
    """One browser, one tab, one origin."""

    def __init__(self, base_url: str, *, headless: bool = True, viewport: dict | None = None):
        parsed = urlparse(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"not an http(s) URL: {base_url}")
        self.base_url = base_url
        self.origin = f"{parsed.scheme}://{parsed.netloc}"
        self.headless = headless
        self.viewport = viewport or VIEWPORT
        self.events: list[PageEvent] = []
        self._action_requests: dict[object, str] = {}  # requests started by the current action -> label
        self._started: dict[object, float] = {}
        self._last_action = 0.0
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.page: Page | None = None

    # --- lifecycle --------------------------------------------------------------

    def __enter__(self) -> BrowserSession:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def start(self) -> None:
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.headless)
        self._context = self._browser.new_context(viewport=self.viewport)
        self._context.set_default_timeout(ACTION_TIMEOUT_MS)
        self._context.set_default_navigation_timeout(NAV_TIMEOUT_MS)
        self._context.route("**/*", self._guard_navigation)
        self.page = self._context.new_page()
        self._listen(self.page)
        # Registered after our own tab exists, so only extra tabs/popups are closed.
        self._context.on("page", self._on_new_page)

    def close(self) -> None:
        for closer in (self._context, self._browser):
            try:
                if closer:
                    closer.close()
            except PlaywrightError:
                pass
        if self._pw:
            self._pw.stop()

    # --- event capture ------------------------------------------------------------

    def _same_origin(self, url: str) -> bool:
        p = urlparse(url)
        return f"{p.scheme}://{p.netloc}" == self.origin

    def _guard_navigation(self, route, request) -> None:
        """Safety rule R5: never leave the target's origin."""
        if request.is_navigation_request() and not self._same_origin(request.url):
            self._record("blocked_navigation", f"blocked navigation to another site: {request.url}")
            route.fulfill(status=204, body="")  # 204 keeps the browser on the current page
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

    def _label(self, request) -> str:
        p = urlparse(request.url)
        return f"{request.method} {p.path or '/'}" + (f"?{p.query}" if p.query else "")

    def _on_request(self, request) -> None:
        self._started[request] = time.monotonic()
        if self._same_origin(request.url) and request.resource_type in ("fetch", "xhr", "document"):
            self._action_requests[request] = self._label(request) + " -> pending"

    def _elapsed(self, request) -> float | None:
        start = self._started.pop(request, None)
        return round((time.monotonic() - start) * 1000) if start is not None else None

    def _on_finished(self, request) -> None:
        ms = self._elapsed(request)
        try:
            response = request.response()
        except PlaywrightError:
            response = None
        if request in self._action_requests:
            status = response.status if response is not None else "?"
            self._action_requests[request] = f"{self._label(request)} -> {status}"
        if response is not None and response.status >= 400 and self._same_origin(request.url):
            self._record(
                "http_error",
                f"{request.method} {request.url} -> {response.status}",
                status=response.status,
                request=f"{request.method} {request.url}",
                duration_ms=ms,
            )
        elif ms is not None and ms >= 5000 and self._same_origin(request.url):
            self._record(
                "slow_request",
                f"{request.method} {request.url} took {ms} ms",
                request=f"{request.method} {request.url}",
                duration_ms=ms,
            )

    def _on_failed(self, request) -> None:
        ms = self._elapsed(request)
        failure = request.failure or "failed"
        if request in self._action_requests:
            self._action_requests[request] = f"{self._label(request)} -> failed"
        if "blockedbyclient" in failure.lower() or not self._same_origin(request.url):
            return  # our own off-site block, already recorded
        self._record(
            "request_failed",
            f"{request.method} {request.url}: {failure}",
            request=f"{request.method} {request.url}",
            duration_ms=ms,
        )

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
        try:
            shot = page.screenshot(type="jpeg", quality=55, timeout=10_000)
        except PlaywrightError:
            shot = b""
        return Observation(
            url=page.url, summary=summary, elements=elements, screenshot=shot, fingerprint=self.fingerprint()
        )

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
            self.page.wait_for_timeout(150)
            deadline = time.monotonic() + SETTLE_TIMEOUT_MS / 1000
            while time.monotonic() < deadline and any(v.endswith("pending") for v in self._action_requests.values()):
                self.page.wait_for_timeout(50)  # also lets Playwright deliver pending events
        except PlaywrightError:
            pass  # page closed or crashed mid-action; the outcome reports what we saw

    def _perform(self, fn) -> ActionOutcome:
        self._pace()
        before_url, before_fp = self.page.url, self.fingerprint()
        self._action_requests = {}
        error = None
        try:
            fn()
        except PlaywrightTimeout as e:
            error = "timed out: " + str(e).splitlines()[0][:160]
        except PlaywrightError as e:
            error = str(e).splitlines()[0][:200]
        self._settle()
        return ActionOutcome(
            ok=error is None,
            error=error,
            url_before=before_url,
            url_after=self.page.url,
            dom_changed=self.fingerprint() != before_fp,
            requests=list(self._action_requests.values()),
        )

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
    def click(self, element_id: int) -> ActionOutcome:
        return self._perform(lambda: self._locator(element_id).click())

    @trace_tool(name="type")
    def type_text(self, element_id: int, text: str) -> ActionOutcome:
        return self._perform(lambda: self._locator(element_id).fill(text))

    @trace_tool(name="select")
    def select(self, element_id: int, option: str) -> ActionOutcome:
        return self._perform(lambda: self._locator(element_id).select_option(label=option))

    @trace_tool(name="press")
    def press(self, key: str, element_id: int | None = None) -> ActionOutcome:
        if element_id is not None:
            return self._perform(lambda: self._locator(element_id).press(key))
        return self._perform(lambda: self.page.keyboard.press(key))

    @trace_tool(name="scroll")
    def scroll(self, direction: str = "down") -> ActionOutcome:
        dy = -600 if direction == "up" else 600
        return self._perform(lambda: self.page.mouse.wheel(0, dy))

    @trace_tool(name="back")
    def back(self) -> ActionOutcome:
        return self._perform(lambda: self.page.go_back(wait_until="domcontentloaded"))
