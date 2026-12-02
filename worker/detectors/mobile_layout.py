"""Detector 8: pages that break at phone width (375px): sideways scrolling, content off screen.

Each page is re-rendered once, the first time the agent reaches it, in a separate
phone-sized tab that shares the session's cookies (so a checkout page still has its
cart). The agent's own tab is not touched.
"""

from __future__ import annotations

from collections.abc import Callable

from worker.browser.session import Observation
from worker.detectors.base import Detector, path_of, template
from worker.findings import Finding

MAX_PAGES = 30


class MobileLayout(Detector):
    name = "mobile_layout"

    def __init__(self, render: Callable[[str], tuple[dict, bytes]], max_pages: int = MAX_PAGES):
        self.render = render
        self.max_pages = max_pages
        self.checked: set[str] = set()
        self.last_screenshot: bytes = b""

    def on_page(self, index: int, obs: Observation, first_visit: bool) -> list[Finding]:
        key = template(path_of(obs.url))
        if key in self.checked or len(self.checked) >= self.max_pages or not obs.elements:
            return []
        self.checked.add(key)
        report, shot = self.render(obs.url)
        if not report.get("scrolls"):
            return []
        self.last_screenshot = shot
        offenders = report.get("offenders") or []
        main = offenders[0] if offenders else {}
        what = f"{main.get('selector')} ({main.get('width')}px wide)" if main else "some content"
        return [
            Finding(
                detector=self.name,
                severity="medium",
                title=f"Layout breaks on phones: {path_of(obs.url)}",
                description=f"At 375px width the page scrolls sideways; {what} does not fit the screen.",
                page=path_of(obs.url),
                url=obs.url,
                selector=main.get("selector"),
                message="; ".join(f"{o['selector']} {o['width']}px" for o in offenders),
            )
        ]
