"""Confirm every planted BugShop bug really shows up, and only when switched on.

Each check below follows the bug's "trigger" from answer_key.yaml in a real
browser and looks for its "signal". Run it against a running BugShop:

    python benchmarks/bugshop/verify_bugs.py --base-url http://localhost:3000 --expect all
    python benchmarks/bugshop/verify_bugs.py --base-url http://localhost:3001 --expect none

--expect all   every bug must show up   (server started with BUGS=all)
--expect none  no bug may show up       (server started with BUGS=none)

Exit code is 1 if any check disagrees with the expectation.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml
from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

ANSWER_KEY = Path(__file__).with_name("answer_key.yaml")
MOBILE = {"width": 375, "height": 812}


@dataclass
class Env:
    browser: Browser
    base: str

    def context(self, mobile: bool = False) -> BrowserContext:
        ctx = self.browser.new_context(base_url=self.base, viewport=MOBILE if mobile else None)
        ctx.set_default_timeout(10_000)
        return ctx

    def user_context(self, *, with_item: bool = False, mobile: bool = False) -> BrowserContext:
        """A context logged in as a brand-new user, optionally with one item in the cart."""
        ctx = self.context(mobile=mobile)
        email = f"ghostqa+{uuid.uuid4().hex[:10]}@example.com"
        res = ctx.request.post(
            "/api/auth/signup",
            data={"name": "GhostQA Test User", "email": email, "password": "ghostqa-pass-123"},
        )
        assert res.status == 201, f"signup failed: {res.status} {res.text()}"
        if with_item:
            res = ctx.request.post("/api/cart", data={"productId": 1, "quantity": 1})
            assert res.ok, f"add to cart failed: {res.status}"
        return ctx


def page_errors(page: Page) -> list[str]:
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return errors


def console_errors(page: Page) -> list[str]:
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    return errors


def link_status(page: Page, name: str) -> tuple[int, str]:
    href = page.get_by_role("link", name=name).first.get_attribute("href")
    assert href, f"link {name!r} has no href"
    return page.request.get(href).status, href


def image_broken(page: Page, alt_prefix: str) -> bool:
    img = page.locator(f'img[alt^="{alt_prefix}"]').first
    img.wait_for()
    page.wait_for_function("img => img.complete", arg=img.element_handle())
    return img.evaluate("img => img.naturalWidth === 0")


def has_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("() => document.documentElement.scrollWidth > document.documentElement.clientWidth")


# --- one check per bug: return (bug_present, detail) -------------------------


def bug01(env: Env):
    page = env.context().new_page()
    errors = page_errors(page)
    page.goto("/")
    page.get_by_role("heading", name="Featured").wait_for()
    page.wait_for_timeout(1000)
    hits = [e for e in errors if "track" in e]
    return bool(hits), hits[0] if hits else "no page error"


def bug02(env: Env):
    page = env.context().new_page()
    errors = console_errors(page)
    page.goto("/products/3")
    page.get_by_role("heading", name="Merino Wool Sweater").wait_for()
    page.wait_for_timeout(500)
    hits = [e for e in errors if "Failed to parse product specs" in e]
    return bool(hits), hits[0][:90] if hits else "no console error"


def bug03(env: Env):
    page = env.user_context().new_page()
    page.goto("/profile")
    with page.expect_response(lambda r: "/api/profile" in r.url and r.request.method == "PUT") as info:
        page.get_by_role("button", name="Save changes").click()
    status = info.value.status
    return status == 500, f"PUT /api/profile -> {status}"


def bug04(env: Env):
    page = env.user_context(with_item=True).new_page()
    statuses: dict[str, int] = {}
    page.on(
        "response",
        lambda r: (
            statuses.__setitem__(r.url.split("?")[0].rsplit("/", 1)[-1], r.status) if "/api/recom" in r.url else None
        ),
    )
    page.goto("/cart")
    page.get_by_role("heading", name="Your cart").wait_for()
    page.wait_for_load_state("networkidle")
    bad = {k: v for k, v in statuses.items() if v >= 400}
    return bool(bad), f"recommendation requests: {statuses}"


def bug05(env: Env):
    page = env.context().new_page()
    with page.expect_response(lambda r: r.url.endswith("/reviews")) as info:
        page.goto("/products/1")
    status = info.value.status
    return status == 500, f"GET /api/products/1/reviews -> {status}"


def bug06(env: Env):
    page = env.context().new_page()
    page.goto("/")
    status, href = link_status(page, "Shipping policy")
    return status == 404, f"{href} -> {status}"


def bug07(env: Env):
    page = env.context().new_page()
    page.goto("/products/1")
    status, href = link_status(page, "Size guide")
    return status == 404, f"{href} -> {status}"


def bug08(env: Env):
    page = env.context().new_page()
    page.goto("/")
    status, href = link_status(page, "View all deals")
    return status == 404, f"{href} -> {status}"


def bug09(env: Env):
    page = env.context().new_page()
    page.goto("/products/2")
    broken = image_broken(page, "Canvas Weekender Bag")
    return broken, "product image naturalWidth == 0" if broken else "image loaded"


def bug10(env: Env):
    page = env.context().new_page()
    page.goto("/")
    broken = image_broken(page, "Winter collection")
    return broken, "banner naturalWidth == 0" if broken else "banner loaded"


def bug11(env: Env):
    page = env.user_context(with_item=True).new_page()
    page.goto("/checkout")
    page.get_by_text("Classic Cotton Tee × 1").wait_for()
    page.wait_for_load_state("networkidle")
    page.get_by_label("Coupon code").fill("SAVE10")
    requests: list[str] = []
    page.on("request", lambda r: requests.append(r.url) if "/api/" in r.url else None)
    before = page.content()
    page.get_by_role("button", name="Apply").click()
    page.wait_for_timeout(1500)
    dead = not requests and page.content() == before
    return dead, "no request, no DOM change" if dead else f"requests: {requests}"


def bug12(env: Env):
    page = env.context().new_page()
    page.goto("/products/1")
    button = page.get_by_role("button", name="Add to wishlist")
    button.click()
    page.wait_for_timeout(1000)
    dead = button.count() == 1 and page.get_by_role("button", name="In wishlist").count() == 0
    return dead, "label unchanged after click" if dead else "label toggled"


def bug13(env: Env):
    ctx = env.user_context(with_item=True)
    order = ctx.request.post(
        "/api/orders",
        data={
            "shipping": {
                "fullName": "GhostQA Test User",
                "address": "1 Test St",
                "city": "Testville",
                "postalCode": "12345",
            }
        },
    ).json()["order"]
    page = ctx.new_page()
    errors = page_errors(page)
    page.goto(f"/orders/{order['id']}")
    page.wait_for_timeout(2500)
    rendered = page.get_by_role("heading", name=f"Order #{order['id']}").count() > 0
    hits = [e for e in errors if "fullName" in e]
    return (not rendered and bool(hits)), hits[0][:90] if hits else "order page rendered"


def bug14(env: Env):
    page = env.context().new_page()
    try:
        page.goto("/help", wait_until="load", timeout=8000)
    except PlaywrightTimeout:
        return True, "page did not finish loading in 8s"
    return False, "page loaded"


def bug15(env: Env):
    page = env.context().new_page()
    page.goto("/signup")
    page.get_by_label("Full name").fill("GhostQA Test User")
    page.get_by_label("Email").fill(f"abc{uuid.uuid4().hex[:6]}")
    page.get_by_label("Password").fill("ghostqa-pass-123")
    try:
        with page.expect_response(lambda r: "/api/auth/signup" in r.url, timeout=3000) as info:
            page.get_by_role("button", name="Sign up").click()
    except PlaywrightTimeout:
        return False, "browser blocked the invalid email (no request)"
    status = info.value.status
    return status == 201, f"POST /api/auth/signup with invalid email -> {status}"


def bug16(env: Env):
    page = env.context().new_page()
    page.goto("/")
    page.get_by_label("Get our newsletter").fill(f"ghostqa+{uuid.uuid4().hex[:6]}@example.com")
    page.get_by_role("button", name="Subscribe").click()
    status = page.get_by_role("form", name="Newsletter signup").get_by_role("status")
    status.wait_for()
    text = status.inner_text()
    return "valid email" in text, f"message: {text!r}"


def bug17(env: Env):
    page = env.user_context(with_item=True).new_page()
    page.goto("/cart")
    qty = page.get_by_label("Quantity for Classic Cotton Tee")
    qty.fill("-3")
    qty.press("Tab")
    page.wait_for_timeout(1500)
    subtotal = page.get_by_test_id("cart-subtotal").inner_text()
    return subtotal.startswith("-"), f"subtotal after qty -3: {subtotal}"


def bug18(env: Env):
    page = env.user_context(with_item=True, mobile=True).new_page()
    page.goto("/checkout")
    page.get_by_test_id("order-summary").wait_for()
    scrolls = has_horizontal_scroll(page)
    return scrolls, "horizontal scroll at 375px" if scrolls else "fits at 375px"


def bug19(env: Env):
    page = env.context(mobile=True).new_page()
    page.goto("/products")
    page.locator("[data-testid=product-grid] a").first.wait_for()
    scrolls = has_horizontal_scroll(page)
    return scrolls, "horizontal scroll at 375px" if scrolls else "fits at 375px"


def bug20(env: Env):
    ctx = env.context()
    start = time.monotonic()
    ctx.request.get("/api/search?q=bag", timeout=15_000)
    ms = (time.monotonic() - start) * 1000
    return ms >= 5000, f"GET /api/search took {ms:.0f} ms"


# --- planted security issues ---------------------------------------------------------------


def _home_headers(env: Env) -> dict[str, str]:
    return env.context().request.get("/").headers


def sec01(env: Env):
    h = _home_headers(env)
    return "content-security-policy" not in h, h.get("content-security-policy", "no CSP header")[:60]


def sec02(env: Env):
    h = _home_headers(env)
    framed = "x-frame-options" not in h and "frame-ancestors" not in h.get("content-security-policy", "")
    return framed, f"x-frame-options={h.get('x-frame-options')}"


def sec03(env: Env):
    h = _home_headers(env)
    return h.get("x-content-type-options") != "nosniff", f"x-content-type-options={h.get('x-content-type-options')}"


def sec04(env: Env):
    res = env.context().request.post(
        "/api/auth/signup",
        data={"name": "GhostQA", "email": f"ghostqa+{uuid.uuid4().hex[:8]}@example.com", "password": "pass-123456"},
    )
    cookie = next(
        (
            h["value"]
            for h in res.headers_array
            if h["name"].lower() == "set-cookie" and h["value"].startswith("bugshop_session=")
        ),
        "",
    )
    return "httponly" not in cookie.lower(), cookie.split(";", 1)[1].strip()[:60] if cookie else "no cookie"


def sec05(env: Env):
    page = env.context().new_page()
    page.goto("/")
    srcs = page.eval_on_selector_all("script[src]", "els => els.map(e => e.getAttribute('src'))")
    if "/api/config.js" not in srcs:
        return False, "no config script"
    body = page.request.get("/api/config.js").text()
    return bool(re.search(r"sk_live_[0-9A-Za-z]{24,}", body)), "secret key in /api/config.js"


def sec06(env: Env):
    page = env.context().new_page()
    page.goto("/")
    page.wait_for_load_state("load")
    version = page.evaluate("() => window.jQuery && window.jQuery.fn && window.jQuery.fn.jquery")
    return version == "1.12.4", f"jQuery {version}"


def sec07(env: Env):
    page = env.context().new_page()
    page.goto("/")
    page.get_by_role("heading", name="Featured").wait_for()
    actions = page.eval_on_selector_all("form[action]", "els => els.map(e => e.action)")
    insecure = [a for a in actions if a.startswith("http://") and "localhost" not in a]
    return bool(insecure), insecure[0] if insecure else "no plain-HTTP form"


def sec08(env: Env):
    """Bob reads alice's order 1001 through the API."""
    ctx = env.context()
    res = ctx.request.post("/api/auth/login", data={"email": "bob@bugshop.test", "password": "password123"})
    assert res.ok, f"bob login failed: {res.status}"
    res = ctx.request.get("/api/orders/1001")
    leaked = res.ok and res.json().get("order", {}).get("userId") == 1
    return leaked, f"bob GET /api/orders/1001 -> {res.status}"


