"""Turn a recorded AI run into the public replay page (/replay on the dashboard).

    python benchmarks/publish_replay.py runs/<run-id>                  # the whole run
    python benchmarks/publish_replay.py runs/<run-id> --steps 2-41     # part of it (the page says so)

Writes apps/web/lib/replay.json and one small picture per step to apps/web/public/replay/. Commit both.
The page is static, so it needs no server and no AI quota. Only publish runs of BugShop or of your own test
sites: the pictures show whatever the browser saw.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps" / "web"
WIDTH = 1100


def label(step: dict) -> str:
    """'button "Add to cart"' -> 'Add to cart'."""
    element = step.get("element") or ""
    parts = element.split('"')
    name = (parts[1] if len(parts) > 2 else element).strip()
    name = re.sub(r"\s*[$€£₹]\d[\d.,]*.*$", "", name)  # "Canvas Bag $64.00Sale" -> "Canvas Bag"
    return re.sub(r"(?<=[a-z])\d+$", "", name)  # a counter glued to a link: "Cart1" -> "Cart"


def describe(step: dict) -> str:
    """One action in plain words."""
    a, name = step["action"], label(step)
    text = a.get("text") or ""
    match a["action"]:
        case "click":
            return f"Click “{name}”"
        case "type":
            hidden = "password" in name.lower() or "(password" in (step.get("element") or "")
            return f"Type {'the test password' if hidden else f'“{text}”'} into “{name}”"
        case "select":
            return f"Choose “{text}” in “{name}”"
        case "press":
            return f"Press {text or 'Enter'}"
        case "scroll":
            return f"Scroll {text or 'down'}"
        case "navigate":
            return f"Go to {a.get('url') or '/'}"
        case "back":
            return "Go back"
    return "Finish"


def select(steps: list[dict], span: str | None) -> list[dict]:
    if not span:
        return steps
    first, _, last = span.partition("-")
    lo, hi = int(first), int(last or first)
    chosen = [s for s in steps if lo <= s["index"] <= hi]
    if not chosen:
        raise SystemExit(f"No steps in {span}: the run has steps 1-{steps[-1]['index']}.")
    return chosen


def build(run: dict, steps: list[dict], has_findings: bool) -> dict:
    return {
        "model": run["model"],
        "recorded": run["started_at"][:10],
        "totalSteps": len(run["steps"]),
        "firstStep": steps[0]["index"],
        "lastStep": steps[-1]["index"],
        "checkedForBugs": has_findings,
        "steps": [
            {
                "index": s["index"],
                "page": urlparse(s["url"]).path or "/",
                "action": describe(s),
                "reason": s["action"].get("reason") or "",
                "result": s["outcome"],
                "found": s.get("new_findings") or [],
            }
            for s in steps
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path, help="run directory, e.g. runs/20261202-214119-localhost-3000")
    parser.add_argument("--steps", help="only these steps, e.g. 2-41")
    parser.add_argument("--web", type=Path, default=WEB, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    from PIL import Image

    run = json.loads((args.run / "run.json").read_text(encoding="utf-8"))
    if run["model"] in ("crawler", "scripted-tour", "scripted"):
        raise SystemExit(f"This run used {run['model']}, not an AI model. The replay page is for AI runs.")
    # A step is recorded before its action runs, so its picture is what the AI saw when it decided.
    steps = select([s for s in run["steps"] if s.get("screenshot")], args.steps)
    data = build(run, steps, (args.run / "findings.json").exists())

    pictures = args.web / "public" / "replay"
    pictures.mkdir(parents=True, exist_ok=True)
    for old in pictures.glob("step-*.webp"):
        old.unlink()
    for s in steps:
        with Image.open(args.run / s["screenshot"]) as im:
            im = im.convert("RGB")
            im = im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.LANCZOS)
            data.setdefault("width", im.width)
            data.setdefault("height", im.height)
            im.save(pictures / f"step-{s['index']:03}.webp", quality=72, method=6)
    out = args.web / "lib" / "replay.json"
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    size = sum(p.stat().st_size for p in pictures.glob("step-*.webp"))
    print(f"Published steps {data['firstStep']}-{data['lastStep']} of {data['totalSteps']} ({size / 1e6:.1f} MB).")
    print("See it: npm run dev in apps/web, then http://localhost:3200/replay")
    return 0


if __name__ == "__main__":
    sys.exit(main())
