"""The one thing the LLM returns each step: a single browser action, as JSON."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

ActionName = Literal["click", "type", "select", "press", "scroll", "navigate", "back", "done"]

FLOWS = [
    "signup",
    "login",
    "logout",
    "search",
    "browse",
    "product",
    "cart",
    "checkout",
    "profile",
    "orders",
    "validation",
    "other",
]


KEYS = {
    "Enter",
    "Tab",
    "Escape",
    "Backspace",
    "Delete",
    "Space",
    "ArrowUp",
    "ArrowDown",
    "ArrowLeft",
    "ArrowRight",
    "Home",
    "End",
    "PageUp",
    "PageDown",
}


def _is_key(text: str) -> bool:
    return text in KEYS or len(text) == 1


class Action(BaseModel):
    """One step. Elements are referred to by their number from the observation."""

    action: ActionName
    element_id: int | None = Field(default=None, description="Element number, for click/type/select/press.")
    text: str | None = Field(
        default=None,
        description="Text to type, option label to select, key to press (e.g. Enter), or 'up'/'down' for scroll.",
    )
    url: str | None = Field(default=None, description="Same-site path for navigate, e.g. /products.")
    reason: str = Field(description="One short sentence: why this action, in terms of what you are testing.")
    flow: str = Field(default="other", description=f"Which user flow this step belongs to: one of {FLOWS}.")
    flow_completed: bool = Field(
        default=False,
        description="True only if the screen now shows that `flow` finished successfully (e.g. you are logged in).",
    )

    @model_validator(mode="after")
    def _check_arguments(self) -> Action:
        needs_element = {"click", "type", "select"}
        if self.action in needs_element and self.element_id is None:
            raise ValueError(f"'{self.action}' needs element_id")
        if self.action in {"type", "select", "press"} and not self.text:
            raise ValueError(f"'{self.action}' needs text")
        if self.action == "press" and not _is_key(self.text or ""):
            raise ValueError(f"'press' needs a key name like Enter, Tab, Escape or ArrowDown, not {self.text!r}")
        if self.action == "navigate" and not self.url:
            raise ValueError("'navigate' needs url")
        if self.flow not in FLOWS:
            self.flow = "other"
        return self

    def signature(self) -> str:
        """What makes two actions 'the same' for loop protection.

        Typing different text into the same field counts as the same action, so
        the agent cannot dodge the repeat limit by changing a letter.
        """
        if self.action == "navigate":
            return f"navigate {self.url}"
        if self.action in ("scroll", "press"):
            return f"{self.action} {self.element_id} {self.text}"
        return f"{self.action} {self.element_id}"

    def short(self) -> str:
        if self.action == "type":
            return f'type "{(self.text or "")[:30]}" into [{self.element_id}]'
        if self.action == "select":
            return f'select "{self.text}" in [{self.element_id}]'
        if self.action == "navigate":
            return f"navigate {self.url}"
        if self.action == "press":
            return f"press {self.text}" + (f" on [{self.element_id}]" if self.element_id else "")
        if self.action == "scroll":
            return f"scroll {self.text or 'down'}"
        if self.action in ("back", "done"):
            return self.action
        return f"click [{self.element_id}]"


def action_json_schema() -> dict:
    """JSON schema for structured output (OpenAI-compatible `response_format`)."""
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ActionName.__args__)},
            "element_id": {"type": ["integer", "null"]},
            "text": {"type": ["string", "null"]},
            "url": {"type": ["string", "null"]},
            "reason": {"type": "string"},
            "flow": {"type": "string", "enum": FLOWS},
            "flow_completed": {"type": "boolean"},
        },
        "required": ["action", "element_id", "text", "url", "reason", "flow", "flow_completed"],
        "additionalProperties": False,
    }
