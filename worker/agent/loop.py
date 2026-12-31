"""The explorer loop: OBSERVE -> REMEMBER -> DECIDE -> ACT -> CHECK -> repeat (plan Part 2.4)."""

from __future__ import annotations

import time
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from worker.agent.actions import Action
from worker.agent.config import DEFAULT_CONFIG, AgentConfig, prepare_screenshot, preset
from worker.agent.llm import Decider, Decision, DecisionError
from worker.agent.memory import Memory, page_key
from worker.agent.prompts import SYSTEM_PROMPT, FakeData, user_message
from worker.agent.runlog import RunLog, StepRecord, new_run_id, now_iso
from worker.browser.session import ActionOutcome, BrowserSession, Observation, PageEvent
from worker.config import Budget
from worker.detectors import DetectorRunner
from worker.detectors.forms import FormJudge
from worker.security import Account, SecurityScanner
from worker.tracing import trace_run

DEFAULT_GOAL = "Explore this web app like a real user and exercise its main flows end to end."


def make_fake_data() -> FakeData:
    tag = uuid.uuid4().hex[:8]
    return FakeData(name="GhostQA Test User", email=f"ghostqa+{tag}@example.com", password=f"Ghostqa-{tag}!")


def execute(session: BrowserSession, obs: Observation, action: Action) -> ActionOutcome:
    """Carry out one action. Element ids must come from the current observation."""
    if action.action in ("click", "type", "select") or (action.action == "press" and action.element_id):
        if obs.element(action.element_id) is None:
            return ActionOutcome(
                ok=False,
                error=f"there is no element [{action.element_id}] on this screen",
                url_before=obs.url,
                url_after=obs.url,
            )
    el = obs.element(action.element_id)
    target = f'{page_key(obs.url)} "{el.name}"' if el else page_key(obs.url)
    match action.action:
        case "click":
            return session.click(action.element_id, target=target)
        case "type":
            return session.type_text(action.element_id, action.text or "", target=target)
        case "select":
            return session.select(action.element_id, action.text or "", target=target)
        case "press":
            return session.press(action.text or "Enter", action.element_id, target=target)
        case "scroll":
            return session.scroll(action.text or "down")
        case "navigate":
            return session.navigate(action.url or "/")
        case "back":
            return session.back()
    raise ValueError(f"unknown action {action.action}")


def _is_llm_api_error(e: Exception) -> bool:
    """Errors from the model provider (rate limit, outage, bad key): stop cleanly, keep the log."""
    try:
        import openai
    except ImportError:
        return False
    return isinstance(e, openai.APIError)


def _llm_error_message(e: Exception) -> str:
    """What the report says when the model provider ended the scan."""
    status = getattr(e, "status_code", None)
    detail = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
    if status is not None and status >= 500:
        return (
            "The AI model's provider is not responding. This is not a problem with your site. "
            f"Try again in a few minutes. ({detail})"
        )
    if status == 429:
        return f"The AI model's request limit was reached. Free models have a daily limit. ({detail})"
    return detail


def _event_note(events: list[PageEvent]) -> str:
    if not events:
        return ""
    kinds = sorted({e.kind for e in events})
    return f" [page reported: {', '.join(kinds)}]"


def _fallback(memory: Memory, state: str, obs: Observation) -> Action:
    """When the model keeps choosing an exhausted action, pick something new ourselves."""
    for e in obs.elements:
        if e.role == "link" and e.href and e.href.startswith("/") and page_key(e.href) not in memory.pages:
            candidate = Action(action="click", element_id=e.id, reason=f"loop guard: open unvisited page {e.href}")
            if memory.allows(state, candidate):
                return candidate
    back = Action(action="back", reason="loop guard: the model kept repeating itself")
    if memory.allows(state, back):
        return back
    return Action(action="navigate", url="/", reason="loop guard: return to the start page")


