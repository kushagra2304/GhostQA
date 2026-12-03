"""Fixed-input eval: same observations, different agent configs.

Exploring is random, so comparing two configs by running the agent twice mixes
up "the config changed" with "the agent wandered differently". Here every
config gets the *identical* inputs (real BugShop screens captured once), and we
compare what changes: tokens per step (from the provider's usage report),
latency, and whether the decision is still good.

    python benchmarks/fixed_eval.py capture --url http://localhost:3000     # no model calls
    python benchmarks/fixed_eval.py run --configs baseline small_screenshot no_screenshot compact_text --limit 8
    python benchmarks/fixed_eval.py report

A decision counts as useful if it is valid, targets an element that is on the
screen, is not an action the memory says was already tried here, and is not
"done" (quitting early). Agreement = same action on the same element/URL as
the baseline config made for that screen.
"""

from __future__ import annotations

import argparse
import json
import pickle
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks" / "bugshop"))

FIXTURES = ROOT / "benchmarks" / "fixtures" / "observations"
RESULTS = ROOT / "benchmarks" / "results" / "fixed_eval.jsonl"


# --- capture ------------------------------------------------------------------------------


def capture(url: str) -> None:
    from tour import TourDecider

    from worker.agent.loop import Explorer
    from worker.agent.memory import page_key
    from worker.browser.session import BrowserSession
    from worker.config import Budget

    FIXTURES.mkdir(parents=True, exist_ok=True)
    for old in FIXTURES.glob("obs-*"):
        old.unlink()
    seen: set[str] = set()
    saved = 0

    def on_decide(step, obs, state, memory, last_outcome):
        nonlocal saved
        key = page_key(obs.url).split("?")[0]
        if key in seen or not obs.elements:
            return
        seen.add(key)
        saved += 1
        name = f"obs-{saved:02d}"
        (FIXTURES / f"{name}.jpg").write_bytes(obs.screenshot)
        snapshot = {
            "step": step,
            "obs": obs,
            "state": state,
            "memory": memory,
            "last_outcome": last_outcome,
            "data": explorer.data,
            "goal": explorer.goal,
            "max_steps": explorer.budget.max_steps,
        }
        snapshot["obs"] = type(obs)(
            url=obs.url, summary=obs.summary, elements=obs.elements, screenshot=b"", fingerprint=obs.fingerprint
        )
        (FIXTURES / f"{name}.pkl").write_bytes(pickle.dumps(snapshot))
        print(f"  {name}: step {step} {key} ({len(obs.elements)} elements)")

    with BrowserSession(url) as session:
        explorer = Explorer(
            session, TourDecider(), Budget(max_steps=60), ROOT / "runs", detect=False, on_decide=on_decide
        )
        explorer.run()
    print(f"captured {saved} distinct screens into {FIXTURES.relative_to(ROOT)}")


def load_fixtures(limit: int | None) -> list[tuple[str, dict, bytes]]:
    out = []
    for pkl in sorted(FIXTURES.glob("obs-*.pkl"))[:limit]:
        snap = pickle.loads(pkl.read_bytes())
        out.append((pkl.stem, snap, pkl.with_suffix(".jpg").read_bytes()))
    return out


# --- run ----------------------------------------------------------------------------------


def render(snap: dict, shot: bytes, config):
    from worker.agent.config import prepare_screenshot
    from worker.agent.prompts import user_message

    prompt = user_message(
        goal=snap["goal"],
        data=snap["data"],
        memory=snap["memory"],
        state=snap["state"],
        obs=snap["obs"],
        step=snap["step"],
        max_steps=snap["max_steps"],
        last_outcome=snap["last_outcome"],
        config=config,
    )
    return prompt, prepare_screenshot(shot, config)


def target(action) -> str:
    return f"{action.action}:{action.element_id if action.element_id is not None else action.url or action.text}"


def judge(action, snap: dict) -> dict:
    obs, memory, state = snap["obs"], snap["memory"], snap["state"]
    needs_element = action.action in ("click", "type", "select")
    on_screen = not needs_element or obs.element(action.element_id) is not None
    fresh = memory.allows(state, action) and memory.times_tried(state, action) == 0
    return {
        "on_screen": on_screen,
        "fresh": fresh,
        "not_done": action.action != "done",
        "useful": on_screen and fresh and action.action != "done",
    }


