"""Detector 5: buttons that do nothing.

A click counts as dead when it caused no navigation, no change on the page and no
request, the button was enabled, and the browser did not simply block the form
because a field was invalid (that is correct behaviour, not a dead button).
"""

from __future__ import annotations

from worker.detectors.base import Detector, StepContext, path_of
from worker.findings import Finding

BUTTON_ROLES = {"button", "menuitem", "tab", "switch", "checkbox", "option"}


class DeadButtons(Detector):
    name = "dead_button"

    def on_step(self, ctx: StepContext) -> list[Finding]:
        el, out = ctx.element, ctx.outcome
        if ctx.action.action != "click" or el is None or el.role not in BUTTON_ROLES or el.disabled:
            return []
        if not out.no_effect or out.validation_blocked:
            return []
        page = path_of(ctx.before.url)
        name = el.name or "(unlabelled button)"
        return [
            Finding(
                detector=self.name,
                severity="medium",
                title=f'Button "{name}" does nothing on {page}',
                description=f'Clicking "{name}" caused no navigation, no change on the page and no network '
                "request, so the user gets no response at all.",
                page=page,
                url=ctx.before.url,
                element=name,
            )
        ]
