"""One test group per QA detector, using hand-built steps (no browser, no LLM)."""

import pytest

from worker.agent.actions import Action
from worker.browser.elements import Element, PageSummary
from worker.browser.session import ActionOutcome, Observation, PageEvent
from worker.detectors import DetectorRunner, repro_steps
from worker.detectors.base import StepContext, TypedValue, template
from worker.detectors.broken_images import BrokenImages
from worker.detectors.broken_links import BrokenLinks
from worker.detectors.console_errors import ConsoleErrors
from worker.detectors.dead_buttons import DeadButtons
from worker.detectors.failed_requests import FailedRequests, is_bug_status
from worker.detectors.forms import FormProblems
from worker.detectors.mobile_layout import MobileLayout
from worker.detectors.page_crash import PageCrash
from worker.detectors.slow_pages import SlowPages
from worker.findings import Finding

URL = "http://shop.test/page"


def obs(url=URL, elements=()):
    return Observation(url=url, summary=PageSummary(), elements=list(elements), screenshot=b"x", fingerprint="f")


def button(name, id=1, role="button", disabled=False):
    return Element(id=id, tag="button", role=role, name=name, disabled=disabled)


def ctx(*, action=None, element=None, outcome=None, events=(), typed=(), url=URL):
    action = action or Action(action="click", element_id=element.id if element else 1, reason="r")
    outcome = outcome or ActionOutcome(ok=True, url_before=url, url_after=url, dom_changed=True)
    return StepContext(1, obs(url), action, element, outcome, list(events), list(typed))


def ev(kind, message="", **kw):
    return PageEvent(kind=kind, message=message, url=URL, **kw)


# 1 console errors -----------------------------------------------------------------


def test_console_errors_reported_and_noise_ignored():
    found = ConsoleErrors().on_step(
        ctx(
            events=[
                ev("page_error", "TypeError: x is undefined"),
                ev("console_error", "boom"),
                ev("console_error", "Failed to load resource: the server responded with a status of 404"),
            ]
        )
    )
    assert [f.severity for f in found] == ["medium", "low"]
    assert found[0].title.startswith("Uncaught JavaScript error")


# 2 failed requests ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "status", "bug"),
    [
        ("GET", 500, True),
        ("POST", 503, True),
        ("GET", 404, True),
        ("GET", 400, True),
        ("POST", 400, False),
        ("POST", 401, False),
        ("POST", 409, False),
        ("GET", 403, False),
    ],
)
def test_which_statuses_are_bugs(method, status, bug):
    assert is_bug_status(method, status) is bug


def test_failed_requests_only_api_calls():
    found = FailedRequests().on_step(
        ctx(
            events=[
                ev("http_error", request="PUT /api/profile", status=500, resource_type="fetch"),
                ev("http_error", request="GET /missing", status=404, resource_type="document"),  # a broken link instead
                ev("http_error", request="GET /x?_rsc=1", status=404, resource_type="fetch"),  # page navigation
                ev("http_error", request="POST /api/login", status=401, resource_type="fetch"),  # wrong password
                ev("request_failed", "net::ERR_ABORTED", request="GET /api/a", resource_type="fetch"),
            ]
        )
    )
    assert [(f.request, f.status, f.severity) for f in found] == [("PUT /api/profile", 500, "high")]


# 3 broken links -------------------------------------------------------------------


def test_broken_links_checked_once_and_destructive_links_skipped():
    calls = []

    def check(href):
        calls.append(href)
        return {"/gone": 404}.get(href, 200)

    links = [
        Element(id=i, tag="a", role="link", name=n, href=h)
        for i, (n, h) in enumerate(
            [("Ok", "/ok"), ("Gone", "/gone"), ("Log out", "/logout"), ("Ext", "https://x.org/"), ("Gone", "/gone#a")]
        )
    ]
    det = BrokenLinks(check)
    found = det.on_page(1, obs(elements=links), True)
    assert [(f.href, f.status) for f in found] == [("/gone", 404)]
    assert calls == ["/ok", "/gone"]
    assert det.on_page(2, obs(elements=links), True) == []  # never re-checked


