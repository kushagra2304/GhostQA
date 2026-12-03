"""Prompts for the explorer. The system prompt is fixed for the whole run (so
providers can cache it); everything that changes goes in the user message."""

from __future__ import annotations

from dataclasses import dataclass

from worker.agent.config import AgentConfig
from worker.agent.memory import Memory
from worker.browser.elements import Element
from worker.browser.session import Observation

SYSTEM_PROMPT = """\
You are GhostQA, a careful QA tester exploring a web application in a real browser, like a new user would.
Your job in this phase is EXPLORATION: reach as many different screens and complete as many real user flows as you
can, so that bugs have a chance to show up. You do not need to report bugs yourself; other tools watch the browser.

Flows to try, in a sensible order when the app has them:
  sign up -> log in (log out first if needed) -> browse and open items -> search -> add something to the cart ->
  open the cart -> go to checkout and fill the form -> view profile / edit it -> order history -> help pages.

Each step you get: the goal, test data to use, your memory, the current URL, a summary of the page, a numbered list
of the interactive elements on the page, and a screenshot. Reply with exactly ONE action as JSON:
  click    {element_id}                 click a link, button, checkbox...
  type     {element_id, text}           replace the contents of a text field
  select   {element_id, text}           choose an option (by its label) in a dropdown
  press    {text, element_id?}          press a key, e.g. "Enter" to submit a search box
  scroll   {text: "down" | "up"}        see more of a long page
  navigate {url}                        go to a path on THIS site, e.g. "/products" (only when no link gets you there)
  back                                  browser back button
  done                                  you have covered everything you reasonably can
Always fill `reason` (one sentence, what you are testing), `flow` and `flow_completed`.

Rules:
- Use element numbers from the CURRENT list only. They change every step.
- Use the provided test data for every form. Never invent real-looking personal data.
- Fill every field of a form before pressing its submit button.
- Never repeat an action that already had no effect on the same screen; try something else.
- If something fails, note it in `reason` and move on to another flow; do not keep retrying.
- Do each flow ONCE. Sign up only once; after that, log out and LOG IN with the same email and password.
  Once a flow worked (e.g. an order was placed), set flow_completed=true and move on to a flow not done yet.
- There is no "wait" action: pages have finished loading when you see them. `press` is only for real keys.
- Validation testing (flow "validation"): ONCE per form, also try one clearly invalid value and submit, to see
  whether the app rejects it. Examples: an email without "@" such as `abc` (try it on sign up BEFORE creating your
  real account), a negative quantity such as `-3` in a cart (then press Tab), an empty required field. Also press
  every button you have not tried yet (e.g. "Apply", "Save", wishlist/favourite buttons) at least once.
- Stay on this website. Never enter real payment details. Never delete data or accounts.
- Set flow_completed=true only when the screen clearly confirms success (e.g. "Thank you, your order", your name in
  the header after logging in).
"""


@dataclass(frozen=True)
class FakeData:
    """Clearly fake data for forms (plan Part 2.4)."""

    name: str
    email: str
    password: str
    address: str = "1 Test Street"
    city: str = "Testville"
    postal_code: str = "12345"
    phone: str = "+1 555 0199"
    search_term: str = "bag"

    def describe(self) -> str:
        return (
            f"name: {self.name} | email: {self.email} | password: {self.password} | "
            f"address: {self.address}, {self.city} {self.postal_code} | phone: {self.phone} | "
            f"something to search for: {self.search_term}\n"
            "If you need an account, sign up with this email and password, then use the same ones to log in."
        )


def user_message(
    *,
    goal: str,
    data: FakeData,
    memory: Memory,
    state: str,
    obs: Observation,
    step: int,
    max_steps: int,
    last_outcome: str | None,
    feedback: str | None = None,
    config: AgentConfig | None = None,
) -> str:
    config = config or AgentConfig()
    s = obs.summary
    parts = [
        f"GOAL: {goal}",
        f"TEST DATA: {data.describe()}",
        f"STEP {step} of at most {max_steps}",
        "",
        "MEMORY:",
        memory.summary(state, recent=config.recent_steps, max_pages=config.max_pages_listed),
        "",
    ]
    if last_outcome:
        parts.append(f"RESULT OF YOUR LAST ACTION: {last_outcome}")
    parts += [
        f"CURRENT URL: {obs.url}",
        f"PAGE TITLE: {s.title}",
        "HEADINGS: " + (" | ".join(s.headings) or "(none)"),
    ]
    if s.messages:
        parts.append("MESSAGES ON SCREEN: " + " | ".join(s.messages))
    if config.visible_text_chars:
        parts.append("VISIBLE TEXT (start): " + s.text[: config.visible_text_chars])
    parts.append("")
    parts.append("INTERACTIVE ELEMENTS:")
    parts += [e.describe(config.compact_elements) for e in select_elements(obs.elements, config)] or ["(none found)"]
    if feedback:
        parts += ["", f"IMPORTANT: {feedback}"]
    return "\n".join(parts)


def select_elements(elements: list[Element], config: AgentConfig) -> list[Element]:
    """Up to config.max_elements, keeping page order; compact mode prefers what is on screen."""
    if len(elements) <= config.max_elements:
        return elements
    if config.compact_elements:
        keep = {e.id for e in sorted(elements, key=lambda e: not e.in_viewport)[: config.max_elements]}
        return [e for e in elements if e.id in keep]
    return elements[: config.max_elements]
