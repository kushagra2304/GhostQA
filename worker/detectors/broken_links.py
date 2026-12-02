"""Detector 3: links that lead to an error page.

Two sources: every same-site link on each newly visited page is checked once
(GET with the session's cookies, paced, never links that look destructive), and
any page navigation the app itself made that came back 4xx/5xx.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from worker.browser.session import Observation
from worker.detectors.base import Detector, StepContext, path_of
from worker.findings import Finding

DESTRUCTIVE = re.compile(r"log-?out|sign-?out|delete|remove|destroy|unsubscribe|cancel", re.I)
MAX_CHECKS = 120


class BrokenLinks(Detector):
    name = "broken_link"

    def __init__(self, check_link: Callable[[str], int | None], max_checks: int = MAX_CHECKS):
        self.check_link = check_link
        self.max_checks = max_checks
        self.checked: dict[str, int | None] = {}

    def on_page(self, index: int, obs: Observation, first_visit: bool) -> list[Finding]:
        findings = []
        for el in obs.elements:
            href = el.href
            if el.role != "link" or not href or not href.startswith("/") or href.startswith("//"):
                continue
            href = href.split("#")[0] or "/"
            if href in self.checked or DESTRUCTIVE.search(href) or len(self.checked) >= self.max_checks:
                continue
            status = self.checked[href] = self.check_link(href)
            if status is not None and status >= 400:
                findings.append(self._finding(href, status, obs.url, el.name))
        return findings

    def on_step(self, ctx: StepContext) -> list[Finding]:
        findings = []
        for e in ctx.events:
            if e.kind != "http_error" or (e.status or 0) < 400 or not e.request:
                continue
            method, _, path = e.request.partition(" ")
            is_page = e.resource_type == "document" or "_rsc=" in path
            if method != "GET" or not is_page:
                continue
            href = path.split("?")[0]
            if href in self.checked and self.checked[href] is not None and self.checked[href] < 400:
                continue
            self.checked[href] = e.status
            findings.append(self._finding(href, e.status, e.url, None))
        return findings

    def _finding(self, href: str, status: int, page_url: str, text: str | None) -> Finding:
        label = f'"{text}" ' if text else ""
        return Finding(
            detector=self.name,
            severity="medium" if status == 404 else "high",
            title=f"Broken link {label}-> {href} ({status})",
            description=f"The link {label}on {path_of(page_url)} points to {href}, which returns HTTP {status}.",
            page=path_of(page_url),
            url=page_url,
            href=href,
            status=status,
            element=text,
        )
