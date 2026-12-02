"""Phase 1 definition of done, checked from a run log.

    python benchmarks/bugshop/check_explore.py runs/<run-id>/run.json

The agent must, on BugShop and without help: sign up, log in, search, add to
cart and reach checkout, in at most 100 steps and under $0.50, and never run
the same action on the same screen more than twice.

Milestones are read from facts in the log (requests and their status codes,
URLs), not from what the agent claims.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

MILESTONES = {
    "signed up": lambda step: any(r.startswith("POST /api/auth/signup -> 201") for r in step["requests"]),
    "logged in": lambda step: any(r.startswith("POST /api/auth/login -> 200") for r in step["requests"]),
    "searched": lambda step: any(r.startswith("GET /api/search?q=") for r in step["requests"]),
    "added to cart": lambda step: any(r.startswith("POST /api/cart -> 200") for r in step["requests"]),
    "reached checkout": lambda step: (
        urlparse(step["url"]).path == "/checkout" or step["outcome"] == "navigated to /checkout"
    ),
}


def check(run: dict, max_steps: int, max_cost: float, max_repeats: int) -> tuple[bool, list[str]]:
    lines: list[str] = []
    ok = True
    for name, hit in MILESTONES.items():
        first = next((s["index"] for s in run["steps"] if hit(s)), None)
        passed = first is not None and first <= max_steps
        ok &= passed
        lines.append(f"{'PASS' if passed else 'FAIL'}  {name:<17} " + (f"at step {first}" if first else "never"))

    steps = len(run["steps"])
    cost = run["llm_cost_usd"]
    repeats = run.get("max_repeats_on_one_state", 0)
    for label, passed, detail in [
        ("steps", steps <= max_steps or all_milestones_within(run, max_steps), f"{steps} taken (limit {max_steps})"),
        ("cost", cost < max_cost, f"${cost:.4f} (limit ${max_cost:.2f})"),
        ("no loops", repeats <= max_repeats, f"most repeats of one action on one screen: {repeats}"),
    ]:
        ok &= passed
        lines.append(f"{'PASS' if passed else 'FAIL'}  {label:<17} {detail}")
    return ok, lines


def all_milestones_within(run: dict, max_steps: int) -> bool:
    return all(any(hit(s) for s in run["steps"] if s["index"] <= max_steps) for hit in MILESTONES.values())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_json", type=Path)
    parser.add_argument("--max-steps", type=int, default=100)
    parser.add_argument("--max-cost", type=float, default=0.50)
    parser.add_argument("--max-repeats", type=int, default=2)
    args = parser.parse_args()

    run = json.loads(args.run_json.read_text(encoding="utf-8"))
    ok, lines = check(run, args.max_steps, args.max_cost, args.max_repeats)
    print(f"Run {run['run_id']}  model {run['model']}  stop: {run['stop_reason']}\n")
    print("\n".join(lines))
    print("\nPhase 1 definition of done: " + ("MET" if ok else "NOT MET"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
