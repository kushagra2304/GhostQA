"""What every detector gets to look at, and small shared helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from worker.agent.actions import Action
from worker.browser.elements import Element
from worker.browser.session import ActionOutcome, Observation, PageEvent
from worker.findings import Finding

_NUMBER_SEGMENT = re.compile(r"/\d+(?=/|$)")
_UUID_SEGMENT = re.compile(r"/[0-9a-f]{8,}(?:-[0-9a-f]{4,})*(?=/|$)", re.I)


def path_of(url: str) -> str:
    p = urlparse(url)
    return p.path or "/"


def template(path: str) -> str:
    """/orders/1004 -> /orders/*  (ids in paths don't make a different bug)."""
    path = _UUID_SEGMENT.sub("/*", path)
    return _NUMBER_SEGMENT.sub("/*", path)


def normalize_message(text: str) -> str:
    """Strip URLs, numbers and positions so repeats of one error compare equal."""
    text = re.sub(r"https?://\S+", "<url>", text)
    text = re.sub(r"\d+", "#", text)
    return text.strip()[:200]


@dataclass
class StepContext:
    """One agent step, after it ran."""

    index: int
    before: Observation  # what the page looked like when the agent chose the action
    action: Action
    element: Element | None  # the element acted on, if any
    outcome: ActionOutcome
    events: list[PageEvent]
    typed: list[TypedValue] = field(default_factory=list)  # values typed on this page since arriving


@dataclass
class TypedValue:
    field: str  # label of the field
    field_type: str | None  # input type, e.g. email/number
    value: str
    step: int

    @property
    def kind(self) -> str | None:
        """What the field expects: its input type, or a guess from its label when the type is plain text."""
        if self.field_type in ("email", "number", "tel", "url"):
            return self.field_type
        name = self.field.lower()
        if "mail" in name:
            return "email"
        if re.search(r"quantity|qty|amount|how many|\bage\b", name):
            return "number"
        return self.field_type

    @property
    def invalid(self) -> bool:
        """Clearly invalid input (used to test that forms reject it)."""
        v = self.value.strip()
        if self.kind == "email":
            return bool(v) and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", v)
        if self.kind == "number":
            try:
                return float(v) < 0
            except ValueError:
                return True
        return False


class Detector:
    """Base class. Event and step detectors implement on_step; page probes implement on_page."""

    name: str = ""

    def on_step(self, ctx: StepContext) -> list[Finding]:
        return []

    def on_page(self, index: int, obs: Observation, first_visit: bool) -> list[Finding]:
        return []
