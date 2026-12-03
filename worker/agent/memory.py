"""What the agent remembers between steps, kept short so the prompt stays small.

A *state* is "this page, showing this", identified by a hash of the URL and
what is on screen (headings, messages, the list of controls), but NOT what is
typed into inputs. So typing does not count as reaching a new state, and the
same page with a new error message does.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from urllib.parse import urlparse

from worker.agent.actions import Action
from worker.browser.session import Observation


def page_key(url: str) -> str:
    """Path + query, which is how we count 'pages visited'."""
    p = urlparse(url)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


def state_key(obs: Observation) -> str:
    controls = "|".join(f"{e.role}:{e.name}" for e in obs.elements)
    screen = "|".join(obs.summary.headings + obs.summary.messages)
    raw = f"{page_key(obs.url)}\n{screen}\n{controls}"
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


@dataclass
class StepNote:
    index: int
    page: str
    action: str
    outcome: str

    def line(self) -> str:
        return f"{self.index}. on {self.page}: {self.action} -> {self.outcome}"


@dataclass
class Memory:
    max_repeats: int = 2
    recent_size: int = 12

    states: set[str] = field(default_factory=set)
    pages: Counter = field(default_factory=Counter)
    tried: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    flows_done: list[str] = field(default_factory=list)
    flows_tried: Counter = field(default_factory=Counter)
    recent: deque = field(default_factory=deque)
    steps_since_new_state: int = 0
    repeats_blocked: int = 0

    def visit(self, obs: Observation) -> str:
        """Record the state we are in now. Returns its key."""
        key = state_key(obs)
        if key in self.states:
            self.steps_since_new_state += 1
        else:
            self.states.add(key)
            self.steps_since_new_state = 0
        self.pages[page_key(obs.url)] += 1
        return key

    def times_tried(self, state: str, action: Action) -> int:
        return self.tried[state][action.signature()]

    def allows(self, state: str, action: Action) -> bool:
        """Loop protection: the same action on the same state at most `max_repeats` times."""
        if action.action == "done":
            return True
        return self.times_tried(state, action) < self.max_repeats

    def record(self, index: int, state: str, obs: Observation, action: Action, outcome: str) -> None:
        self.tried[state][action.signature()] += 1
        self.flows_tried[action.flow] += 1
        if action.flow_completed and action.flow not in self.flows_done and action.flow != "other":
            self.flows_done.append(action.flow)
        self.recent.append(StepNote(index, page_key(obs.url), action.short(), outcome))
        while len(self.recent) > self.recent_size:
            self.recent.popleft()

    def exhausted_here(self, state: str) -> list[str]:
        return [sig for sig, n in self.tried[state].items() if n >= self.max_repeats]

    def summary(self, state: str, recent: int | None = None, max_pages: int | None = None) -> str:
        pages = sorted(self.pages)
        if max_pages is not None and len(pages) > max_pages:
            pages = pages[:max_pages] + [f"... and {len(self.pages) - max_pages} more"]
        lines = [
            f"Pages visited ({len(self.pages)}): " + ", ".join(pages),
            f"Distinct screens seen: {len(self.states)}",
            "Flows completed: " + (", ".join(self.flows_done) or "none yet"),
        ]
        tried = [f"{flow} ({n} steps)" for flow, n in self.flows_tried.most_common() if flow != "other"]
        if tried:
            lines.append("Steps spent per flow so far: " + ", ".join(tried) + ". Prefer flows with few or no steps.")
        tried_here = self.tried.get(state)
        if tried_here:
            lines.append("Already tried on this screen: " + "; ".join(f"{s} (x{n})" for s, n in tried_here.items()))
        shown = list(self.recent)[-recent:] if recent is not None else list(self.recent)
        if shown and recent != 0:
            lines.append("Recent steps:")
            lines += [f"  {n.line()}" for n in shown]
        if self.steps_since_new_state >= 5:
            lines.append(
                f"WARNING: {self.steps_since_new_state} steps without reaching a new screen. "
                "Try a different part of the app."
            )
        return "\n".join(lines)
