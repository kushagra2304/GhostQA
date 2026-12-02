import pytest
from pydantic import ValidationError

from worker.agent.actions import Action, action_json_schema
from worker.agent.memory import Memory, page_key, state_key
from worker.browser.elements import Element, PageSummary
from worker.browser.session import Observation


def obs(url="http://x.test/a", headings=("A",), names=("Go",), values=None) -> Observation:
    elements = [
        Element(id=i + 1, tag="button", role="button", name=n, value=(values or {}).get(n)) for i, n in enumerate(names)
    ]
    return Observation(
        url=url, summary=PageSummary(headings=list(headings)), elements=elements, screenshot=b"", fingerprint="f"
    )


def test_action_requires_its_arguments():
    with pytest.raises(ValidationError):
        Action(action="click", reason="r")
    with pytest.raises(ValidationError):
        Action(action="type", element_id=3, reason="r")
    with pytest.raises(ValidationError):
        Action(action="navigate", reason="r")
    assert Action(action="back", reason="r").action == "back"


def test_unknown_flow_becomes_other():
    assert Action(action="back", reason="r", flow="teleport").flow == "other"


def test_signature_ignores_typed_text():
    a = Action(action="type", element_id=4, text="abc", reason="r")
    b = Action(action="type", element_id=4, text="abd", reason="r")
    assert a.signature() == b.signature()


def test_schema_matches_model_fields():
    schema = action_json_schema()
    assert set(schema["required"]) == set(Action.model_fields)


def test_state_key_ignores_input_values_but_not_messages():
    base = obs(values={"Go": "one"})
    assert state_key(base) == state_key(obs(values={"Go": "two"}))
    assert state_key(base) != state_key(obs(headings=("A", "Error: try again")))
    assert state_key(base) != state_key(obs(url="http://x.test/b"))


def test_page_key_keeps_query():
    assert page_key("http://x.test/products?sale=1#top") == "/products?sale=1"
    assert page_key("http://x.test") == "/"


def test_loop_protection_allows_two_then_blocks():
    mem = Memory(max_repeats=2)
    o = obs()
    s = mem.visit(o)
    click = Action(action="click", element_id=1, reason="r")
    for i in range(2):
        assert mem.allows(s, click)
        mem.record(i, s, o, click, "no visible effect")
    assert not mem.allows(s, click)
    assert mem.allows(s, Action(action="done", reason="r"))
    assert "click 1" in mem.exhausted_here(s)


def test_progress_counter_and_flows():
    mem = Memory()
    o = obs()
    s = mem.visit(o)
    mem.visit(o)
    assert mem.steps_since_new_state == 1
    mem.visit(obs(url="http://x.test/new"))
    assert mem.steps_since_new_state == 0
    mem.record(1, s, o, Action(action="back", reason="r", flow="login", flow_completed=True), "ok")
    assert mem.flows_done == ["login"]
    assert "login" in mem.summary(s)


def test_press_needs_a_real_key():
    assert Action(action="press", text="Enter", reason="r").text == "Enter"
    with pytest.raises(ValidationError):
        Action(action="press", text="wait 3 seconds", reason="r")


def test_memory_reports_steps_per_flow():
    mem = Memory()
    o = obs()
    s = mem.visit(o)
    for i in range(3):
        mem.record(i, s, o, Action(action="back", reason="r", flow="checkout"), "ok")
    assert "checkout (3 steps)" in mem.summary(s)
