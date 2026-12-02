"""Detector 9: slow pages and slow requests (over 5 seconds)."""

from __future__ import annotations

from worker.browser.session import SLOW_REQUEST_MS
from worker.detectors.base import Detector, StepContext, path_of
from worker.findings import Finding


class SlowPages(Detector):
    name = "slow_page"

    def on_step(self, ctx: StepContext) -> list[Finding]:
        findings = []
        for e in ctx.events:
            if e.kind != "slow_request" or e.prefetch or not e.request:
                continue
            method, _, path = e.request.partition(" ")
            findings.append(
                Finding(
                    detector=self.name,
                    severity="medium",
                    title=f"Slow request: {method} {path.split('?')[0]} took {e.duration_ms / 1000:.1f}s",
                    description=f"On {path_of(e.url)}, {e.request} took {e.duration_ms:.0f} ms "
                    f"(threshold {SLOW_REQUEST_MS} ms). Users wait with no result.",
                    page=path_of(e.url),
                    url=e.url,
                    request=f"{method} {path.split('?')[0]}",
                    duration_ms=e.duration_ms,
                )
            )
        out = ctx.outcome
        if out.ok and out.navigated and out.duration_ms >= SLOW_REQUEST_MS and not findings:
            page = path_of(out.url_after)
            findings.append(
                Finding(
                    detector=self.name,
                    severity="medium",
                    title=f"Slow page load: {page} took {out.duration_ms / 1000:.1f}s",
                    description=f"Opening {page} took {out.duration_ms} ms (threshold {SLOW_REQUEST_MS} ms).",
                    page=page,
                    url=out.url_after,
                    duration_ms=out.duration_ms,
                )
            )
        return findings