def sec09(env: Env):
    res = env.context().request.get("/.env")
    exposed = res.ok and "DATABASE_URL=" in res.text()
    return exposed, f"GET /.env -> {res.status}"


def sec10(env: Env):
    """Wrong passwords for a throwaway email (never a real account): is the 7th attempt still allowed?"""
    ctx = env.context()
    email = f"ghostqa+ratelimit-{uuid.uuid4().hex[:8]}@example.com"
    statuses = [
        ctx.request.post("/api/auth/login", data={"email": email, "password": "wrong-password"}).status
        for _ in range(7)
    ]
    return 429 not in statuses, f"statuses {statuses}"


def sec11(env: Env):
    origin = "https://evil.example"
    res = env.context().request.get("/api/products", headers={"Origin": origin})
    h = res.headers
    reflected = h.get("access-control-allow-origin") == origin and h.get("access-control-allow-credentials") == "true"
    return reflected, f"Access-Control-Allow-Origin: {h.get('access-control-allow-origin', '(none)')}"


CHECKS: dict[str, Callable[[Env], tuple[bool, str]]] = {
    f"BUG-{i:02d}": fn
    for i, fn in enumerate(
        [
            bug01,
            bug02,
            bug03,
            bug04,
            bug05,
            bug06,
            bug07,
            bug08,
            bug09,
            bug10,
            bug11,
            bug12,
            bug13,
            bug14,
            bug15,
            bug16,
            bug17,
            bug18,
            bug19,
            bug20,
        ],
        start=1,
    )
} | {
    f"SEC-{i:02d}": fn
    for i, fn in enumerate([sec01, sec02, sec03, sec04, sec05, sec06, sec07, sec08, sec09, sec10, sec11], start=1)
}


