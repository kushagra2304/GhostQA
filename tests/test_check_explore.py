import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_explore", Path(__file__).parents[1] / "benchmarks" / "bugshop" / "check_explore.py"
)
check_explore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_explore)


def step(index, url="http://localhost:3000/", requests=(), outcome="page content changed"):
    return {"index": index, "url": url, "requests": list(requests), "outcome": outcome}


def run(steps, cost=0.1, repeats=1):
    return {"steps": steps, "llm_cost_usd": cost, "max_repeats_on_one_state": repeats}


GOOD = [
    step(3, requests=["POST /api/auth/signup -> 201"]),
    step(9, requests=["POST /api/auth/login -> 200"]),
    step(14, requests=["GET /api/search?q=bag -> pending"]),
    step(20, requests=["POST /api/cart -> 200"]),
    step(24, url="http://localhost:3000/checkout"),
]


def test_all_milestones_met():
    ok, lines = check_explore.check(run(GOOD), max_steps=100, max_cost=0.5, max_repeats=2)
    assert ok, lines


def test_failed_signup_does_not_count():
    steps = [step(3, requests=["POST /api/auth/signup -> 400"])] + GOOD[1:]
    ok, lines = check_explore.check(run(steps), 100, 0.5, 2)
    assert not ok
    assert any(line.startswith("FAIL  signed up") for line in lines)


def test_cost_and_loops_are_enforced():
    assert not check_explore.check(run(GOOD, cost=0.51), 100, 0.5, 2)[0]
    assert not check_explore.check(run(GOOD, repeats=3), 100, 0.5, 2)[0]


def test_milestone_after_the_step_limit_fails():
    late = GOOD[:-1] + [step(130, url="http://localhost:3000/checkout")]
    assert not check_explore.check(run(late), 100, 0.5, 2)[0]
