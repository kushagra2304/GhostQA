"""Detector 4: images that fail to load (naturalWidth == 0, or an image request that errored)."""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urlparse

from worker.browser.session import Observation
from worker.detectors.base import Detector, StepContext, path_of
from worker.findings import Finding


def _src_path(src: str) -> str:
    p = urlparse(src)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


class BrokenImages(Detector):
    name = "broken_image"

    def __init__(self, scan: Callable[[], list[dict]]):
        self.scan = scan

    def on_page(self, index: int, obs: Observation, first_visit: bool) -> list[Finding]:
        return [self._finding(_src_path(img["src"]), img.get("alt", ""), obs.url) for img in self.scan()]

    def on_step(self, ctx: StepContext) -> list[Finding]:
        return [
            self._finding((e.request or "").partition(" ")[2], "", e.url)
            for e in ctx.events
            if e.kind == "http_error" and e.resource_type == "image"
        ]

    def _finding(self, src: str, alt: str, page_url: str) -> Finding:
        what = f'"{alt}"' if alt else src
        return Finding(
            detector=self.name,
            severity="medium",
            title=f"Broken image {what} on {path_of(page_url)}",
            description=f"The image {src} on {path_of(page_url)} does not load; users see an empty box.",
            page=path_of(page_url),
            url=page_url,
            src=src,
            element=alt or None,
        )
