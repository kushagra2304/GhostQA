"""Score GhostQA's findings against the BugShop answer key (plan Part 5.1).

Score an existing run:
    python benchmarks/score.py --run runs/<run-id> --bugs all
    python benchmarks/score.py --run runs/<run-id> --bugs none      # every finding is a false alarm

Run and score in one go (BugShop must be running with the matching BUGS setting):
    python benchmarks/score.py --explore --bugs all --url http://localhost:3000 --max-steps 100
    python benchmarks/score.py --tour --bugs all --url http://localhost:3000   # scripted, no LLM

Metrics
    recall       planted bugs found / planted bugs            (BUGS=all)
    precision    findings that match a planted bug / findings (BUGS=all)
    false alarms findings on the clean app                    (BUGS=none)
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ANSWER_KEY = ROOT / "benchmarks" / "bugshop" / "answer_key.yaml"


def _has(text: str | None, needle: str) -> bool:
    return needle.lower() in (text or "").lower()


def matches(bug: dict, f: dict) -> bool:
    """Does finding `f` report planted bug `bug`? Same detector + the bug's match hints."""
    if f["detector"] != bug["detector"]:
        return False
    m = bug.get("match") or {}
    if "url" in m and m["url"] != "*" and not fnmatch(f["page"], m["url"]):
        return False
    if "text" in m and not (_has(f.get("message"), m["text"]) or _has(f.get("description"), m["text"])):
        return False
    if "request" in m and not fnmatch(f.get("request") or "", m["request"]):
        return False
    if "status" in m and f.get("status") != m["status"]:
        return False
    if "href" in m and f.get("href") != m["href"]:
        return False
    if "src" in m and not (f.get("src") or "").endswith(m["src"]):
        return False
    for k in ("element", "field"):
        if k in m and not _has(f.get("element"), m[k]):
            return False
    if "min_ms" in m and (f.get("duration_ms") or 0) < m["min_ms"]:
        return False
    return True


def matches_security(bug: dict, f: dict) -> bool:
    if f.get("category") != "security" or f["detector"] != bug["type"]:
        return False
    m = bug.get("match") or {}
    if "element" in m and not _has(f.get("element"), m["element"]):
        return False
    text = " ".join(str(f.get(k) or "") for k in ("title", "description", "message"))
    return "text" not in m or _has(text, m["text"])


def score_security(findings: list[dict], sec_bugs: list[dict], bugs_on: bool) -> dict:
    sec = [f for f in findings if f.get("category") == "security"]
    if not bugs_on:
        return {"findings": len(sec), "false_alarms": len(sec), "false_alarm_titles": [f["title"] for f in sec]}
    found = {b["id"]: [f["id"] for f in sec if matches_security(b, f)] for b in sec_bugs}
    found = {k: v for k, v in found.items() if v}
    unmatched = [f"{f['id']} {f['title']}" for f in sec if not any(matches_security(b, f) for b in sec_bugs)]
    with_fixes = sum(1 for f in sec if len(f.get("fixes") or {}) == 4)
    return {
        "planted": len(sec_bugs),
        "found": len(found),
        "recall": round(len(found) / len(sec_bugs), 3),
        "findings": len(sec),
        "precision": round((len(sec) - len(unmatched)) / len(sec), 3) if sec else 1.0,
        "found_bugs": dict(sorted(found.items())),
        "missed_bugs": [f"{b['id']} {b['key']} ({b['type']})" for b in sec_bugs if b["id"] not in found],
        "unmatched_findings": unmatched,
        "findings_with_4_stack_fixes": with_fixes,
    }


def score(findings: list[dict], bugs: list[dict], bugs_on: bool) -> dict:
    findings = [f for f in findings if f.get("category", "bug") == "bug"]  # security is scored separately
    if not bugs_on:
        return {
            "bugs": "none",
            "findings": len(findings),
            "false_alarms": len(findings),
            "false_alarm_titles": [f"{f['id']} {f['title']}" for f in findings],
        }
    found: dict[str, list[str]] = {}
    unmatched = []
    for f in findings:
        hits = [b["id"] for b in bugs if matches(b, f)]
        for bug_id in hits:
            found.setdefault(bug_id, []).append(f["id"])
        if not hits:
            unmatched.append(f"{f['id']} {f['title']}")
    matched_findings = len(findings) - len(unmatched)
    return {
        "bugs": "all",
        "planted": len(bugs),
        "found": len(found),
        "recall": round(len(found) / len(bugs), 3),
        "findings": len(findings),
        "precision": round(matched_findings / len(findings), 3) if findings else 1.0,
        "found_bugs": dict(sorted(found.items())),
        "missed_bugs": [f"{b['id']} {b['key']} ({b['detector']})" for b in bugs if b["id"] not in found],
        "unmatched_findings": unmatched,
    }


