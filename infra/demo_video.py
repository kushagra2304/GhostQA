"""Record the launch demo: a 60-90 s video and a GIF of the live view.

    python infra/demo_video.py --out demo-recording/

Needs the stack with the demo on (infra/docker-compose.yml, BUGS=all) and the dashboard on :3200.
Scenes, as a visitor sees them:
  1. the home page, then the demo page -> "Run demo scan"
  2. live view: the agent's screen, actions and problems appearing   (also saved as a GIF)
  3. a finished report -> one finding: screenshot, steps to reproduce, fix
  4. the security report -> broken access control (IDOR) with the evidence
  5. the benchmark numbers
Captions are drawn on the page, so the video needs no sound.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import time
from pathlib import Path

import httpx
from PIL import Image
from playwright.sync_api import sync_playwright

DASHBOARD = "http://localhost:3200"
API = "http://localhost:8100"
SIZE = {"width": 1280, "height": 800}

CAPTION_JS = """(text) => {
  let el = document.getElementById('ghostqa-caption');
  if (!el) {
    el = document.createElement('div');
    el.id = 'ghostqa-caption';
    el.style.cssText = 'position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:99999;' +
      'max-width:900px;padding:12px 22px;border-radius:8px;background:rgba(20,20,20,.94);color:#fff;' +
      'font:600 20px/1.35 system-ui,sans-serif;text-align:center;box-shadow:0 8px 30px rgba(0,0,0,.25)';
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.style.display = text ? 'block' : 'none';
}"""

ROWS = [
    ("BugShop, 20 planted bugs", "20 / 20 found, 0 false alarms"),
    ("BugShop, 11 planted security holes", "11 / 11 found, IDOR in 5 / 5 runs"),
    ("OWASP Juice Shop", "5 of 16 categories, 0 false alarms"),
    ("Agent cost per step", "36% fewer tokens, same decisions"),
]
ROW = '<tr><td style="padding:10px 0;color:#a3a3a3">{}</td><td><b>{}</b></td></tr>'

END_CARD = """<!doctype html><html><body style="margin:0;height:100vh;display:flex;align-items:center;
justify-content:center;background:#0d0d0d;color:#fff;font-family:system-ui,sans-serif">
<div style="max-width:980px">
  <div style="font-size:44px;font-weight:800;margin-bottom:8px">GhostQA</div>
  <div style="font-size:22px;color:#d4d4d4;margin-bottom:36px">An AI agent that tests web apps like a real user,
  and reports bugs and security holes with proof and fixes.</div>
  <table style="font-size:22px;border-collapse:collapse;width:100%">{rows}</table>
  <div style="margin-top:40px;font-size:20px;color:#a3a3a3">github.com/kushagra2304/GhostQA</div>
</div></body></html>""".replace("{rows}", "".join(ROW.format(a, b) for a, b in ROWS))


def finished_demo_run(mode: str, timeout_s: int = 600) -> tuple[str, str]:
    """Start (or join) a demo scan through the API and wait for it to finish."""
    out = httpx.post(f"{API}/demo/scan", json={"mode": mode}, timeout=30).json()
    headers = {"Authorization": f"Bearer {out['token']}"}
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        run = httpx.get(f"{API}/runs/{out['run_id']}", headers=headers, timeout=30).json()
        if run["status"] in ("done", "failed", "stopped"):
            print(f"  {mode} demo run {run['id'][:8]}: {run['status']}, {run['findings_count']} findings")
            return out["run_id"], out["token"]
        time.sleep(3)
    raise SystemExit(f"{mode} demo scan did not finish in {timeout_s}s")


def pick(findings: list[dict], *types: str) -> dict:
    for t in types:
        for f in findings:
            if f["type"] == t:
                return f
    return findings[0]


def cut(video: Path, start: float, end: float) -> None:
    """Leave out the seconds between `start` and `end` (the wait for the first screen). Needs ffmpeg."""
    if end - start < 1 or not shutil.which("ffmpeg"):
        return
    short = video.with_name("cut.webm")
    keep = f"select='not(between(t,{start:.2f},{end:.2f}))',setpts=N/FRAME_RATE/TB"
    encode = ["-c:v", "libvpx-vp9", "-crf", "34", "-b:v", "0", "-row-mt", "1"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vf", keep, *encode, short], check=True)
    short.replace(video)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--live-seconds", type=int, default=30)
    args = parser.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    print("0. Finished scans to show (a QA report and a security report)")
    qa_run, token = finished_demo_run("qa")
    sec_run, _ = finished_demo_run("security")
    headers = {"Authorization": f"Bearer {token}"}
    qa_findings = httpx.get(f"{API}/runs/{qa_run}/findings", headers=headers).json()
    sec_findings = httpx.get(f"{API}/runs/{sec_run}/findings", headers=headers).json()
    qa_pick = pick(qa_findings, "console_error", "broken_link", "failed_request")
    idor = pick(sec_findings, "idor")

    frames: list[Image.Image] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport=SIZE, record_video_dir=str(out / "raw"), record_video_size=SIZE)
        ctx.set_default_timeout(20_000)
        page = ctx.new_page()
        recording_since = time.time()

        def caption(text: str, hold: float = 0) -> None:
            page.evaluate(CAPTION_JS, text)
            if hold:
                page.wait_for_timeout(int(hold * 1000))

        print("1. The home page and the demo page")
        page.goto(DASHBOARD)
        page.wait_for_timeout(1500)
        caption("GhostQA finds the bugs in a web app before its customers do", 9)
        page.evaluate("document.querySelector('#story').scrollIntoView({behavior: 'smooth', block: 'start'})")
        caption("An AI agent looks at each page and decides what to try next", 4)
        page.goto(f"{DASHBOARD}/demo")
        page.get_by_role("button", name="Run demo scan", exact=True).wait_for()
        caption("Anyone can try it: GhostQA scans BugShop, a shop with 20 planted bugs", 3.5)
        page.get_by_role("button", name="Run demo scan", exact=True).click()

        print("2. Live view")
        page.wait_for_url("**/runs/*")
        caption("It opens the site in a real browser and explores it like a user", 0.5)
        wait_from = time.time() - recording_since + 2.5
        page.get_by_alt_text("What the GhostQA browser sees right now").wait_for(timeout=90_000)
        wait_to = time.time() - recording_since
        start = time.time()
        while time.time() - start < args.live_seconds:
            if time.time() - start > args.live_seconds / 2:
                caption("Problems appear as they are found, each with proof")
            png = out / "frame.png"
            page.screenshot(path=str(png))
            frames.append(Image.open(png).convert("RGB").resize((960, 600), Image.LANCZOS))
            page.wait_for_timeout(1100)

        print("3. A finished report and one finding")
        page.goto(f"{DASHBOARD}/runs/{qa_run}")
        page.get_by_text("Scan report").wait_for()
        caption("The report: every problem in plain language, most severe first", 4)
        page.goto(f"{DASHBOARD}/runs/{qa_run}/findings/{qa_pick['id']}")
        page.get_by_text("Steps to reproduce").wait_for()
        caption("Each finding: what happened, a screenshot, steps to reproduce, how to fix it", 4)
        page.mouse.wheel(0, 500)
        caption("…and a video clip that starts just before it happened", 4)

        print("4. Security: broken access control")
        page.goto(f"{DASHBOARD}/runs/{sec_run}")
        page.get_by_text("Scan report").wait_for()
        caption("Security mode, only on sites you prove you own: leaked keys, exposed files, access control", 4)
        page.goto(f"{DASHBOARD}/runs/{sec_run}/findings/{idor['id']}")
        page.get_by_text("How to fix it").wait_for()
        caption("Logged in as alice and as bob: bob can read alice's order. Critical.", 5)
        page.mouse.wheel(0, 450)
        caption("The fix for Next.js, Express, Django/FastAPI or Nginx", 4.5)

        print("5. Benchmarks")
        caption("")
        page.set_content(END_CARD)
        page.wait_for_timeout(6000)

        video = page.video
        ctx.close()
        browser.close()
        raw = Path(video.path())
        shutil.move(str(raw), out / "ghostqa-demo.webm")
        shutil.rmtree(out / "raw", ignore_errors=True)
        (out / "frame.png").unlink(missing_ok=True)
        cut(out / "ghostqa-demo.webm", wait_from, wait_to)

    gif = out / "live-view.gif"
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=600, loop=0, optimize=True)
    print(f"Video: {out / 'ghostqa-demo.webm'}\nGIF:   {gif} ({len(frames)} frames, {gif.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
