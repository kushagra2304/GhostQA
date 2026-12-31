"""Benchmark the AI explorer on BugShop, a little each day if you use a free model.

    python benchmarks/ai_benchmark.py            # do as many runs as today's quota allows, then stop
    python benchmarks/ai_benchmark.py --status   # what is done, what is left (runs nothing)

Needs Docker (it starts BugShop) and OPENROUTER_API_KEY in .env. Run it again on another day and it carries on:
finished runs are kept in benchmarks/results/ai_benchmark.jsonl. The plan is 5 runs with every bug on (what does
it find?) and 2 runs on the clean shop (does it raise false alarms?).

Free models allow 50 requests a day, or 1,000 once the account has bought $10 of credits. One step is about one
request, so a run is 40 steps on the small quota and 100 steps otherwise. The two are never mixed: change the
model, the number of steps or the agent config and you start a separate series.

A run that breaks off (quota, model outage) is not counted, whatever it had found by then.

After each run the summary is written to docs/evals.md and apps/web/lib/ai-benchmark.json. The home page shows
the score once there are 3 runs with bugs and 1 clean run, good or bad.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks"))

RESULTS = ROOT / "benchmarks" / "results" / "ai_benchmark.jsonl"
SUMMARY = ROOT / "apps" / "web" / "lib" / "ai-benchmark.json"
EVALS = ROOT / "docs" / "evals.md"
START, END = "<!-- ai-benchmark:start -->", "<!-- ai-benchmark:end -->"

PLAN = ["all", "all", "none", "all", "all", "none", "all"]  # both kinds early, so a partial series is useful
MIN_BUG_RUNS, MIN_CLEAN_RUNS = 3, 1
SMALL_QUOTA_STEPS, FULL_STEPS = 40, 100
CALLS_PER_STEP = 1.15  # retries after a bad reply or a blocked repeat, and the form judge
COMPLETE = {"agent_done", "max_steps", "no_progress"}


# --- the series so far --------------------------------------------------------------------------


def load() -> list[dict]:
    if not RESULTS.exists():
        return []
    return [json.loads(line) for line in RESULTS.read_text(encoding="utf-8").splitlines() if line.strip()]


def series(rows: list[dict], model: str, steps: int, config: str) -> list[dict]:
    return [r for r in rows if (r["model"], r["max_steps"], r["config"]) == (model, steps, config)]


def next_mode(done: list[dict]) -> str | None:
    """Which kind of run comes next, or None when the plan is complete."""
    left = {m: sum(r["bugs"] == m for r in done) for m in ("all", "none")}
    for mode in PLAN:
        if left[mode] == 0:
            return mode
        left[mode] -= 1
    return None


def summarize(done: list[dict]) -> dict | None:
    """The numbers to publish, or None while there are too few runs."""
    bugs, clean = [r for r in done if r["bugs"] == "all"], [r for r in done if r["bugs"] == "none"]
    if len(bugs) < MIN_BUG_RUNS or len(clean) < MIN_CLEAN_RUNS:
        return None
    found = [r["found"] for r in bugs]
    return {
        "model": done[0]["model"],
        "maxSteps": done[0]["max_steps"],
        "bugRuns": len(bugs),
        "cleanRuns": len(clean),
        "planted": bugs[0]["planted"],
        "foundMean": round(statistics.mean(found), 1),
        "foundMin": min(found),
        "foundMax": max(found),
        "foundInAnyRun": len({b for r in bugs for b in r["found_bugs"]}),
        "precision": round(statistics.mean(r["precision"] for r in bugs), 3),
        "falseAlarms": sum(r["false_alarms"] for r in clean),
        "costPerRunUsd": round(statistics.mean(r["llm_cost_usd"] for r in done), 3),
        "updated": max(r["date"] for r in done),
    }


def markdown(done: list[dict], s: dict) -> str:
    cost = "$0 (free model)" if s["costPerRunUsd"] == 0 else f"${s['costPerRunUsd']:.2f}"
    lines = [
        f"Model `{s['model']}`, at most {s['maxSteps']} steps per run, last run {s['updated']}.",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Planted bugs found per run ({s['bugRuns']} runs) | mean {s['foundMean']:g} of {s['planted']} "
        f"(lowest {s['foundMin']}, highest {s['foundMax']}) |",
        f"| Found in at least one run | {s['foundInAnyRun']} of {s['planted']} |",
        f"| Precision | {s['precision']:.0%} |",
        f"| False alarms on the clean app ({s['cleanRuns']} run{'s' if s['cleanRuns'] > 1 else ''}) "
        f"| {s['falseAlarms']} |",
        f"| Cost per run | {cost} |",
        "| For comparison: the no-AI crawler | 10 of 20 |",
        "",
        "| Run | Bugs | Found | Extra findings | Steps | Stopped because |",
        "|---|---|---|---|---|---|",
    ]
    for r in done:
        on = r["bugs"] == "all"
        extra = len(r["unmatched_findings"]) if on else r["false_alarms"]
        found = f"{r['found']} of {r['planted']}" if on else "–"
        lines.append(
            f"| `{r['run_id']}` | {'on' if on else 'off'} | {found} | {extra} | {r['steps']} | {r['stop_reason']} |"
        )
    return "\n".join(lines)


def publish(done: list[dict], summary_path: Path = SUMMARY, evals_path: Path = EVALS) -> dict | None:
    s = summarize(done)
    if s is None:
        return None
    summary_path.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8", newline="\n")
    text = evals_path.read_text(encoding="utf-8")
    before, rest = text.split(START, 1)
    _, after = rest.split(END, 1)
    evals_path.write_text(f"{before}{START}\n{markdown(done, s)}\n{END}{after}", encoding="utf-8", newline="\n")
    return s


# --- today's quota ------------------------------------------------------------------------------


def free_quota(base_url: str, api_key: str) -> dict | None:
    """OpenRouter's count of free-model requests today: {used, limit, remaining}. None if it does not say."""
    request = urllib.request.Request(f"{base_url.rstrip('/')}/key", headers={"Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)["data"].get("free_model_daily_requests")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise SystemExit("OpenRouter rejected OPENROUTER_API_KEY. Check the key in .env.") from None
        return None
    except (OSError, KeyError, ValueError):
        return None


def calls_needed(steps: int) -> int:
    return math.ceil(steps * CALLS_PER_STEP)


def resets_at(now: datetime | None = None) -> str:
    """The quota counts per UTC day; say when that is on this computer's clock."""
    now = now or datetime.now(UTC)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return f"{midnight.astimezone():%A %H:%M}"


# --- BugShop ------------------------------------------------------------------------------------


def shop_mode(url: str) -> str | None:
    """ "all", "none", or None if BugShop does not answer. BUG-10 shows in the home page's HTML."""
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            html = response.read().decode("utf-8", "replace")
    except OSError:
        return None
    if "banner-winter.png" in html:
        return "all"
    return "none" if "banner.svg" in html else None


def start_shop(mode: str, url: str) -> None:
    """A fresh container each time: BugShop keeps accounts and orders in memory, and runs must not affect each other."""
    compose = ["docker", "compose", "-f", str(ROOT / "infra" / "docker-compose.yml")]
    try:
        subprocess.run(
            [*compose, "up", "-d", "--force-recreate", "--no-deps", "bugshop"],
            check=True,
            env={**os.environ, "BUGS": mode},
        )
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("Could not start BugShop with Docker. Is Docker Desktop running?") from None
    for _ in range(60):
        if shop_mode(url) == mode:
            return
        time.sleep(1)
    raise SystemExit(f"BugShop did not come up at {url} with BUGS={mode}.")


# --- one run ------------------------------------------------------------------------------------


def benchmark_run(url: str, mode: str, model: str, steps: int, config: str) -> dict:
    from score import run_explorer, score_run

    run_dir = run_explorer(url, tour=False, max_steps=steps, model=model, judge=True, config=config)
    result = score_run(run_dir, mode == "all")
    result.update(max_steps=steps, config=config, date=datetime.now(UTC).date().isoformat())
    return result


def print_status(done: list[dict], model: str, steps: int) -> None:
    bugs = [r["found"] for r in done if r["bugs"] == "all"]
    clean = [r["false_alarms"] for r in done if r["bugs"] == "none"]
    print(f"\n{model}, {steps} steps per run")
    print(f"  bugs on:    {len(bugs)} of {PLAN.count('all')} runs   found per run: {bugs or '-'}")
    print(f"  clean shop: {len(clean)} of {PLAN.count('none')} runs   false alarms: {clean or '-'}")


def main(argv: list[str] | None = None) -> int:
    from worker.agent.config import DEFAULT_CONFIG
    from worker.config import LLMSettings

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--status", action="store_true", help="show progress and stop")
    parser.add_argument("--model", help="OpenRouter model id (default: GHOSTQA_MODEL, or the free NVIDIA model)")
    parser.add_argument("--max-steps", type=int, help="steps per run (default: 40 or 100, by quota)")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="agent config preset")
    parser.add_argument("--url", default="http://localhost:3000", help="where BugShop answers")
    args = parser.parse_args(argv)

    settings = LLMSettings.from_env(args.model)
    if not settings.api_key:
        raise SystemExit("OPENROUTER_API_KEY is not set. Put it in .env in the repository root.")
    free = settings.model.endswith(":free")
    quota = free_quota(settings.base_url, settings.api_key) if free else None
    small = free and (quota is None or quota["limit"] < calls_needed(FULL_STEPS))
    steps = args.max_steps or (SMALL_QUOTA_STEPS if small else FULL_STEPS)

    def current() -> list[dict]:
        return series(load(), settings.model, steps, args.config)

    print_status(current(), settings.model, steps)
    if quota:
        print(f"  free requests left today: {quota['remaining']} of {quota['limit']}")
    if args.status:
        return 0

    while (mode := next_mode(current())) is not None:
        if free:
            quota = free_quota(settings.base_url, settings.api_key)
            if quota and quota["remaining"] < calls_needed(steps):
                print(
                    f"\nA run needs about {calls_needed(steps)} requests and {quota['remaining']} are left today. "
                    f"Run this again after {resets_at()}."
                )
                break
        print(f"\n=== {'Bugs on' if mode == 'all' else 'Clean shop'}, up to {steps} steps ===")
        start_shop(mode, args.url)
        result = benchmark_run(args.url, mode, settings.model, steps, args.config)
        if result["stop_reason"] not in COMPLETE:
            print(f"\nThis run stopped early ({result['stop_reason']}), so it does not count. Run this again later.")
            return 1
        RESULTS.parent.mkdir(parents=True, exist_ok=True)
        with RESULTS.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(result) + "\n")
        if publish(current()):
            print("Updated docs/evals.md and the home page's numbers. Commit them when you are happy.")
        print_status(current(), settings.model, steps)
        if mode == "all":
            print(f"  to show this run on the replay page: python benchmarks/publish_replay.py runs/{result['run_id']}")
    else:
        print("\nThe plan is complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