def load_bugs() -> list[dict]:
    return yaml.safe_load(ANSWER_KEY.read_text(encoding="utf-8"))["bugs"]


def load_security_bugs() -> list[dict]:
    return yaml.safe_load(ANSWER_KEY.read_text(encoding="utf-8")).get("security_bugs", [])


def score_run(run_dir: Path, bugs_on: bool) -> dict:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    findings = json.loads((run_dir / "findings.json").read_text(encoding="utf-8"))
    result = score(findings, load_bugs(), bugs_on)
    if any(f.get("category") == "security" for f in findings) or run.get("security"):
        result["security"] = score_security(findings, load_security_bugs(), bugs_on)
    started = datetime.fromisoformat(run["started_at"])
    finished = datetime.fromisoformat(run["finished_at"]) if run.get("finished_at") else started
    result.update(
        run_id=run["run_id"],
        model=run["model"],
        steps=len(run["steps"]),
        stop_reason=run["stop_reason"],
        llm_cost_usd=round(run["llm_cost_usd"] + run.get("judge_cost_usd", 0.0), 4),
        minutes=round((finished - started).total_seconds() / 60, 1),
    )
    (run_dir / "score.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def print_result(r: dict) -> None:
    if "security" in r:
        print_security(r["security"], r["bugs"] == "all")
    print(
        f"\nRun {r['run_id']}  model {r['model']}  steps {r['steps']} ({r['stop_reason']})  "
        f"cost ${r['llm_cost_usd']:.4f}  time {r['minutes']} min"
    )
    if r["bugs"] == "none":
        print(f"Clean app: {r['false_alarms']} false alarm(s)")
        for t in r["false_alarm_titles"]:
            print(f"  FALSE ALARM  {t}")
        return
    print(
        f"Recall {r['found']}/{r['planted']} = {r['recall']:.0%}   Precision {r['precision']:.0%} "
        f"({r['findings']} findings)"
    )
    for bug_id, ids in r["found_bugs"].items():
        print(f"  FOUND   {bug_id}  <- {', '.join(ids)}")
    for b in r["missed_bugs"]:
        print(f"  MISSED  {b}")
    for t in r["unmatched_findings"]:
        print(f"  EXTRA   {t}")


RESULTS = ROOT / "benchmarks" / "results" / "runs.jsonl"


def record(result: dict) -> None:
    """Append every benchmark run to benchmarks/results/runs.jsonl (the history behind docs/evals.md)."""
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(result) + "\n")


def aggregate(results: list[dict]) -> dict:
    """Mean over runs (thresholds are checked against the mean)."""
    if len(results) == 1:
        return results[0]
    out = dict(results[-1])
    for k in ("recall", "precision", "false_alarms", "llm_cost_usd", "steps", "minutes"):
        vals = [r[k] for r in results if k in r]
        if vals:
            out[k] = statistics.mean(vals)
    return out


def print_aggregate(results: list[dict]) -> None:
    print(f"\n=== {len(results)} runs ===")
    for k in ("recall", "precision", "false_alarms", "steps", "llm_cost_usd", "minutes"):
        vals = [r[k] for r in results if k in r]
        if vals:
            spread = statistics.stdev(vals) if len(vals) > 1 else 0.0
            print(
                f"  {k:<14} mean {statistics.mean(vals):.3f}  spread (sd) {spread:.3f}  min {min(vals):.3f}  "
                f"max {max(vals):.3f}"
            )


def print_security(s: dict, bugs_on: bool) -> None:
    if not bugs_on:
        print(f"Security, clean app: {s['false_alarms']} false alarm(s)")
        for t in s["false_alarm_titles"]:
            print(f"  FALSE ALARM  {t}")
        return
    print(
        f"Security recall {s['found']}/{s['planted']} = {s['recall']:.0%}   precision {s['precision']:.0%}   "
        f"findings with fixes for all 4 stacks: {s['findings_with_4_stack_fixes']}/{s['findings']}"
    )
    for bug_id, ids in s["found_bugs"].items():
        print(f"  FOUND   {bug_id}  <- {', '.join(ids)}")
    for b in s["missed_bugs"]:
        print(f"  MISSED  {b}")
    for t in s["unmatched_findings"]:
        print(f"  EXTRA   {t}")