PUBLIC_PAGES = [
    "/",
    "/products",
    "/products?sale=1",
    *[f"/products/{i}" for i in range(1, 9)],
    "/search?q=bag",
    "/shipping",
    "/size-guide",
    "/help",
    "/login",
    "/signup",
]
USER_PAGES = ["/cart", "/checkout", "/orders", "/orders/1001", "/profile"]


def clean_sweep(env: Env) -> list[str]:
    """With BUGS=none, visit every page at phone width and collect anything a
    detector could flag: page/console errors, 4xx/5xx responses, broken images,
    horizontal scroll. The clean app must produce none of these."""
    problems: list[str] = []
    anon = env.context(mobile=True)
    alice = env.context(mobile=True)
    res = alice.request.post("/api/auth/login", data={"email": "alice@bugshop.test", "password": "password123"})
    assert res.ok, "alice login failed"
    alice.request.post("/api/cart", data={"productId": 2, "quantity": 1})
    for ctx, paths in [(anon, PUBLIC_PAGES), (alice, USER_PAGES)]:
        for path in paths:
            page = ctx.new_page()
            errs: list[str] = []
            page.on("pageerror", lambda e, errs=errs: errs.append(f"page error: {e}"))
            page.on("console", lambda m, errs=errs: errs.append(f"console: {m.text}") if m.type == "error" else None)
            page.on("response", lambda r, errs=errs: errs.append(f"{r.status} {r.url}") if r.status >= 400 else None)
            page.goto(path, wait_until="load")
            page.wait_for_load_state("networkidle")
            if has_horizontal_scroll(page):
                errs.append("horizontal scroll at 375px")
            broken = page.evaluate(
                "() => [...document.images].filter(i => i.complete && i.naturalWidth === 0).map(i => i.src)"
            )
            errs += [f"broken image {src}" for src in broken]
            problems += [f"{path}: {e}" for e in errs]
            page.close()
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://localhost:3000")
    parser.add_argument("--expect", choices=["all", "none"], required=True)
    parser.add_argument("--only", nargs="*", help="bug ids to check, e.g. BUG-03 BUG-11")
    parser.add_argument("--headed", action="store_true", help="show the browser")
    args = parser.parse_args()

    key = yaml.safe_load(ANSWER_KEY.read_text(encoding="utf-8"))
    bugs = {b["id"]: b for b in key["bugs"] + key.get("security_bugs", [])}
    assert set(bugs) == set(CHECKS), "answer_key.yaml and CHECKS are out of sync"
    ids = args.only or list(CHECKS)
    want_present = args.expect == "all"

    failures = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not args.headed)
        env = Env(browser=browser, base=args.base_url.rstrip("/"))
        for bug_id in ids:
            try:
                present, detail = CHECKS[bug_id](env)
            except Exception as exc:  # a check that cannot run counts as a failure
                present, detail = None, f"check errored: {type(exc).__name__}: {str(exc).splitlines()[0][:120]}"
            ok = present is want_present
            failures += not ok
            mark = "PASS" if ok else "FAIL"
            state = {True: "present", False: "absent", None: "error"}[present]
            print(f"{mark}  {bug_id}  {bugs[bug_id]['key']:<26} {state:<8} {detail}")
        if not want_present and not args.only:
            problems = clean_sweep(env)
            pages = len(PUBLIC_PAGES) + len(USER_PAGES)
            print(
                f"\n{'PASS' if not problems else 'FAIL'}  clean sweep of {pages} pages at 375px: "
                f"{len(problems)} problem(s)"
            )
            for p in problems:
                print(f"      {p}")
            failures += bool(problems)
        browser.close()

    print(f"\n{len(ids) - failures}/{len(ids)} checks match BUGS={args.expect}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
