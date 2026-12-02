"""Agent Doctor tracing (https://github.com/kushagra2304/agent-doctor).

Every run is recorded with @trace_run, every LLM call through instrument(), and
every browser action with @trace_tool, so `agent-doctor analyze last` can find
duplicate actions, context bloat and expensive calls (Phase 5).

If agent-doctor-cli is not installed, these become no-ops and GhostQA still runs.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from worker.config import REPO_ROOT

# Agent Doctor's built-in price table has no OpenRouter/Gemini entries; point it
# at ours unless the user already chose a pricing file.
os.environ.setdefault("AGENT_DOCTOR_PRICING", str(REPO_ROOT / "worker" / "agent_doctor_pricing.yaml"))

try:
    from agent_doctor import instrument, trace_run, trace_tool

    ENABLED = True
except ImportError:  # pragma: no cover - exercised only without the package
    ENABLED = False

    def instrument(client: Any, **_: Any) -> Any:
        return client

    def _passthrough(fn: Callable | None = None, **_: Any) -> Any:
        if fn is None:
            return lambda f: f
        return fn

    trace_run = _passthrough
    trace_tool = _passthrough


def disable() -> None:
    """Turn recording off for this process (the --no-trace flag)."""
    os.environ["AGENT_DOCTOR_DISABLED"] = "1"


__all__ = ["ENABLED", "disable", "instrument", "trace_run", "trace_tool"]
