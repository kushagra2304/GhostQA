"""Browser session and explorer loop against a local fixture site. No LLM, no API key."""

import json
from types import SimpleNamespace

import pytest

from worker.agent.actions import Action
from worker.agent.llm import DecisionError, OpenRouterDecider, ScriptedDecider
from worker.agent.loop import Explorer
from worker.config import Budget


def by_name(obs, name):
    return next(e for e in obs.elements if e.name == name)


def test_extracts_visible_interactive_elements(session):
    obs = session.observe()
    names = [e.name for e in obs.elements]
    assert {"Page two", "Elsewhere", "Dead button", "Email", "Size"} <= set(names)
    assert "Hidden button" not in names
    email = by_name(obs, "Email")
    assert email.role == "textbox" and email.type == "email" and email.required
    assert by_name(obs, "Page two").href == "/page2.html"
    assert by_name(obs, "Size").options == ["Small", "Large"]
    assert obs.screenshot[:2] == b"\xff\xd8"  # JPEG


def test_click_link_navigates(session):
    obs = session.observe()
    outcome = session.click(by_name(obs, "Page two").id)
    assert outcome.ok and outcome.navigated
    assert any(r.startswith("GET /page2.html") for r in outcome.requests)


def test_dead_button_has_no_effect(session):
    obs = session.observe()
    outcome = session.click(by_name(obs, "Dead button").id)
    assert outcome.no_effect
    assert outcome.describe() == "no visible effect"


def test_dom_change_and_typing_are_noticed(session):
    obs = session.observe()
    assert session.click(by_name(obs, "Show message").id).dom_changed
    obs = session.observe()
    assert "Saved" in obs.summary.messages
    assert session.type_text(by_name(obs, "Email").id, "ghostqa@example.com").dom_changed


def test_console_errors_and_failed_requests_are_recorded(session):
    obs = session.observe()
    session.click(by_name(obs, "Log error").id)
    outcome = session.click(by_name(obs, "Fetch missing").id)
    assert "GET /missing.json -> 404" in outcome.requests
    kinds = {e.kind for e in session.drain_events()}
    assert {"console_error", "http_error"} <= kinds


def test_other_sites_are_blocked(session):
    obs = session.observe()
    before = session.page.url
    session.click(by_name(obs, "Elsewhere").id)
    assert session.page.url == before
    assert any(e.kind == "blocked_navigation" for e in session.drain_events())
    assert not session.navigate("https://example.org/").ok


def test_explorer_loop_guard_budget_and_run_log(session, tmp_path):
    obs = session.observe()
    dead = by_name(obs, "Dead button").id
    # A model stuck on one button: it asks for the same click every time.
    decider = ScriptedDecider([{"action": "click", "element_id": dead, "reason": "stuck"}] * 30)
    explorer = Explorer(session, decider, Budget(max_steps=6, max_cost_usd=1.0), tmp_path)
    log = explorer.run()

    assert log.status == "done" and log.stop_reason == "max_steps"
    assert len(log.steps) == 6
    assert log.max_repeats_on_one_state <= 2  # never the same action on the same screen more than twice
    assert log.repeats_blocked >= 1
    assert any(s.repeat_blocked for s in log.steps)

    saved = json.loads((log.dir / "run.json").read_text(encoding="utf-8"))
    assert saved["steps_taken"] == 6
    first = saved["steps"][0]
    assert first["action"]["action"] == "click" and first["outcome"] == "no visible effect"
    assert (log.dir / first["screenshot"]).exists()


def test_explorer_stops_when_agent_is_done(session, tmp_path):
    decider = ScriptedDecider([{"action": "scroll", "text": "down", "reason": "look"}])
    log = Explorer(session, decider, Budget(max_steps=10), tmp_path).run()
    assert log.stop_reason == "agent_done"
    assert [s.action["action"] for s in log.steps] == ["scroll", "done"]


def test_explorer_stops_at_cost_budget(session, tmp_path):
    class Pricey(ScriptedDecider):
        def decide(self, system, user, screenshot):
            d = super().decide(system, user, screenshot)
            d.cost_usd = 0.04
            return d

    decider = Pricey([{"action": "scroll", "text": "down", "reason": "r"}] * 50)
    log = Explorer(session, decider, Budget(max_steps=50, max_cost_usd=0.10), tmp_path).run()
    assert log.stop_reason == "max_cost"
    assert log.llm_cost_usd <= 0.10


# --- the LLM wrapper, with a fake OpenAI-compatible client ---------------------------------