def test_broken_link_from_a_page_navigation():
    found = BrokenLinks(lambda h: 200).on_step(
        ctx(events=[ev("http_error", request="GET /deals?_rsc=abc", status=404, resource_type="fetch")])
    )
    assert found[0].href == "/deals"


# 4 broken images ------------------------------------------------------------------


def test_broken_images_from_scan_and_events():
    det = BrokenImages(lambda: [{"src": "http://shop.test/img/a.png", "alt": "Banner"}])
    assert det.on_page(1, obs(), True)[0].src == "/img/a.png"
    found = det.on_step(ctx(events=[ev("http_error", request="GET /img/b.png", status=404, resource_type="image")]))
    assert found[0].src == "/img/b.png"


# 5 dead buttons -------------------------------------------------------------------


def test_dead_button_needs_no_effect_at_all():
    dead = ActionOutcome(ok=True, url_before=URL, url_after=URL)
    assert DeadButtons().on_step(ctx(element=button("Apply"), outcome=dead))[0].element == "Apply"
    blocked = ActionOutcome(ok=True, url_before=URL, url_after=URL, validation_blocked=True)
    assert DeadButtons().on_step(ctx(element=button("Sign up"), outcome=blocked)) == []
    assert DeadButtons().on_step(ctx(element=button("Off", disabled=True), outcome=dead)) == []
    assert DeadButtons().on_step(ctx(element=button("Home", role="link"), outcome=dead)) == []
    worked = ActionOutcome(ok=True, url_before=URL, url_after=URL, requests=["POST /api/x -> 200"])
    assert DeadButtons().on_step(ctx(element=button("Save"), outcome=worked)) == []


# 6 page crash / hang --------------------------------------------------------------


def test_crash_from_error_screen_or_empty_page_after_exception():
    shown = ActionOutcome(ok=True, url_before=URL, url_after=URL, crash_text="Application error", text_length=500)
    assert PageCrash().on_step(ctx(outcome=shown))[0].severity == "critical"
    emptied = ActionOutcome(ok=True, url_before=URL, url_after=URL, text_length=40)
    assert PageCrash().on_step(ctx(outcome=emptied, events=[ev("page_error", "TypeError")]))
    fine = ActionOutcome(ok=True, url_before=URL, url_after=URL, text_length=2000)
    assert PageCrash().on_step(ctx(outcome=fine, events=[ev("page_error", "TypeError")])) == []


def test_hang_from_pending_page_load_or_navigation_timeout():
    pending = ActionOutcome(
        ok=True,
        url_before=URL,
        url_after=URL,
        text_length=500,
        requests=["GET /help?_rsc=x -> pending", "GET /api/slow -> pending"],
    )
    assert PageCrash().on_step(ctx(outcome=pending))[0].page == "/help"
    timeout = ActionOutcome(ok=False, error="timed out: Page.goto", url_before=URL, url_after=URL, text_length=500)
    nav = Action(action="navigate", url="/help", reason="r")
    assert PageCrash().on_step(ctx(action=nav, outcome=timeout))[0].message == "hang"
    api_only = ActionOutcome(
        ok=True, url_before=URL, url_after=URL, text_length=500, requests=["GET /api/search?q=a -> pending"]
    )
    assert PageCrash().on_step(ctx(outcome=api_only)) == []


# 7 forms --------------------------------------------------------------------------


def test_invalid_value_saved_is_reported():
    saved = ActionOutcome(ok=True, url_before=URL, url_after=URL, requests=["PATCH /api/cart -> 200"])
    typed = [TypedValue("Quantity for Tee", "number", "-3", 1)]
    found = FormProblems().on_step(
        ctx(action=Action(action="press", text="Tab", reason="r"), outcome=saved, typed=typed)
    )
    assert found[0].element == "Quantity for Tee" and found[0].severity == "high"


