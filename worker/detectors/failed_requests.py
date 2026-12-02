"""Detector 2: API requests that fail (5xx, 404, network errors).

Not every 4xx is a bug: a 401 for a wrong password or a 409 for an email that is
already taken is the app correctly refusing bad input. Those are left to the form
detector. Page navigations (documents) are left to the broken-link detector.
"""

from __future__ import annotations

from worker.detectors.base import Detector, StepContext, path_of
from worker.findings import Finding

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
EXPECTED_4XX = {401, 403, 409, 422, 429}


def is_bug_status(method: str, status: int) -> bool:
    if status >= 500:
        return True
    if status in (404, 405, 410):
        return True
    if status in EXPECTED_4XX:
        return False
    # Other 4xx (mostly 400): a bug for a plain GET, validation feedback for a submit.
    return method not in MUTATING


def is_api_request(resource_type: str | None, request: str | None) -> bool:
    return resource_type in ("fetch", "xhr") and "_rsc=" not in (request or "")


class FailedRequests(Detector):
    name = "failed_request"

    def on_step(self, ctx: StepContext) -> list[Finding]:
        findings = []
        for e in ctx.events:
            if e.kind not in ("http_error", "request_failed") or e.prefetch:
                continue
            if not is_api_request(e.resource_type, e.request):
                continue
            method, _, path = (e.request or "GET /").partition(" ")
            if e.kind == "request_failed":
                if "ERR_ABORTED" in e.message:  # cancelled because the page navigated away
                    continue
                title, severity, status = f"Request failed: {method} {path.split('?')[0]}", "medium", None
            else:
                if not is_bug_status(method, e.status or 0):
                    continue
                status = e.status
                severity = "high" if status >= 500 else "medium"
                title = f"{method} {path.split('?')[0]} returned {status}"
            findings.append(
                Finding(
                    detector=self.name,
                    severity=severity,
                    title=title,
                    description=f"While on {path_of(e.url)}, the app called {e.request} and got "
                    + (f"HTTP {status}." if status else f"a network error ({e.message[-80:]})."),
                    page=path_of(e.url),
                    url=e.url,
                    request=f"{method} {path.split('?')[0]}",
                    status=status,
                    message=e.message,
                )
            )
        return findings