def fake_client(replies):
    replies = list(replies)
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=50, cost=0.001, model_extra={})
        message = SimpleNamespace(content=replies.pop(0))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return client, calls


def decider_with(client):
    d = OpenRouterDecider.__new__(OpenRouterDecider)
    d.model, d.base_url, d.max_output_tokens, d.client, d.extra_body = "test/model", "http://x", 100, client, {}
    return d


VALID = json.dumps(
    {
        "action": "click",
        "element_id": 2,
        "text": None,
        "url": None,
        "reason": "open it",
        "flow": "browse",
        "flow_completed": False,
    }
)


def test_decider_parses_a_valid_action_and_sends_the_screenshot():
    client, calls = fake_client([VALID])
    decision = decider_with(client).decide("sys", "user", b"\xff\xd8jpeg")
    assert decision.action == Action(action="click", element_id=2, reason="open it", flow="browse")
    assert decision.attempts == 1 and decision.cost_usd == pytest.approx(0.001)
    content = calls[0]["messages"][1]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert calls[0]["response_format"]["type"] == "json_schema"


def test_decider_retries_once_on_invalid_output():
    client, calls = fake_client(["not json", VALID])
    decision = decider_with(client).decide("sys", "user", None)
    assert decision.attempts == 2 and decision.cost_usd == pytest.approx(0.002)
    assert "not a valid action" in calls[1]["messages"][-1]["content"]


def test_decider_gives_up_after_two_invalid_replies():
    client, _ = fake_client(["{}", '{"action": "click"}'])
    with pytest.raises(DecisionError):
        decider_with(client).decide("sys", "user", None)


def test_decider_requires_an_api_key():
    from worker.config import LLMSettings

    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        OpenRouterDecider(LLMSettings(model="m", api_key=None, base_url="http://x"))


def test_free_models_fall_back_only_to_other_free_models(monkeypatch):
    from worker.config import DEFAULT_MODEL, LLMSettings, fallback_models

    monkeypatch.delenv("GHOSTQA_FALLBACK_MODELS", raising=False)
    names = fallback_models(DEFAULT_MODEL)
    assert names and DEFAULT_MODEL not in names and all(n.endswith(":free") for n in names)
    assert fallback_models("google/gemini-3.1-flash-lite") == []
    settings = LLMSettings(model=DEFAULT_MODEL, api_key="k", base_url="http://x")
    assert OpenRouterDecider(settings, fallbacks=names).extra_body["models"] == names
    assert "models" not in OpenRouterDecider(settings).extra_body  # benchmarks measure one model only

    monkeypatch.setenv("GHOSTQA_FALLBACK_MODELS", f"a/b:free, paid/model,{DEFAULT_MODEL}")
    assert fallback_models(DEFAULT_MODEL) == ["a/b:free"]
    monkeypatch.setenv("GHOSTQA_FALLBACK_MODELS", "")
    assert fallback_models(DEFAULT_MODEL) == []


def test_a_provider_outage_is_explained(session, tmp_path):
    import httpx2 as httpx
    import openai

    class Down(ScriptedDecider):
        def decide(self, system, user, screenshot):
            request = httpx.Request("POST", "http://x/chat/completions")
            raise openai.InternalServerError(
                "Error code: 503 - Provider returned error", response=httpx.Response(503, request=request), body=None
            )

    log = Explorer(session, Down([]), Budget(max_steps=10), tmp_path).run()
    assert log.status == "failed" and log.stop_reason == "llm_error"
    assert "not a problem with your site" in log.error and "503" in log.error


def test_rate_limit_stops_the_run_cleanly(session, tmp_path):
    import httpx2 as httpx
    import openai

    class RateLimited(ScriptedDecider):
        def decide(self, system, user, screenshot):
            if len(self.calls) >= 2:
                request = httpx.Request("POST", "http://x/chat/completions")
                raise openai.RateLimitError(
                    "free-models-per-day", response=httpx.Response(429, request=request), body=None
                )
            return super().decide(system, user, screenshot)

    decider = RateLimited([{"action": "scroll", "text": "down", "reason": "r"}] * 5)
    log = Explorer(session, decider, Budget(max_steps=10), tmp_path).run()
    assert log.status == "failed" and log.stop_reason == "llm_rate_limited"
    assert len(log.steps) == 2
    saved = json.loads((log.dir / "run.json").read_text(encoding="utf-8"))
    assert saved["stop_reason"] == "llm_rate_limited"