def test_invalid_value_rejected_is_fine():
    refused = ActionOutcome(
        ok=True,
        url_before=URL,
        url_after=URL,
        requests=["POST /api/signup -> 400"],
        messages_after=["Please enter a valid email address."],
    )
    typed = [TypedValue("Email", "text", "abc", 1)]  # plain text field, but labelled Email
    assert typed[0].kind == "email" and typed[0].invalid
    assert FormProblems().on_step(ctx(element=button("Sign up"), outcome=refused, typed=typed)) == []


def test_valid_value_rejected_without_judge_only_when_obvious():
    typed = [TypedValue("Newsletter email", "email", "ghostqa+1@example.com", 1)]
    obvious = ActionOutcome(
        ok=True, url_before=URL, url_after=URL, dom_changed=True, messages_after=["Please enter a valid email address."]
    )
    found = FormProblems().on_step(ctx(element=button("Subscribe"), outcome=obvious, typed=typed))
    assert found[0].element == "Subscribe"
    ambiguous = ActionOutcome(ok=True, url_before=URL, url_after=URL, messages_after=["Account already exists"])
    assert FormProblems().on_step(ctx(element=button("Sign up"), outcome=ambiguous, typed=typed)) == []


def test_valid_value_rejected_asks_the_judge():
    class Judge:
        model = "judge"

        def __init__(self, verdict):
            self.verdict, self.asked = verdict, 0

        def is_wrongly_rejected(self, page, fields, button, messages):
            self.asked += 1
            return self.verdict, "because"

    typed = [TypedValue("Email", "email", "ghostqa+1@example.com", 1)]
    out = ActionOutcome(ok=True, url_before=URL, url_after=URL, messages_after=["Something went wrong"])
    yes = Judge(True)
    found = FormProblems(yes).on_step(ctx(element=button("Sign up"), outcome=out, typed=typed))
    assert yes.asked == 1 and found[0].judged_by == "judge"
    assert FormProblems(Judge(False)).on_step(ctx(element=button("Sign up"), outcome=out, typed=typed)) == []


def test_age_is_a_number_but_page_is_not():
    assert TypedValue("Age", "text", "-1", 1).kind == "number"
    assert TypedValue("Page title", "text", "x", 1).kind == "text"


# 8 mobile layout ------------------------------------------------------------------


def test_mobile_layout_checks_each_page_template_once():
    renders = []

    def render(url):
        renders.append(url)
        return {"scrolls": True, "offenders": [{"selector": "[data-testid=grid]", "width": 1100}]}, b"shot"

    det = MobileLayout(render)
    page = [button("x")]
    found = det.on_page(1, obs("http://shop.test/products/1", page), True)
    assert found[0].selector == "[data-testid=grid]"
    assert det.on_page(2, obs("http://shop.test/products/2", page), True) == []  # same template
    assert renders == ["http://shop.test/products/1"]


# 9 slow pages ---------------------------------------------------------------------


def test_slow_requests_and_slow_navigation():
    found = SlowPages().on_step(
        ctx(
            events=[
                ev("slow_request", request="GET /api/search?q=a", duration_ms=6000),
                ev("slow_request", request="GET /x", duration_ms=9000, prefetch=True),
            ]
        )
    )
    assert [f.request for f in found] == ["GET /api/search"]
    slow_nav = ActionOutcome(ok=True, url_before=URL, url_after="http://shop.test/b", duration_ms=7000)
    assert SlowPages().on_step(ctx(outcome=slow_nav))[0].page == "/b"


# runner: de-duplication, reconciliation, repro steps -----------------------------------


class FakeSession:
    def check_link(self, href):
        return 200

    def broken_images(self):
        return []

    def screenshot(self):
        return b"jpeg"

    def elapsed_s(self):
        return 12.0

    def mobile_check(self, url):
        return {"scrolls": False}, b""


