"""Phase 5 knobs: what the model sees under each config."""

import io

import pytest
from PIL import Image

from worker.agent.actions import Action
from worker.agent.config import DEFAULT_CONFIG, PRESETS, AgentConfig, prepare_screenshot, preset
from worker.agent.memory import Memory
from worker.agent.prompts import FakeData, select_elements, user_message
from worker.browser.elements import Element, PageSummary
from worker.browser.session import Observation


def jpeg(w=1280, h=800) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 100, 50)).save(out, format="JPEG", quality=55)
    return out.getvalue()


def test_baseline_sends_the_original_screenshot():
    shot = jpeg()
    assert prepare_screenshot(shot, preset("baseline")) is shot


def test_small_screenshot_is_half_width_and_smaller():
    small = prepare_screenshot(jpeg(), preset("small_screenshot"))
    assert Image.open(io.BytesIO(small)).size == (640, 400)
    assert prepare_screenshot(jpeg(), preset("no_screenshot")) is None
    assert prepare_screenshot(b"", preset("lean")) is None


def elements(n, in_view=10):
    return [
        Element(id=i, tag="a", role="link", name=f"Link number {i} " + "x" * 50, in_viewport=i <= in_view)
        for i in range(1, n + 1)
    ]


def test_compact_selection_prefers_on_screen_elements_and_keeps_order():
    cfg = AgentConfig(max_elements=12, compact_elements=True)
    chosen = select_elements(elements(30, in_view=10), cfg)
    assert len(chosen) == 12 and [e.id for e in chosen] == sorted(e.id for e in chosen)
    assert {e.id for e in chosen} >= set(range(1, 11))
    assert select_elements(elements(5), cfg) == elements(5)


def prompt(cfg):
    memory = Memory()
    obs = Observation(
        url="http://s/a",
        summary=PageSummary(title="T", text="y" * 1000),
        elements=elements(60),
        screenshot=b"",
        fingerprint="f",
    )
    state = memory.visit(obs)
    for i in range(15):
        memory.record(i, state, obs, Action(action="scroll", text="down", reason="r"), "ok")
        memory.pages[f"/page-{i}"] += 1
    data = FakeData(name="n", email="e@x.test", password="p")
    return user_message(
        goal="g", data=data, memory=memory, state=state, obs=obs, step=1, max_steps=10, last_outcome=None, config=cfg
    )


def test_compact_text_is_shorter_and_bounded():
    base, lean = prompt(preset("baseline")), prompt(preset("lean"))
    assert len(lean) < len(base) * 0.75
    assert lean.count("\n  ") <= 6 + 1  # recent steps listed
    assert "... and" in lean and "below fold" not in lean
    assert "y" * 201 not in lean


def test_presets_and_default():
    assert DEFAULT_CONFIG in PRESETS and PRESETS["baseline"] == AgentConfig()
    with pytest.raises(KeyError):
        preset("nope")
    assert preset("lean", max_elements=10).max_elements == 10


def test_lean_shrinks_real_bugshop_screens():
    """On the captured BugShop screens (benchmarks/fixtures), lean must stay much smaller than baseline
    while keeping every on-screen element the baseline shows. Guards the Phase 5 saving without an LLM."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[1] / "benchmarks"))
    try:
        from fixed_eval import load_fixtures, render

        fixtures = load_fixtures(None)
    except Exception as e:  # fixtures from an older code version: re-capture with fixed_eval.py capture
        pytest.skip(f"fixtures not loadable: {e}")
    if not fixtures:
        pytest.skip("no fixtures captured")
    base_size = lean_size = 0
    for _, snap, shot in fixtures:
        p_base, i_base = render(snap, shot, preset("baseline"))
        p_lean, i_lean = render(snap, shot, preset("lean"))
        base_size += len(p_base) + len(i_base or b"")
        lean_size += len(p_lean) + len(i_lean or b"")
        on_screen = {e.id for e in snap["obs"].elements if e.in_viewport}
        assert on_screen <= {e.id for e in select_elements(snap["obs"].elements, preset("lean"))}
    assert lean_size < base_size * 0.75
