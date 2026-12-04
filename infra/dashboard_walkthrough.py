"""Walk through the dashboard like a new user, recording video and screenshots.

    python infra/dashboard_walkthrough.py --out walkthrough/ [--model crawler] [--steps 20]

Needs the stack (API + workers + BugShop) and the dashboard on http://localhost:3200.
Sign up -> add the demo shop -> start a scan -> watch it live -> read the report ->
open a finding. Fails if the dashboard logs a console error or any step breaks.
The video is the Phase 4 demo recording.
"""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

DASHBOARD = "http://localhost:3200"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default="crawler")
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--security", action="store_true", help="also run security mode and check verification")
    args = parser.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    n = 0

    def shot(page, name: str, full: bool = False) -> None:
        nonlocal n
        n += 1
        page.screenshot(path=str(out / f"{n:02d}-{name}.png"), full_page=full)
        print(f"  screenshot {n:02d}-{name}.png")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not args.headed, slow_mo=150)
        ctx = browser.new_context(
            viewport={"width": 1280, "height": 800},
            record_video_dir=str(out),
            record_video_size={"width": 1280, "height": 800},
        )
        ctx.set_default_timeout(15_000)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        print("1. Sign up")
        page.goto(f"{DASHBOARD}/register")
        page.get_by_label("Your name").fill("Priya (product manager)")
        page.get_by_label("Email").fill(f"walkthrough-{uuid.uuid4().hex[:6]}@example.com")
        page.get_by_label("Password").fill("password123")
        shot(page, "register")
        page.get_by_role("button", name="Create account").click()

        print("2. Add the demo shop")
        expect(page.get_by_role("heading", name="Your projects")).to_be_visible()
        if args.security:
            print("   (first: a public site, which must be verified before security checks)")
            page.get_by_label("Name", exact=True).fill("My public shop")
            page.get_by_label("Address (URL)").fill("https://shop.example.com")
            page.get_by_role("button", name="Add project").click()
            page.get_by_role("link", name="My public shop").click()
            expect(page.get_by_text("Option A: DNS record")).to_be_visible()
            expect(page.get_by_role("radio", name="Bugs + security checks")).to_be_disabled()
            time.sleep(1)
            shot(page, "verification-required")
            page.get_by_role("link", name="Projects").click()
            page.get_by_role("button", name="New project").click()
        page.get_by_role("button", name="http://bugshop:3000").click()
        shot(page, "new-project")
        page.get_by_role("button", name="Add project").click()
        page.get_by_role("link", name="BugShop demo").click()

        print("3. Start a scan")
        expect(page.get_by_role("heading", name="BugShop demo")).to_be_visible()
        page.get_by_label("Explorer").select_option(args.model)
        if args.security:
            # Two test accounts (BugShop's seeded users) for the access-control and login checks.
            for label, user in [("user A", "alice@bugshop.test"), ("user B", "bob@bugshop.test")]:
                # visible=True: Next keeps the previously opened project page mounted (hidden).
                page.get_by_placeholder('Label, e.g. "user A"').filter(visible=True).fill(label)
                page.get_by_placeholder("Username or email").filter(visible=True).fill(user)
                page.get_by_placeholder("Password (stored encrypted)").filter(visible=True).fill("password123")
                page.get_by_role("button", name="Add test account").filter(visible=True).click()
                expect(page.get_by_text(user).filter(visible=True)).to_be_visible()
            page.get_by_role("radio", name="Bugs + security checks").check()
            page.get_by_label("I own this site or have written permission from its owner to test it.").check()
        page.get_by_label("Stop after this many actions").fill(str(args.steps))
        shot(page, "project")
        page.get_by_role("button", name="Start scan").click()

        print("4. Watch it live")
        expect(page.get_by_role("heading", name="Scan in progress")).to_be_visible()
        expect(page.get_by_alt_text("What the GhostQA browser sees right now")).to_be_visible(timeout=60_000)
        time.sleep(4)
        shot(page, "live")
        deadline = time.monotonic() + 600
        took_mid = False
        while time.monotonic() < deadline:
            if page.get_by_role("heading", name="Scan report").is_visible():
                break
            if not took_mid and page.get_by_text("Problems found so far (0)").count() == 0:
                time.sleep(2)
                shot(page, "live-with-findings")
                took_mid = True
            time.sleep(1)
        expect(page.get_by_role("heading", name="Scan report")).to_be_visible()

        print("5. Read the report")
        expect(page.get_by_text("Problems found")).to_be_visible()
        time.sleep(2)
        shot(page, "report")
        shot(page, "report-full", full=True)

        print("6. Open the most serious problem")
        first = page.locator("ul.divide-y li a").first
        if args.security:
            first = page.locator("ul.divide-y li", has_text="Security").locator("a").first
        title = first.inner_text()
        first.click()
        expect(page.get_by_text("Steps to reproduce", exact=True)).to_be_visible()
        time.sleep(2)
        shot(page, "finding")
        shot(page, "finding-full", full=True)
        page.get_by_role("button", name="Dismiss").click()
        expect(page.get_by_role("button", name="Reopen")).to_be_visible()
        page.get_by_role("link", name="Back to the report").click()
        expect(page.get_by_role("heading", name="Scan report")).to_be_visible()
        time.sleep(1.5)

        video = page.video.path() if page.video else None
        ctx.close()
        browser.close()

    if video:
        target = out / "walkthrough.webm"
        target.unlink(missing_ok=True)
        Path(video).rename(target)
        print(f"video: {target}")
    print(f"opened finding: {title}")
    if errors:
        print("Console errors in the dashboard:")
        for e in errors:
            print(f"  {e}")
        return 1
    print("Walkthrough complete, no console errors.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