def bugshop_accounts():
    """BugShop's two seeded test accounts (lib/store.ts): user A owns order 1001, user B owns 1002."""
    from worker.security import Account

    return [
        Account("user A", "alice@bugshop.test", "password123"),
        Account("user B", "bob@bugshop.test", "password123"),
    ]


def run_explorer(
    url: str,
    *,
    tour: bool,
    max_steps: int,
    model: str | None,
    judge: bool,
    config: str | None = None,
    security: bool = False,
) -> Path:
    sys.path.insert(0, str(ROOT))
    from worker.agent.llm import LLMFormJudge, OpenRouterDecider
    from worker.agent.loop import Explorer, explore
    from worker.agent.runlog import new_run_id
    from worker.browser.session import BrowserSession
    from worker.config import Budget, LLMSettings

    runs = ROOT / "runs"
    from worker.agent.config import DEFAULT_CONFIG, preset

    if tour:
        sys.path.insert(0, str(ROOT / "benchmarks" / "bugshop"))
        from tour import TourDecider

        decider, form_judge = TourDecider(), None
    elif model == "crawler":
        from worker.agent.crawler import CrawlDecider

        decider, form_judge = CrawlDecider(), None
    else:
        decider = OpenRouterDecider(LLMSettings.from_env(model))
        form_judge = LLMFormJudge(decider) if judge else None
    run_id = new_run_id(url)
    with BrowserSession(url, record_dir=runs / run_id) as session:
        explorer = Explorer(
            session,
            decider,
            Budget(max_steps=max_steps),
            runs,
            judge=form_judge,
            run_id=run_id,
            config=preset(config or DEFAULT_CONFIG),
            security=security,
            accounts=bugshop_accounts() if security else None,
        )
        log = explore(url, explorer)
    print(f"{len(log.steps)} steps, stop: {log.stop_reason}, findings: {log.findings_count}")
    for note in log.security_notes:
        print(f"security note: {note}")
    return log.dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bugs", choices=["all", "none"], required=True, help="BUGS setting of the app scanned")
    parser.add_argument("--run", type=Path, help="score an existing run directory")
    parser.add_argument("--explore", action="store_true", help="run the agent first, then score")
    parser.add_argument("--tour", action="store_true", help="run the scripted tour (no LLM), then score")
    parser.add_argument("--url", default="http://localhost:3000")
    parser.add_argument("--max-steps", type=int, default=100)
    parser.add_argument("--model")
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--min-recall", type=float, help="exit 1 if recall is lower (BUGS=all)")
    parser.add_argument("--max-false-alarms", type=int, help="exit 1 if more false alarms (BUGS=none)")
    parser.add_argument("--config", help="agent config preset (see worker/agent/config.py)")
    parser.add_argument("--repeat", type=int, default=1, help="run N times and report mean and spread")
    parser.add_argument("--security", action="store_true", help="security mode: also score the SEC-xx issues")
    parser.add_argument("--min-security-recall", type=float, help="exit 1 if security recall is lower")
    args = parser.parse_args()

    if args.run:
        results = [score_run(args.run, args.bugs == "all")]
        print_result(results[0])
    elif args.explore or args.tour:
        results = []
        for i in range(args.repeat):
            if args.repeat > 1:
                print(f"\n=== run {i + 1} of {args.repeat} ===")
            run_dir = run_explorer(
                args.url,
                tour=args.tour,
                max_steps=args.max_steps,
                model=args.model,
                judge=not args.no_judge,
                config=args.config,
                security=args.security,
            )
            r = score_run(run_dir, args.bugs == "all")
            r["config"] = args.config or "default"
            record(r)
            print_result(r)
            results.append(r)
        if len(results) > 1:
            print_aggregate(results)
    else:
        parser.error("give --run DIR, --explore or --tour")
    result = aggregate(results)
    sec = result.get("security", {})
    if args.min_security_recall is not None and sec.get("recall", 0.0) < args.min_security_recall:
        return 1
    if args.max_false_alarms is not None and sec.get("false_alarms", 0) > args.max_false_alarms:
        return 1
    if args.min_recall is not None and result.get("recall", 1.0) < args.min_recall:
        return 1
    if args.max_false_alarms is not None and result.get("false_alarms", 0) > args.max_false_alarms:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
