"""Turn what the browser saw into findings (plan Part 4.1, Phase 2).

Plain code finds the facts; the LLM is only asked one narrow question (was this
valid form input wrongly rejected?). The runner de-duplicates findings, attaches
evidence (screenshot at the moment, video position, step ids) and writes
reproduction steps from the step log.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from worker.agent.actions import Action
from worker.agent.memory import page_key
from worker.browser.elements import Element
from worker.browser.session import ActionOutcome, BrowserSession, Observation, PageEvent
from worker.detectors.base import Detector, StepContext, TypedValue, path_of, template
from worker.detectors.broken_images import BrokenImages
from worker.detectors.broken_links import BrokenLinks
from worker.detectors.console_errors import ConsoleErrors
from worker.detectors.dead_buttons import DeadButtons
from worker.detectors.failed_requests import FailedRequests
from worker.detectors.forms import FormJudge, FormProblems
from worker.detectors.mobile_layout import MobileLayout
from worker.detectors.page_crash import PageCrash
from worker.detectors.slow_pages import SlowPages
from worker.findings import FIX_HINTS, Finding
from worker.security import SecurityScanner

AUTH_REQUEST = re.compile(r"^POST \S*(log-?in|sign-?in|sign-?up|register|session|auth)\S* -> 2\d\d", re.I)
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


class DetectorRunner:
    def __init__(
        self,
        session: BrowserSession,
        run_dir: Path,
        *,
        judge: FormJudge | None = None,
        check_links: bool = True,
        check_mobile: bool = True,
        security: SecurityScanner | None = None,
    ):
        self.session = session
        self.security = security
        self.run_dir = run_dir
        self.mobile = MobileLayout(session.mobile_check) if check_mobile else None
        self.detectors: list[Detector] = [
            ConsoleErrors(),
            FailedRequests(),
            BrokenImages(session.broken_images),
            DeadButtons(),
            PageCrash(),
            FormProblems(judge),
            SlowPages(),
        ]
        if check_links:
            self.detectors.insert(2, BrokenLinks(session.check_link))
        if self.mobile:
            self.detectors.append(self.mobile)
        self.findings: dict[str, Finding] = {}
        self._probe_ids: set[str] = set()  # findings seen on arrival at a page, before that step's action
        self._typed: list[TypedValue] = []
        self._typed_page = ""
        self._states: set[str] = set()
        self._shot_cache: tuple[int, str | None] | None = None

    # --- feeding -------------------------------------------------------------------

    def on_observe(self, index: int, obs: Observation, state: str) -> list[Finding]:
        """Run page probes (links, images, phone layout) on each new screen."""
        if page_key(obs.url) != self._typed_page:
            self._typed, self._typed_page = [], page_key(obs.url)
        if state in self._states:
            return []
        self._states.add(state)
        if self.security:
            self.security.on_page(obs)
        new = []
        for d in self.detectors:
            for f in d.on_page(index, obs, first_visit=True):
                shot = self.mobile.last_screenshot if d is self.mobile else obs.screenshot
                added = self._add(f, index, shot)
                if added:
                    self._probe_ids.add(added.key())
                    new.append(added)
        return new

    def on_step(
        self,
        index: int,
        before: Observation,
        action: Action,
        element: Element | None,
        outcome: ActionOutcome,
        events: list[PageEvent],
    ) -> list[Finding]:
        if action.action == "type" and element is not None:
            self._typed = [t for t in self._typed if t.field != element.name]
            self._typed.append(TypedValue(element.name, element.type, action.text or "", index))
        ctx = StepContext(index, before, action, element, outcome, events, typed=list(self._typed))
        new = []
        for d in self.detectors:
            for f in d.on_step(ctx):
                added = self._add(f, index, None)
                if added:
                    new.append(added)
        submitted = outcome.navigated or any(re.match(r"^(POST|PUT|PATCH|DELETE) ", r) for r in outcome.requests)
        if submitted or outcome.messages_after and action.action in ("click", "press"):
            self._typed = []
        return new

    def _screenshot_now(self, index: int) -> str | None:
        if self._shot_cache and self._shot_cache[0] == index:
            return self._shot_cache[1]
        rel = self._save(f"evidence/step-{index:03d}-after.jpg", self.session.screenshot())
        self._shot_cache = (index, rel)
        return rel

    def _save(self, rel: str, data: bytes) -> str | None:
        if not data:
            return None
        path = self.run_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return rel

    def _add(self, f: Finding, index: int, shot: bytes | None) -> Finding | None:
        key = f.key()
        existing = self.findings.get(key)
        if existing:
            existing.occurrences += 1
            if index not in existing.evidence_steps and len(existing.evidence_steps) < 10:
                existing.evidence_steps.append(index)
            return None
        f.step = index
        f.evidence_steps = [index]
        f.video_offset_s = self.session.elapsed_s()
        f.fix_suggestion = f.fix_suggestion or FIX_HINTS.get(f.detector, "")
        if shot is not None:
            f.screenshot = self._save(f"evidence/{f.detector}-{len(self.findings) + 1:03d}.jpg", shot)
        else:
            f.screenshot = self._screenshot_now(index)
        self.findings[key] = f
        return f

    # --- finishing -----------------------------------------------------------------

    def finish(self, steps: list, base_url: str) -> list[Finding]:
        if self.security:
            last = steps[-1].index if steps else 0
            for f in self.security.findings():
                self._add(f, last, b"")  # evidence is the header/cookie/file text, not a screenshot
        findings = self._reconcile(list(self.findings.values()))
        findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.step))
        for i, f in enumerate(findings, start=1):
            f.id = f"F-{i:03d}"
            if f.category != "security":  # security checks write their own (e.g. curl -I ...)
                f.repro_steps = repro_steps(f, steps, base_url, before_action=f.key() in self._probe_ids)
        write_findings(self.run_dir, findings)
        return findings

    @staticmethod
    def _reconcile(findings: list[Finding]) -> list[Finding]:
        """Report each problem under the detector that explains it best."""
        crashed = {template(f.page) for f in findings if f.detector == "page_crash" and f.message != "hang"}
        hung = {template(f.page) for f in findings if f.detector == "page_crash" and f.message == "hang"}
        keep = []
        for f in findings:
            # The exception behind a crash is part of the crash finding.
            if f.detector == "console_error" and template(f.page) in crashed:
                continue
            # A page that hangs is one problem: drop the slow-request / slow-load echo of the same page.
            if f.detector == "slow_page":
                path = template(f.request.partition(" ")[2].split("?")[0]) if f.request else template(f.page)
                if path in hung:
                    continue
            keep.append(f)
        return keep


# --- reproduction steps ----------------------------------------------------------------


def _element_name(description: str | None) -> str:
    m = re.search(r'"(.*?)"', description or "")
    return m.group(1) if m else "the element"


def describe_step(step) -> str:
    a = step.action
    name = _element_name(step.element)
    match a["action"]:
        case "click":
            return f'Click "{name}"'
        case "type":
            return f'Type "{a.get("text") or ""}" into "{name}"'
        case "select":
            return f'Choose "{a.get("text")}" in "{name}"'
        case "press":
            return f"Press {a.get('text')}" + (f' in "{name}"' if step.element else "")
        case "navigate":
            return f"Go to {a.get('url')}"
        case "scroll":
            return f"Scroll {a.get('text') or 'down'}"
        case "back":
            return "Press the browser Back button"
    return a["action"]


def repro_steps(f: Finding, steps: list, base_url: str, *, before_action: bool) -> list[str]:
    by_index = {s.index: s for s in steps}
    target = by_index.get(f.step)
    if target is None:
        return [f"Open {base_url.rstrip('/')}{f.page}", f"Observe: {f.title}"]
    upto = [s for s in steps if s.index < f.step or (s.index == f.step and not before_action)]
    lines = [f"Open {base_url}"]
    if any(AUTH_REQUEST.match(r) for s in upto for r in s.requests):
        lines.append("Sign up or log in with a test account")
    # Actions on the page where the finding happened, back to when we arrived there.
    here = page_key(target.url)
    local = []
    for s in reversed(upto):
        if page_key(s.url) != here:
            break
        local.append(s)
    local.reverse()
    lines.append(f"Go to {path_of(target.url)}" + (f"?{target.url.split('?', 1)[1]}" if "?" in target.url else ""))
    lines += [describe_step(s) for s in local[-8:] if s.action["action"] != "done"]
    lines.append(f"Observe: {f.title}")
    return lines


# --- output ----------------------------------------------------------------------------


def write_findings(run_dir: Path, findings: list[Finding]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "findings.json").write_text(
        json.dumps([f.model_dump() for f in findings], indent=2, ensure_ascii=False), encoding="utf-8"
    )
    from worker.reporting.markdown import findings_markdown

    (run_dir / "findings.md").write_text(findings_markdown(findings), encoding="utf-8")


__all__ = ["DetectorRunner", "Finding", "describe_step", "repro_steps", "write_findings"]
