"""A scripted tour of BugShop that triggers every planted bug, with no LLM.

It answers "if exploration were perfect, would the detectors catch all 20 bugs,
and stay silent on the clean app?" That isolates detector quality from agent
quality: the live agent's recall can only be as good as this.

The tour names elements by role and visible text; TourDecider looks up their
current numbers in the element list of each prompt, the same list the LLM sees.
"""

from __future__ import annotations

import re
import uuid

from worker.agent.actions import Action
from worker.agent.llm import Decision

TAG = uuid.uuid4().hex[:6]
EMAIL = f"ghostqa+tour{TAG}@example.com"
PASSWORD = f"Ghostqa-{TAG}!"

# (action, role, name prefix, text/url)
TOUR: list[tuple[str, str | None, str | None, str | None]] = [
    # Home: console error, broken banner, broken links (probes); newsletter rejects a valid email.
    ("type", "textbox", "Get our newsletter", f"ghostqa+news{TAG}@example.com"),
    ("click", "button", "Subscribe", None),
    # Sign up with an invalid email first (must be refused), then for real.
    ("navigate", None, None, "/signup"),
    ("type", "textbox", "Full name", "GhostQA Test User"),
    ("type", "textbox", "Email", f"abc{TAG}"),
    ("type", "textbox", "Password", PASSWORD),
    ("click", "button", "Sign up", None),
    ("navigate", None, None, "/signup"),
    ("type", "textbox", "Full name", "GhostQA Test User"),
    ("type", "textbox", "Email", EMAIL),
    ("type", "textbox", "Password", PASSWORD),
    ("click", "button", "Sign up", None),
    # Product pages: console error, reviews 500, size guide link, wishlist, broken image.
    ("navigate", None, None, "/products/3"),
    ("click", "button", "♡ Add to wishlist", None),
    ("click", "button", "Add to cart", None),
    ("navigate", None, None, "/products/2"),
    ("navigate", None, None, "/products"),
    # Cart: recommendations 404, negative quantity.
    ("navigate", None, None, "/cart"),
    ("type", "spinbutton|textbox", "Quantity for Merino Wool Sweater", "-3"),
    ("press", "spinbutton|textbox", "Quantity for Merino Wool Sweater", "Tab"),
    ("type", "spinbutton|textbox", "Quantity for Merino Wool Sweater", "1"),
    ("press", "spinbutton|textbox", "Quantity for Merino Wool Sweater", "Tab"),
    # Checkout: phone layout (probe), dead coupon button, then place the order -> order page crash.
    ("navigate", None, None, "/checkout"),
    ("type", "textbox", "Coupon code", "SAVE10"),
    ("click", "button", "Apply", None),
    ("type", "textbox", "Full name", "GhostQA Test User"),
    ("type", "textbox", "Street address", "1 Test Street"),
    ("type", "textbox", "City", "Testville"),
    ("type", "textbox", "Postal code", "12345"),
    ("click", "button", "Place order", None),
    # Profile save 500, slow search, help page hang.
    ("navigate", None, None, "/profile"),
    ("click", "button", "Save changes", None),
    ("navigate", None, None, "/search?q=bag"),
    ("navigate", None, None, "/help"),
]

LINE = re.compile(r'^\[(\d+)\] (\S+) "(.*?)"', re.M)


class TourDecider:
    model = "scripted-tour"

    def __init__(self, tour=TOUR):
        # Fresh test data for every tour: with --repeat, a second run against the same BugShop
        # must not sign up with an email that already exists (409).
        fresh = uuid.uuid4().hex[:6]
        self.steps = [(k, r, n, t.replace(TAG, fresh) if isinstance(t, str) else t) for k, r, n, t in tour]

    def decide(self, system: str, user: str, screenshot: bytes | None) -> Decision:
        if not self.steps:
            return Decision(Action(action="done", reason="tour finished"), 0.0, 0, 0, 1, self.model)
        kind, role, name, text = self.steps.pop(0)
        if kind == "navigate":
            action = Action(action="navigate", url=text, reason="tour")
        else:
            element_id = self._find(user, role, name)
            action = Action(action=kind, element_id=element_id, text=text, reason=f"tour: {name}")
        return Decision(action, 0.0, 0, 0, 1, self.model)

    @staticmethod
    def _find(prompt: str, role: str | None, name: str | None) -> int:
        roles = set((role or "").split("|"))
        for m in LINE.finditer(prompt):
            if (not role or m.group(2) in roles) and m.group(3).startswith(name or ""):
                return int(m.group(1))
        return 9999  # not on this screen: the action fails harmlessly and the tour moves on