def test_runner_deduplicates_and_reconciles(tmp_path):
    runner = DetectorRunner(FakeSession(), tmp_path, check_links=False, check_mobile=False)
    action = Action(action="click", element_id=1, reason="r")
    error = [
        PageEvent(
            kind="http_error",
            message="",
            url="http://shop.test/products/1",
            status=500,
            request="GET /api/products/1/reviews",
            resource_type="fetch",
        )
    ]
    out = ActionOutcome(ok=True, url_before=URL, url_after=URL, dom_changed=True)
    assert len(runner.on_step(1, obs(), action, button("x"), out, error)) == 1
    error2 = [
        PageEvent(
            kind="http_error",
            message="",
            url="http://shop.test/products/2",
            status=500,
            request="GET /api/products/2/reviews",
            resource_type="fetch",
        )
    ]
    assert runner.on_step(2, obs(), action, button("x"), out, error2) == []  # same bug, other product
    f = next(iter(runner.findings.values()))
    assert f.occurrences == 2 and f.evidence_steps == [1, 2] and f.screenshot and f.video_offset_s == 12.0

    crash = ActionOutcome(ok=True, url_before=URL, url_after="http://shop.test/orders/9", text_length=10)
    runner.on_step(
        3,
        obs(),
        action,
        button("Place order"),
        crash,
        [PageEvent(kind="page_error", message="TypeError: fullName", url="http://shop.test/orders/9")],
    )
    findings = runner.finish([], "http://shop.test")
    assert [f.detector for f in findings] == ["page_crash", "failed_request"]  # console error folded into crash
    assert (tmp_path / "findings.json").exists() and (tmp_path / "findings.md").exists()


def test_template_and_finding_keys():
    assert template("/orders/1004") == "/orders/*"
    assert template("/u/3f2a9b7c-1d2e/edit") == "/u/*/edit"
    a = Finding(detector="page_crash", title="t", description="d", page="/orders/1")
    b = Finding(detector="page_crash", title="t", description="d", page="/orders/2")
    assert a.key() == b.key()


def test_repro_steps_from_the_step_log():
    class S:
        def __init__(self, index, url, action, element=None, requests=()):
            self.index, self.url, self.action, self.element, self.requests = index, url, action, element, list(requests)

    steps = [
        S(
            1,
            "http://s/signup",
            {"action": "click", "text": None},
            '[3] button "Sign up"',
            ["POST /api/auth/signup -> 201"],
        ),
        S(2, "http://s/cart", {"action": "type", "text": "-3"}, '[5] textbox "Qty"'),
        S(3, "http://s/cart", {"action": "press", "text": "Tab"}, '[5] textbox "Qty"'),
    ]
    f = Finding(detector="form_problem", title="Invalid value accepted", description="d", page="/cart", step=3)
    assert repro_steps(f, steps, "http://s", before_action=False) == [
        "Open http://s",
        "Sign up or log in with a test account",
        "Go to /cart",
        'Type "-3" into "Qty"',
        'Press Tab in "Qty"',
        "Observe: Invalid value accepted",
    ]


def test_slow_load_of_a_hung_page_is_not_reported_twice(tmp_path):
    runner = DetectorRunner(FakeSession(), tmp_path, check_links=False, check_mobile=False)
    nav = Action(action="navigate", url="/help", reason="r")
    hang = ActionOutcome(
        ok=True,
        url_before=URL,
        url_after="http://shop.test/help",
        text_length=500,
        duration_ms=8100,
        requests=["GET /help -> pending"],
    )
    runner.on_step(1, obs(), nav, None, hang, [])
    assert {f.detector for f in runner.findings.values()} == {"page_crash", "slow_page"}
    assert [f.detector for f in runner.finish([], "http://shop.test")] == ["page_crash"]
