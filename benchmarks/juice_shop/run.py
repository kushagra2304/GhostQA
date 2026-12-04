"""Run GhostQA's security mode against OWASP Juice Shop and record what it found.

    docker compose -f benchmarks/juice_shop/docker-compose.yml up -d   # fresh Juice Shop on :3300
    python benchmarks/juice_shop/run.py

Exploration uses the no-AI crawler (free, repeatable); the security checks do not depend on
the explorer except for the pages it saw. Two of Juice Shop's built-in users are the test
accounts: jim (user A) and bender (user B).

Juice Shop tracks its own "challenges" (known vulnerabilities). Comparing the solved list
before and after the run shows which ones GhostQA's requests actually triggered, an
independent check on top of our own findings. The written scorecard is docs/benchmarks.md.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

ACCOUNTS = [
    ("user A", "jim@juice-sh.op", "ncc-1701"),
    ("user B", "bender@juice-sh.op", "OhG0dPlease1nsertLiquor!"),
]
# Solved simply because GhostQA logs in with the account it was given: not a finding.
SOLVED_BY_TEST_LOGIN = {"Login Jim", "Login Bender"}
RESULTS = ROOT / "benchmarks" / "results" / "juice_shop.jsonl"


def challenges(url: str) -> list[dict]:
    with urllib.request.urlopen(f"{url}/api/Challenges/", timeout=10) as res:
        return json.load(res)["data"]


def version(url: str) -> str:
    with urllib.request.urlopen(f"{url}/rest/admin/application-version", timeout=10) as res:
        return json.load(res)["version"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:3300")
    parser.add_argument("--max-steps", type=int, default=60)
    args = parser.parse_args()
    url = args.url.rstrip("/")

    from worker.agent.crawler import CrawlDecider
    from worker.agent.loop import Explorer, explore
    from worker.agent.runlog import new_run_id
    from worker.browser.session import BrowserSession
    from worker.config import Budget
    from worker.security import Account

    before = {c["name"] for c in challenges(url) if c["solved"]}
    runs = ROOT / "runs"
    run_id = new_run_id(url)
    with BrowserSession(url, record_dir=runs / run_id) as session:
        explorer = Explorer(
            session,
            CrawlDecider(),
            Budget(max_steps=args.max_steps),
            runs,
            run_id=run_id,
            check_mobile=False,
            security=True,
            accounts=[Account(*a) for a in ACCOUNTS],
        )
        log = explore(url, explorer)
        requests_sent = session.request_count

    all_challenges = challenges(url)
    solved = [
        {"name": c["name"], "category": c["category"]}
        for c in all_challenges
        if c["solved"] and c["name"] not in before and c["name"] not in SOLVED_BY_TEST_LOGIN
    ]
    findings = json.loads((log.dir / "findings.json").read_text(encoding="utf-8"))
    security = [f for f in findings if f.get("category") == "security"]
    result = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "juice_shop_version": version(url),
        "run": log.run_id,
        "steps": len(log.steps),
        "pages": len(log.pages_visited),
        "requests_to_target": requests_sent,
        "security_findings": [
            {"id": f["id"], "type": f["detector"], "severity": f["severity"], "title": f["title"]} for f in security
        ],
        "qa_findings": len(findings) - len(security),
        "challenges_total": len(all_challenges),
        "challenges_solved_by_run": solved,
        "notes": log.security_notes,
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(result) + "\n")

    print(
        f"\nJuice Shop {result['juice_shop_version']}: {result['steps']} steps, {result['pages']} pages, "
        f"{requests_sent} requests to the target"
    )
    print(f"Security findings: {len(security)}  ({dict(Counter(f['detector'] for f in security))})")
    for f in security:
        print(f"  {f['severity']:<8} {f['detector']:<18} {f['title']}")
    print(f"Juice Shop challenges triggered by the run: {len(solved)}")
    for c in solved:
        print(f"  [{c['category']}] {c['name']}")
    for note in log.security_notes:
        print(f"note: {note}")
    print(f"\nrun log: {log.dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
