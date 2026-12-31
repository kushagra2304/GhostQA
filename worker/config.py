"""Settings, read from environment variables (and a .env file in the repo root)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")

# Free NVIDIA vision model on OpenRouter (costs nothing; rate-limited). Paid alternative:
# google/gemini-3.1-flash-lite (about $0.15 per 100-step run).
DEFAULT_MODEL = "nvidia/nemotron-3.5-super-vl:free"
# Tried in this order when a free model's provider is down or busy. All free, and all can read screenshots.
FREE_FALLBACK_MODELS = "meta/muse-ember-1.1:free,google/gemma-4-31b-it:free"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def fallback_models(model: str) -> list[str]:
    """Models OpenRouter may use when `model` fails. Only free models get them, and only free ones are used,
    so a scan never costs money by surprise. GHOSTQA_FALLBACK_MODELS replaces the list; empty turns it off."""
    if not model.endswith(":free"):
        return []
    names = os.environ.get("GHOSTQA_FALLBACK_MODELS", FREE_FALLBACK_MODELS).split(",")
    return [n for n in (name.strip() for name in names) if n.endswith(":free") and n != model]


@dataclass(frozen=True)
class LLMSettings:
    model: str
    api_key: str | None
    base_url: str

    @classmethod
    def from_env(cls, model: str | None = None) -> LLMSettings:
        return cls(
            model=model or os.environ.get("GHOSTQA_MODEL", DEFAULT_MODEL),
            api_key=os.environ.get("OPENROUTER_API_KEY"),
            base_url=os.environ.get("GHOSTQA_LLM_BASE_URL", OPENROUTER_BASE_URL),
        )


@dataclass(frozen=True)
class Budget:
    """Hard limits for one run (plan Part 2.4)."""

    max_steps: int = 150
    max_cost_usd: float = 0.50
    # Stop when this many steps in a row reach no state we have not seen before.
    max_steps_without_progress: int = 20
    # Never repeat the same action on the same page state more than this many times.
    max_repeats_per_state: int = 2
