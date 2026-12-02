"""A no-LLM explorer: breadth-first over same-site links, costs nothing.

Select it with model="crawler". It cannot fill forms or log in, so it finds far
fewer bugs than the LLM agent, but it is useful as a free baseline and to
exercise the platform (queue, workers, live events) without spending API quota.
It reads the same element list the LLM gets, from the prompt.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from worker.agent.actions import Action
from worker.agent.llm import Decision

LINK = re.compile(r'^\[(\d+)\] link "(.*?)".*?-> (/\S*)', re.M)
URL = re.compile(r"^CURRENT URL: (\S+)", re.M)
SKIP = re.compile(r"log-?out|sign-?out|delete|remove|destroy|unsubscribe|cancel", re.I)


class CrawlDecider:
    model = "crawler"

    def __init__(self, max_pages: int = 40):
        self.max_pages = max_pages
        self.visited: set[str] = set()
        self.frontier: list[str] = []

    def decide(self, system: str, user: str, screenshot: bytes | None) -> Decision:
        here = URL.search(user)
        if here:
            p = urlparse(here.group(1))
            self.visited.add(((p.path or "/") + (f"?{p.query}" if p.query else "")).rstrip("/") or "/")
        links = [(int(i), name, href.split("#")[0]) for i, name, href in LINK.findall(user)]
        for _, _, href in links:
            key = href.rstrip("/") or "/"
            if key not in self.visited and href not in self.frontier and not SKIP.search(href):
                self.frontier.append(href)
        if len(self.visited) >= self.max_pages:
            return self._decision(Action(action="done", reason="crawler: page limit reached"))
        while self.frontier:
            href = self.frontier.pop(0)
            if (href.rstrip("/") or "/") in self.visited:
                continue
            on_page = next((i for i, _, h in links if h == href), None)
            if on_page is not None:
                return self._decision(
                    Action(action="click", element_id=on_page, reason=f"crawler: open {href}", flow="browse")
                )
            return self._decision(Action(action="navigate", url=href, reason=f"crawler: open {href}", flow="browse"))
        return self._decision(Action(action="done", reason="crawler: no unvisited links left"))

    def _decision(self, action: Action) -> Decision:
        return Decision(action, 0.0, 0, 0, 1, self.model)