class Explorer:
    def __init__(
        self,
        session: BrowserSession,
        decider: Decider,
        budget: Budget,
        runs_dir: Path,
        *,
        goal: str = DEFAULT_GOAL,
        data: FakeData | None = None,
        on_step: Callable[[RunLog, StepRecord], None] | None = None,
        detect: bool = True,
        judge: FormJudge | None = None,
        check_links: bool = True,
        check_mobile: bool = True,
        run_id: str | None = None,
        should_stop: Callable[[], bool] | None = None,
        config: AgentConfig | None = None,
        on_decide: Callable[[int, Observation, str, Memory, str | None], None] | None = None,
        security: bool = False,
        accounts: list[Account] | None = None,
        login_path: str | None = None,
    ):
        self.session = session
        self.decider = decider
        self.budget = budget
        self.goal = goal
        self.data = data or make_fake_data()
        self.memory = Memory(max_repeats=budget.max_repeats_per_state)
        self.on_step = on_step
        self.log = RunLog(
            root=runs_dir,
            run_id=run_id or new_run_id(session.base_url),
            target_url=session.base_url,
            model=decider.model,
            max_steps=budget.max_steps,
            max_cost_usd=budget.max_cost_usd,
        )
        self.judge = judge
        self.log.security = security
        self.detectors = (
            DetectorRunner(
                session,
                self.log.dir,
                judge=judge,
                check_links=check_links,
                check_mobile=check_mobile,
                security=SecurityScanner(session, accounts=accounts, login_path=login_path) if security else None,
            )
            if detect
            else None
        )
        self._new_findings: list[str] = []
        self.should_stop = should_stop  # e.g. the user pressed Stop in the dashboard
        self.config = config or preset(DEFAULT_CONFIG)
        self.on_decide = on_decide  # e.g. capture fixed observations for evals

    def _decide(self, state: str, obs: Observation, step: int, last: str | None, feedback: str | None) -> Decision:
        prompt = user_message(
            goal=self.goal,
            data=self.data,
            memory=self.memory,
            state=state,
            obs=obs,
            step=step,
            max_steps=self.budget.max_steps,
            last_outcome=last,
            feedback=feedback,
            config=self.config,
        )
        if self.on_decide and feedback is None:
            self.on_decide(step, obs, state, self.memory, last)
        return self.decider.decide(SYSTEM_PROMPT, prompt, prepare_screenshot(obs.screenshot, self.config))

    def _observe(self, retries: int = 5) -> Observation:
        """Look at the page; if nothing is interactive yet (slow or cold-starting server), wait and look again."""
        obs = self.session.observe()
        for _ in range(retries):
            if obs.elements:
                break
            self.session.page.wait_for_timeout(1000)
            obs = self.session.observe()
        return obs

    def _stop_reason(self, step: int, last_step_cost: float) -> str | None:
        if self.should_stop is not None and self.should_stop():
            return "user_stopped"
        if self.session.request_cap_reached:
            return "request_cap"
        spent = self.log.llm_cost_usd
        # Stop before a step that would likely push us over the cost budget.
        if spent + last_step_cost > self.budget.max_cost_usd:
            return "max_cost"
        if self.memory.steps_since_new_state >= self.budget.max_steps_without_progress:
            return "no_progress"
        if step > self.budget.max_steps:
            return "max_steps"
        return None

    def run(self) -> RunLog:
        log = self.log
        log.write()
        try:
            self.session.navigate(self.session.base_url)
            # Events from the first page load stay queued and are checked with step 1.
            last_outcome: str | None = None
            last_cost = 0.0
            step = 1
            while (reason := self._stop_reason(step, last_cost)) is None:
                started = time.monotonic()
                obs = self._observe()
                state = self.memory.visit(obs)
                if self.detectors:
                    self._new_findings = [f.title for f in self.detectors.on_observe(step, obs, state)]
                pending_events = self.session.drain_events()

                decision = self._decide(state, obs, step, last_outcome, None)
                cost, tin, tout, attempts = decision.cost_usd, decision.input_tokens, decision.output_tokens, 1
                action, blocked = decision.action, False
                if not self.memory.allows(state, action):
                    blocked = True
                    self.memory.repeats_blocked += 1
                    feedback = (
                        f"You already did `{action.short()}` {self.memory.times_tried(state, action)} times "
                        "on this screen. Choose a DIFFERENT action."
                    )
                    retry = self._decide(state, obs, step, last_outcome, feedback)
                    cost, tin, tout, attempts = (
                        cost + retry.cost_usd,
                        tin + retry.input_tokens,
                        tout + retry.output_tokens,
                        2,
                    )
                    action = (
                        retry.action if self.memory.allows(state, retry.action) else _fallback(self.memory, state, obs)
                    )

                if action.action == "done":
                    self._record(
                        step, obs, state, action, None, pending_events, cost, tin, tout, attempts, blocked, started
                    )
                    reason = "agent_done"
                    break

                outcome = execute(self.session, obs, action)
                events = pending_events + self.session.drain_events()
                if self.detectors:
                    element = obs.element(action.element_id)
                    new = self.detectors.on_step(step, obs, action, element, outcome, events)
                    self._new_findings += [f.title for f in new]
                self.memory.record(step, state, obs, action, outcome.describe())
                self._record(step, obs, state, action, outcome, events, cost, tin, tout, attempts, blocked, started)
                last_outcome = outcome.describe() + _event_note(events)
                last_cost = cost
                step += 1
            log.status, log.stop_reason = ("stopped" if reason == "user_stopped" else "done"), reason
        except KeyboardInterrupt:
            log.status, log.stop_reason = "stopped", "user_stopped"
        except DecisionError as e:
            log.status, log.stop_reason, log.error = "failed", "llm_error", str(e)
        except Exception as e:
            if not _is_llm_api_error(e):
                log.status, log.stop_reason, log.error = "failed", "crash", f"{type(e).__name__}: {e}"
                raise
            rate_limited = getattr(e, "status_code", None) == 429
            log.status = "failed"
            log.stop_reason = "llm_rate_limited" if rate_limited else "llm_error"
            log.error = _llm_error_message(e)
        finally:
            self._finish()
        return log

    def _record(self, step, obs, state, action, outcome, events, cost, tin, tout, attempts, blocked, started):
        el = obs.element(action.element_id)
        record = StepRecord(
            index=step,
            url=obs.url,
            state=state,
            action=action.model_dump(),
            element=el.describe() if el else None,
            outcome=outcome.describe() if outcome else "run finished",
            ok=outcome.ok if outcome else True,
            navigated=outcome.navigated if outcome else False,
            dom_changed=outcome.dom_changed if outcome else False,
            requests=outcome.requests if outcome else [],
            events=[asdict(e) for e in events],
            screenshot=self.log.save_screenshot(step, obs.screenshot),
            llm_cost_usd=round(cost, 6),
            llm_input_tokens=tin,
            llm_output_tokens=tout,
            llm_attempts=attempts,
            repeat_blocked=blocked,
            duration_ms=round((time.monotonic() - started) * 1000),
            new_findings=self._new_findings,
            video_s=self.session.elapsed_s(),
        )
        self._new_findings = []
        self.log.add(record)
        if self.on_step:
            self.on_step(self.log, record)

    def _finish(self) -> None:
        log, mem = self.log, self.memory
        if self.detectors:
            findings = self.detectors.finish(log.steps, self.session.base_url)
            log.findings_count = len(findings)
            log.findings_by_detector = dict(Counter(f.detector for f in findings))
            if self.detectors.security:
                log.security_notes = self.detectors.security.notes
        if self.judge is not None:
            log.judge_cost_usd = round(getattr(self.judge, "cost_usd", 0.0), 6)
        log.finished_at = now_iso()
        log.pages_visited = sorted(mem.pages)
        log.distinct_states = len(mem.states)
        log.flows_completed = list(mem.flows_done)
        log.repeats_blocked = mem.repeats_blocked
        log.max_repeats_on_one_state = max((n for c in mem.tried.values() for n in c.values()), default=0)
        log.write()


@trace_run(agent="ghostqa-explorer", prompt_version="explore-v1")
def _traced_run(url: str, explorer: Explorer) -> str:
    log = explorer.run()
    return (
        f"{log.status}: {log.stop_reason}; {len(log.steps)} steps; ${log.llm_cost_usd:.4f}; "
        f"{len(log.pages_visited)} pages; flows: {', '.join(log.flows_completed) or 'none'}"
    )


def explore(url: str, explorer: Explorer) -> RunLog:
    """Run the explorer as one Agent Doctor run (the URL is the run's input)."""
    _traced_run(url, explorer)
    return explorer.log
