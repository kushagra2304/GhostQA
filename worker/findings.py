"""A finding: one problem GhostQA found, with the evidence to back it up (plan Part 2.3)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["low", "medium", "high", "critical"]

DETECTORS = (
    "console_error",
    "failed_request",
    "broken_link",
    "broken_image",
    "dead_button",
    "page_crash",
    "form_problem",
    "mobile_layout",
    "slow_page",
)

FIX_HINTS = {
    "console_error": "Open the browser console on this page, find the stack trace, and guard the failing code "
    "(check for undefined values, wrap risky parsing in try/catch).",
    "failed_request": "Check the server logs for this endpoint at the time of the request; fix the handler or "
    "the URL the frontend calls.",
    "broken_link": "Point the link at a page that exists, or add the missing page / a redirect.",
    "broken_image": "Fix the image path or upload the missing file; give images a fallback.",
    "dead_button": "Wire the button to its handler, or disable/hide it until it can do something; "
    "show feedback when it is pressed.",
    "page_crash": "Reproduce it with the steps to reproduce and check the console/server logs; add an error "
    "boundary or a timeout so users see a message instead of a blank or endless page.",
    "form_problem": "Validate input on both client and server, and make error messages match the real problem.",
    "mobile_layout": "Remove fixed widths on the element below (use max-width / responsive classes) so it fits "
    "a 375px screen.",
    "slow_page": "Profile the slow request: add an index, cache, or paginate, and show a loading state.",
}


class Finding(BaseModel):
    id: str = ""
    detector: str
    category: Literal["bug", "security"] = "bug"
    severity: Severity = "medium"
    title: str
    description: str
    page: str  # path where it happened, e.g. /products/3
    url: str = ""
    # Detector-specific facts (used for de-duplication and for scoring against the answer key)
    request: str | None = None  # "METHOD /path"
    status: int | None = None
    href: str | None = None
    src: str | None = None
    element: str | None = None  # button or field name
    selector: str | None = None
    message: str | None = None
    duration_ms: float | None = None
    # Evidence
    step: int = 0  # step where it was first seen
    evidence_steps: list[int] = Field(default_factory=list)
    occurrences: int = 1
    screenshot: str | None = None  # relative to the run directory
    video_offset_s: float | None = None
    repro_steps: list[str] = Field(default_factory=list)
    fix_suggestion: str = ""
    judged_by: str | None = None  # model that confirmed it, for LLM-judged findings
    # Security findings: why it matters, and the fix per stack (nextjs, express, django_fastapi, nginx)
    why: str = ""
    fixes: dict[str, str] = Field(default_factory=dict)

    def key(self) -> str:
        """Same key = same bug. Five console errors from one cause become one finding."""
        from worker.detectors.base import template

        parts = {
            "console_error": (template(self.page), (self.message or "")[:120]),
            "failed_request": (template_request(self.request), self.status),
            "broken_link": (self.href,),
            "broken_image": (self.src,),
            "dead_button": (template(self.page), self.element),
            "page_crash": (template(self.page),),
            "form_problem": (template(self.page), self.element, self.title),
            "mobile_layout": (template(self.page),),
            "slow_page": (template_request(self.request) or template(self.page),),
        }.get(self.detector, (self.element or template(self.page),))  # security: one per subject
        return self.detector + "|" + "|".join(str(p) for p in parts)


def template_request(request: str | None) -> str | None:
    if not request:
        return None
    from worker.detectors.base import template

    method, _, path = request.partition(" ")
    return f"{method} {template(path.split('?')[0])}"
