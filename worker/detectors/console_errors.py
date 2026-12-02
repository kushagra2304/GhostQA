"""Detector 1: JavaScript errors (uncaught exceptions and console.error)."""

from __future__ import annotations

import re

from worker.detectors.base import Detector, StepContext, normalize_message, path_of
from worker.findings import Finding

# Browser noise that other detectors already cover (a failed request also logs this line).
IGNORE = re.compile(r"Failed to load resource|net::ERR_|favicon\.ico|Download the React DevTools", re.I)


class ConsoleErrors(Detector):
    name = "console_error"

    def on_step(self, ctx: StepContext) -> list[Finding]:
        findings = []
        for e in ctx.events:
            if e.kind not in ("console_error", "page_error") or IGNORE.search(e.message):
                continue
            uncaught = e.kind == "page_error"
            findings.append(
                Finding(
                    detector=self.name,
                    severity="medium" if uncaught else "low",
                    title=("Uncaught JavaScript error" if uncaught else "Error logged to the console")
                    + f" on {path_of(e.url)}",
                    description=f"The page reported: {e.message[:300]}",
                    page=path_of(e.url),
                    url=e.url,
                    message=normalize_message(e.message),
                )
            )
        return findings
