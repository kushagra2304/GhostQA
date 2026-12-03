"""Knobs that change what the model sees each step (Phase 5 experiments).

The defaults reproduce the Phase 1-4 agent exactly ("baseline"), so every
experiment is compared against what actually shipped.
"""

from __future__ import annotations

import io
from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class AgentConfig:
    name: str = "baseline"
    screenshot_width: int | None = 1280  # None = no screenshot (text only)
    jpeg_quality: int = 55
    max_elements: int = 80
    compact_elements: bool = False  # in-view elements first, shorter labels
    recent_steps: int = 12  # how many recent steps the memory summary lists
    max_pages_listed: int | None = None  # None = list every visited page
    visible_text_chars: int = 400

    def as_dict(self) -> dict:
        return asdict(self)


PRESETS: dict[str, AgentConfig] = {
    "baseline": AgentConfig(),
    # Same information, a quarter of the pixels.
    "small_screenshot": AgentConfig(name="small_screenshot", screenshot_width=640, jpeg_quality=60),
    # Text only: element list and page summary, no image at all.
    "no_screenshot": AgentConfig(name="no_screenshot", screenshot_width=None),
    # Trim the text side: fewer, shorter element lines and a shorter memory.
    "compact_text": AgentConfig(
        name="compact_text",
        max_elements=40,
        compact_elements=True,
        recent_steps=6,
        max_pages_listed=12,
        visible_text_chars=200,
    ),
    # Both savings together.
    "lean": AgentConfig(
        name="lean",
        screenshot_width=640,
        jpeg_quality=60,
        max_elements=40,
        compact_elements=True,
        recent_steps=6,
        max_pages_listed=12,
        visible_text_chars=200,
    ),
}


# What scans use. Chosen by benchmarks/fixed_eval.py (docs/evals.md): on identical BugShop screens,
# "lean" used 36% fewer input tokens than "baseline" and made the same choice on 8/8 screens.
DEFAULT_CONFIG = "lean"


def preset(name: str, **overrides) -> AgentConfig:
    if name not in PRESETS:
        raise KeyError(f"unknown config {name!r}; choose from {', '.join(PRESETS)}")
    return replace(PRESETS[name], **overrides) if overrides else PRESETS[name]


def prepare_screenshot(jpeg: bytes, config: AgentConfig) -> bytes | None:
    """Resize/re-encode the step screenshot for the model, or drop it."""
    if not jpeg or config.screenshot_width is None:
        return None
    from PIL import Image

    img = Image.open(io.BytesIO(jpeg))
    if img.width > config.screenshot_width:
        height = round(img.height * config.screenshot_width / img.width)
        img = img.resize((config.screenshot_width, height), Image.Resampling.LANCZOS)
    elif config.jpeg_quality == 55:
        return jpeg  # baseline: send exactly what the browser captured
    out = io.BytesIO()
    img.convert("RGB").save(out, format="JPEG", quality=config.jpeg_quality, optimize=True)
    return out.getvalue()
