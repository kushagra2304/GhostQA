"""The run log: runs/<run-id>/run.json plus one screenshot per step.

run.json is rewritten after every step, so a crash or Ctrl+C still leaves a
complete log of everything up to that point.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def new_run_id(url: str) -> str:
    host = re.sub(r"[^a-zA-Z0-9]+", "-", urlparse(url).netloc).strip("-") or "site"
    return f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{host}"


@dataclass
class StepRecord:
    index: int
    url: str
    state: str
    action: dict
    element: str | None
    outcome: str
    ok: bool
    navigated: bool
    dom_changed: bool
    requests: list[str]
    events: list[dict]
    screenshot: str | None
    llm_cost_usd: float
    llm_input_tokens: int
    llm_output_tokens: int
    llm_attempts: int
    repeat_blocked: bool
    duration_ms: int
    new_findings: list[str] = field(default_factory=list)
    video_s: float | None = None  # position in the run video
    started_at: str = field(default_factory=now_iso)


@dataclass
class RunLog:
    root: Path
    run_id: str
    target_url: str
    model: str
    max_steps: int
    max_cost_usd: float
    security: bool = False  # security mode was on
    security_notes: list[str] = field(default_factory=list)  # active checks skipped, and why
    started_at: str = field(default_factory=now_iso)
    finished_at: str | None = None
    status: str = "running"  # running | done | failed | stopped
    stop_reason: str | None = None
    steps: list[StepRecord] = field(default_factory=list)
    llm_cost_usd: float = 0.0
    pages_visited: list[str] = field(default_factory=list)
    distinct_states: int = 0
    flows_completed: list[str] = field(default_factory=list)
    repeats_blocked: int = 0
    max_repeats_on_one_state: int = 0
    findings_count: int = 0
    findings_by_detector: dict = field(default_factory=dict)
    judge_cost_usd: float = 0.0
    error: str | None = None

    @property
    def dir(self) -> Path:
        return self.root / self.run_id

    def save_screenshot(self, index: int, data: bytes) -> str | None:
        if not data:
            return None
        rel = f"screenshots/step-{index:03d}.jpg"
        path = self.dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return rel

    def add(self, step: StepRecord) -> None:
        self.steps.append(step)
        self.llm_cost_usd = round(self.llm_cost_usd + step.llm_cost_usd, 6)
        self.write()

    def write(self) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data.pop("root")
        data["steps_taken"] = len(self.steps)
        path = self.dir / "run.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return path
