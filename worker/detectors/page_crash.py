"""Detector 6: pages that crash (error screen, blank page) or hang (never finish loading)."""

from __future__ import annotations

from urllib.parse import urlparse

from worker.browser.session import SETTLE_TIMEOUT_MS
from worker.detectors.base import Detector, StepContext, path_of
from worker.findings import Finding

EMPTY_PAGE_CHARS = 150  # an app page with less visible text than this, after an exception, is broken


class PageCrash(Detector):
    name = "page_crash"

    def on_step(self, ctx: StepContext) -> list[Finding]:
        out = ctx.outcome
        url = out.url_after or ctx.before.url
        findings = []
        errors = [e.message for e in ctx.events if e.kind == "page_error"]
        # An error screen we recognise, or an uncaught exception that left the page nearly empty.
        crashed = out.crash_text or (errors and out.text_length < EMPTY_PAGE_CHARS)
        if crashed:
            detail = f" The page threw: {errors[0][:200]}" if errors else ""
            shown = (out.crash_text or "almost nothing")[:120]
            findings.append(
                Finding(
                    detector=self.name,
                    severity="critical",
                    title=f"Page crashed: {path_of(url)}",
                    description=f'After the last action the page showed "{shown}".{detail}',
                    page=path_of(url),
                    url=url,
                    message=errors[0][:300] if errors else out.crash_text,
                )
            )
        hung = self._hung_page(ctx)
        if hung:
            findings.append(
                Finding(
                    detector=self.name,
                    severity="high",
                    title=f"Page never finished loading: {hung}",
                    description=f"Opening {hung} did not finish within {SETTLE_TIMEOUT_MS // 1000} seconds; "
                    "the user is left waiting on a loading screen.",
                    page=hung,
                    url=url,
                    message="hang",
                )
            )
        return findings

    @staticmethod
    def _hung_page(ctx: StepContext) -> str | None:
        out = ctx.outcome
        # A page load (document or framework navigation request) still running after we stopped waiting.
        for r in out.pending:
            method, _, rest = r.partition(" ")
            path = rest.split(" -> ")[0]
            if method == "GET" and not path.startswith("/api/") and ("_rsc=" in path or "?" not in path):
                return path.split("?")[0]
        # Or the browser's own navigation timed out.
        if not out.ok and (out.error or "").startswith("timed out") and ctx.action.action in ("navigate", "click"):
            if ctx.action.action == "navigate" and ctx.action.url:
                return urlparse(ctx.action.url).path or "/"
            if ctx.element and ctx.element.href:
                return ctx.element.href.split("?")[0]
        return None