def run(config_names: list[str], limit: int, model: str | None, batch: str | None = None) -> None:
    from worker.agent.config import preset
    from worker.agent.llm import DecisionError, OpenRouterDecider
    from worker.agent.prompts import SYSTEM_PROMPT
    from worker.config import LLMSettings

    decider = OpenRouterDecider(LLMSettings.from_env(model))
    fixtures = load_fixtures(limit)
    batch = batch or datetime.now(UTC).strftime("%Y%m%d-%H%M%S")  # pass --batch to add configs to an earlier batch
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    print(f"{len(fixtures)} screens x {len(config_names)} configs with {decider.model}")
    # Screens outer, configs inner: if the daily cap stops us, every config has data for the same screens.
    for name, snap, shot in fixtures:
        for cname in config_names:
            config = preset(cname)
            prompt, image = render(snap, shot, config)
            row = {
                "batch": batch,
                "model": decider.model,
                "config": cname,
                "screen": name,
                "url": snap["obs"].url,
                "prompt_chars": len(prompt),
                "image_bytes": len(image or b""),
            }
            t0 = time.monotonic()
            try:
                d = decider.decide(SYSTEM_PROMPT, prompt, image)
                row.update(
                    ok=True,
                    input_tokens=d.input_tokens,
                    output_tokens=d.output_tokens,
                    attempts=d.attempts,
                    action=d.action.model_dump(),
                    target=target(d.action),
                    **judge(d.action, snap),
                )
            except DecisionError as e:
                row.update(ok=False, error=str(e)[:200], useful=False)
            except Exception as e:  # rate limit etc.: record and stop
                row.update(ok=False, error=f"{type(e).__name__}: {str(e)[:160]}", useful=False)
                _append(row)
                print(f"  stopped: {row['error']}")
                return
            row["latency_s"] = round(time.monotonic() - t0, 2)
            _append(row)
            print(
                f"  {name} {cname:<17} in={row.get('input_tokens', '-'):>5} "
                f"{'useful' if row.get('useful') else 'NOT useful'} {row.get('target', row.get('error'))}"
            )


def _append(row: dict) -> None:
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


# --- report -------------------------------------------------------------------------------


def report(batch: str | None) -> str:
    rows = [json.loads(line) for line in RESULTS.read_text(encoding="utf-8").splitlines() if line.strip()]
    batch = batch or rows[-1]["batch"]
    rows = [r for r in rows if r["batch"] == batch]
    screens_by_config: dict[str, set] = {}
    for r in rows:
        if r.get("ok"):
            screens_by_config.setdefault(r["config"], set()).add(r["screen"])
    common = set.intersection(*screens_by_config.values()) if screens_by_config else set()
    base = {r["screen"]: r for r in rows if r["config"] == "baseline" and r.get("ok")}
    lines = [
        f"Batch `{batch}`, model `{rows[0]['model']}`, {len(common)} screens answered by every config.",
        "",
        "| Config | Input tokens / step | vs baseline | Output tokens | Latency (s) | Useful decisions | "
        "Same choice as baseline |",
        "|---|---|---|---|---|---|---|",
    ]
    base_in = None
    for cname in dict.fromkeys(r["config"] for r in rows):
        rs = [r for r in rows if r["config"] == cname and r["screen"] in common and r.get("ok")]
        if not rs:
            continue
        tin = [r["input_tokens"] for r in rs]
        mean_in = statistics.mean(tin)
        base_in = base_in or (mean_in if cname == "baseline" else None)
        delta = f"{(mean_in / base_in - 1) * 100:+.0f}%" if base_in else "-"
        spread = f" ± {statistics.stdev(tin):.0f}" if len(tin) > 1 else ""
        agree = [r["target"] == base[r["screen"]]["target"] for r in rs if r["screen"] in base]
        lines.append(
            f"| {cname} | {mean_in:,.0f}{spread} | {delta} | {statistics.mean(r['output_tokens'] for r in rs):.0f} | "
            f"{statistics.mean(r['latency_s'] for r in rs):.1f} | {sum(r['useful'] for r in rs)}/{len(rs)} | "
            + (f"{sum(agree)}/{len(agree)}" if cname != "baseline" else "-")
            + " |"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--url", default="http://localhost:3000")
    r = sub.add_parser("run")
    r.add_argument("--configs", nargs="+", default=["baseline", "small_screenshot", "no_screenshot", "compact_text"])
    r.add_argument("--limit", type=int, default=8)
    r.add_argument("--model")
    r.add_argument("--batch", help="add results to an existing batch")
    p = sub.add_parser("report")
    p.add_argument("--batch")
    args = parser.parse_args()
    if args.cmd == "capture":
        capture(args.url)
    elif args.cmd == "run":
        run(args.configs, args.limit, args.model, args.batch)
        print()
        print(report(args.batch))
    else:
        print(report(args.batch))
    return 0


if __name__ == "__main__":
    sys.exit(main())
