"""The LLM behind one small interface: decide(system, user, screenshot) -> Action.

GhostQA talks to models through OpenRouter's OpenAI-compatible API, so switching
between Gemini, Claude, GPT and others is a change of model name
(`--model` / GHOSTQA_MODEL). Tests use ScriptedDecider instead of a real model.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from pydantic import ValidationError

from worker.agent.actions import Action, action_json_schema
from worker.config import LLMSettings
from worker.tracing import instrument


class DecisionError(RuntimeError):
    """The model did not return a usable action, even after one retry."""


@dataclass
class Decision:
    action: Action
    cost_usd: float
    input_tokens: int
    output_tokens: int
    attempts: int
    model: str


class Decider(Protocol):
    model: str

    def decide(self, system: str, user: str, screenshot: bytes | None) -> Decision: ...


@lru_cache(maxsize=8)
def openrouter_prices(model: str, base_url: str) -> tuple[float, float] | None:
    """(input, output) USD per token from OpenRouter's public model list, or None."""
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/models", timeout=10) as resp:
            data = json.load(resp)["data"]
    except Exception:
        return None
    for m in data:
        if m.get("id") == model:
            p = m.get("pricing", {})
            return float(p.get("prompt", 0)), float(p.get("completion", 0))
    return None


class OpenRouterDecider:
    """Any chat model on OpenRouter (or another OpenAI-compatible endpoint)."""

    def __init__(self, settings: LLMSettings, max_output_tokens: int = 400, fallbacks: list[str] | None = None):
        if not settings.api_key:
            raise RuntimeError(
                "OPENROUTER_API_KEY is not set. Create a key at https://openrouter.ai/keys and put it in "
                "a .env file in the repo root:  OPENROUTER_API_KEY=sk-or-..."
            )
        from openai import OpenAI

        self.model = settings.model
        self.base_url = settings.base_url
        self.max_output_tokens = max_output_tokens
        self.client = instrument(
            OpenAI(
                api_key=settings.api_key,
                base_url=settings.base_url,
                default_headers={"X-Title": "GhostQA"},
                max_retries=6,  # free models are rate-limited (429); the SDK backs off and retries
            ),
            agent="ghostqa-explorer",
        )
        reasoning = os.environ.get("GHOSTQA_REASONING_EFFORT")  # e.g. low; unset = model default
        self.extra_body: dict = {"usage": {"include": True}}
        if fallbacks:  # OpenRouter tries these, in order, when the main model's provider fails
            self.extra_body["models"] = fallbacks
        if reasoning:
            self.extra_body["reasoning"] = {"effort": reasoning}

    def _cost(self, usage) -> float:
        reported = getattr(usage, "cost", None)
        if reported is None and getattr(usage, "model_extra", None):
            reported = usage.model_extra.get("cost")
        if reported is not None:
            return float(reported)
        prices = openrouter_prices(self.model, self.base_url)
        if prices is None:
            return 0.0
        return usage.prompt_tokens * prices[0] + usage.completion_tokens * prices[1]

    def decide(self, system: str, user: str, screenshot: bytes | None) -> Decision:
        content: list[dict] = [{"type": "text", "text": user}]
        if screenshot:
            b64 = base64.b64encode(screenshot).decode()
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        messages: list[dict] = [{"role": "system", "content": system}, {"role": "user", "content": content}]

        cost = 0.0
        tokens_in = tokens_out = 0
        last_error = ""
        for attempt in (1, 2):  # plan: validate, retry once if invalid
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=self.max_output_tokens,
                temperature=0.2,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "browser_action", "strict": True, "schema": action_json_schema()},
                },
                extra_body=self.extra_body,
            )
            if response.usage:
                cost += self._cost(response.usage)
                tokens_in += response.usage.prompt_tokens
                tokens_out += response.usage.completion_tokens
            text = (response.choices[0].message.content or "").strip() if response.choices else ""
            try:
                action = Action.model_validate(json.loads(_strip_fences(text)))
                return Decision(action, cost, tokens_in, tokens_out, attempt, self.model)
            except (json.JSONDecodeError, ValidationError) as e:
                last_error = str(e).splitlines()[0][:300]
                messages.append({"role": "assistant", "content": text or "(empty)"})
                messages.append(
                    {
                        "role": "user",
                        "content": f"That reply was not a valid action ({last_error}). "
                        "Reply again with ONE action as JSON matching the schema, and nothing else.",
                    }
                )
        raise DecisionError(f"model returned no valid action after 2 attempts: {last_error}")


def _strip_fences(text: str) -> str:
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{") :]
    return text


class ScriptedDecider:
    """Replays a fixed list of actions. For tests and dry runs; costs nothing."""

    model = "scripted"

    def __init__(self, actions: list[Action | dict]):
        self.actions = [a if isinstance(a, Action) else Action.model_validate(a) for a in actions]
        self.calls: list[str] = []

    def decide(self, system: str, user: str, screenshot: bytes | None) -> Decision:
        self.calls.append(user)
        action = self.actions.pop(0) if self.actions else Action(action="done", reason="script finished")
        return Decision(action, 0.0, 0, 0, 1, self.model)


JUDGE_SYSTEM = """\
You review one form submission in a web app that a QA agent just made. The agent typed only valid, well-formed
test data, and the app showed an error message. Decide whether the app WRONGLY rejected valid input (a bug), or
whether the rejection is reasonable behaviour (e.g. "an account with this email already exists", "incorrect
password", "coupon not valid", a required field left empty). Answer with JSON: {"wrongly_rejected": bool,
"reason": "<one sentence>"}."""


class LLMFormJudge:
    """Answers one narrow question for the form detector. Shares the decider's client."""

    def __init__(self, decider: OpenRouterDecider):
        self.client = decider.client
        self.model = decider.model
        self.extra_body = decider.extra_body
        self.cost_usd = 0.0
        self.calls = 0
        self._decider = decider

    def is_wrongly_rejected(self, page, fields, button, messages) -> tuple[bool, str]:
        values = "\n".join(f'- {t.field} ({t.field_type or "text"}): "{t.value}"' for t in fields)
        user = (
            f"Page: {page}\nFields typed:\n{values}\nButton pressed: {button}\n"
            f"Message(s) shown after submitting: {' | '.join(messages)}"
        )
        schema = {
            "type": "object",
            "properties": {"wrongly_rejected": {"type": "boolean"}, "reason": {"type": "string"}},
            "required": ["wrongly_rejected", "reason"],
            "additionalProperties": False,
        }
        self.calls += 1
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user}],
                max_tokens=200,
                temperature=0,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "verdict", "strict": True, "schema": schema},
                },
                extra_body=self.extra_body,
            )
            if response.usage:
                self.cost_usd += self._decider._cost(response.usage)
            data = json.loads(_strip_fences((response.choices[0].message.content or "").strip()))
            return bool(data["wrongly_rejected"]), str(data.get("reason", ""))[:300]
        except Exception as e:  # a judge failure must not lose the run: report nothing (precision first)
            return False, f"judge unavailable: {type(e).__name__}"
