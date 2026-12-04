"""Active security checks (Phase 7): S4 exposed files, S5 IDOR, S6 login rate limit, S7 CORS.

The end-to-end tests run against a tiny two-user shop served from this file, once with every
flaw switched on and once switched off (no finding allowed then).
"""

from __future__ import annotations

import http.server
import json
import re
import secrets
import threading
from urllib.parse import urlparse

import pytest

from worker.security.active import (
    EXPOSED_PATHS,
    Account,
    ActiveChecks,
    LoginRequest,
    object_pattern,
    same_data,
    wrong_password_body,
)
from worker.security.fixes import FIXES, STACKS, fixes_for

# --- helpers ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "pattern"),
    [
        ("http://x/api/orders/1001", "/api/orders/{id}"),
        ("http://x/rest/basket/6", "/rest/basket/{id}"),
        ("http://x/api/users/3f2b8c1e-0a4d-4c55-9e1b-2a7f6d9c0b11/invoices", "/api/users/{id}/invoices"),
        ("http://x/api/invoice?orderId=17&format=pdf", "/api/invoice?orderId={id}&format=pdf"),
        ("http://x/api/cart", None),
        ("http://x/api/products?page=2", None),  # a page number is not an object id
    ],
)
def test_object_pattern(url, pattern):
    assert object_pattern(url) == pattern


def test_same_data_compares_json_by_value():
    assert same_data('{"a": 1, "b": [1, 2]}', '{"b":[1,2],"a":1}')
    assert not same_data('{"order": {"id": 1}}', '{"order": {"id": 2}}')
    assert same_data("<p>x</p>\n", "<p>x</p>")


def test_wrong_password_body_json_and_form():
    j = LoginRequest("POST", "http://x/login", "application/json", '{"email": "a@x.io", "password": "s3cret"}')
    assert json.loads(wrong_password_body(j, "s3cret", "nope")) == {"email": "a@x.io", "password": "nope"}
    f = LoginRequest("POST", "http://x/login", "application/x-www-form-urlencoded", "user=a%40x.io&pass=s3cret")
    assert wrong_password_body(f, "s3cret", "nope") == "user=a%40x.io&pass=nope"
    assert wrong_password_body(f, "other", "nope") is None  # cannot find the password: do not guess


def _check(path: str):
    return next(p for p in EXPOSED_PATHS if p.path == path).looks_right


def test_exposed_file_content_checks_reject_html_pages():
    spa = b"<!doctype html><html><head><title>Shop</title></head><body>DATABASE_URL=x</body></html>"
    assert not _check("/.env")(spa)
    assert _check("/.env")(b"# settings\nDATABASE_URL=postgres://x\n")
    assert _check("/.git/HEAD")(b"ref: refs/heads/main\n")
    assert _check("/ftp")(b"<html><head><title>listing directory /ftp</title>")
    assert not _check("/ftp")(spa)
    assert _check("/metrics")(b"# HELP up 1\n# TYPE up gauge\nup 1\n")


def test_every_active_finding_type_has_fixes_for_all_stacks():
    for kind in ("idor", "exposed_file", "no_rate_limit", "cors_misconfig"):
        assert FIXES[kind]["why"]
        assert set(fixes_for(kind)) == set(STACKS)


# --- a tiny two-user shop ----------------------------------------------------------------------

USERS = {"alice@shop.test": ("alice-pass", 1), "bob@shop.test": ("bob-pass", 2)}
ORDERS = {7: (1, "Alice's teapot"), 8: (2, "Bob's kettle")}

PAGE = "<!doctype html><html><head><title>Shop</title></head><body>{}</body></html>"
LOGIN = PAGE.format(
    """<form id="f"><input id="email" type="email"><input id="pw" type="password">
<button type="submit">Log in</button></form>
<script>document.getElementById('f').onsubmit = async (e) => { e.preventDefault();
  const r = await fetch('/api/login', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({email: email.value, password: pw.value})});
  if (r.ok) location.href = '/account'; };</script>"""
)


class Shop(http.server.BaseHTTPRequestHandler):
    vulnerable = False
    sessions: dict[str, int] = {}
    failures: dict[str, int] = {}

    def log_message(self, *args):
        pass

    def _send(self, status, body="", ctype="text/html", headers=None):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        origin = self.headers.get("Origin")
        if self.vulnerable and origin and self.path.startswith("/api/"):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
        self.end_headers()
        self.wfile.write(data)

    def _user(self):
        m = re.search(r"sid=(\w+)", self.headers.get("Cookie", ""))
        return self.sessions.get(m.group(1)) if m else None

    def do_GET(self):
        path, user = urlparse(self.path).path, self._user()
        if path == "/":
            return self._send(200, PAGE.format('<a href="/login">Log in</a> <a href="/account">Account</a>'))
        if path == "/login":
            return self._send(200, LOGIN)
        if path == "/account":
            if not user:
                return self._send(200, PAGE.format('Please <a href="/login">log in</a>.'))
            links = "".join(f'<a href="/orders/{i}">Order {i}</a>' for i, (owner, _) in ORDERS.items() if owner == user)
            return self._send(200, PAGE.format(links))
        if m := re.fullmatch(r"/orders/(\d+)", path):
            return self._send(200, PAGE.format(f"<script>fetch('/api/orders/{m.group(1)}')</script>"))
        if m := re.fullmatch(r"/api/orders/(\d+)", path):
            if not user:
                return self._send(401, '{"error": "log in"}', "application/json")
            order = ORDERS.get(int(m.group(1)))
            if not order or (order[0] != user and not self.vulnerable):
                return self._send(404, '{"error": "not found"}', "application/json")
            return self._send(200, json.dumps({"id": int(m.group(1)), "item": order[1]}), "application/json")
        if path == "/.env" and self.vulnerable:
            return self._send(200, "DB_PASSWORD=hunter2\nAPI_KEY=abc\n", "text/plain")
        return self._send(404, PAGE.format("Not found"))

    def do_POST(self):
        if urlparse(self.path).path != "/api/login":
            return self._send(404)
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        email = body.get("email", "")
        if not self.vulnerable and self.failures.get(email, 0) >= 5:
            return self._send(429, '{"error": "Too many attempts"}', "application/json")
        password, uid = USERS.get(email, (None, None))
        if body.get("password") != password:
            self.failures[email] = self.failures.get(email, 0) + 1
            return self._send(401, '{"error": "wrong email or password"}', "application/json")
        token = secrets.token_hex(8)
        self.sessions[token] = uid
        return self._send(200, '{"ok": true}', "application/json", {"Set-Cookie": f"sid={token}; HttpOnly; Path=/"})


@pytest.fixture(params=[True, False], ids=["vulnerable", "safe"])
def shop(request):
    handler = type("ShopHandler", (Shop,), {"vulnerable": request.param, "sessions": {}, "failures": {}})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", request.param
    server.shutdown()


def test_active_checks_end_to_end(shop, monkeypatch):
    from worker.browser import session as session_module
    from worker.browser.session import BrowserSession

    monkeypatch.setattr(session_module, "MIN_PROBE_INTERVAL_S", 0)  # pacing is not what we test here
    url, vulnerable = shop
    accounts = [Account("user A", "alice@shop.test", "alice-pass"), Account("user B", "bob@shop.test", "bob-pass")]
    with BrowserSession(url, capture_security=True) as session:
        checks = ActiveChecks(session, accounts)
        issues = checks.run()
        sent = session.request_count
    kinds = {i.kind: i for i in issues}
    assert not checks.notes, checks.notes
    if not vulnerable:
        assert issues == []
        return
    assert set(kinds) == {"idor", "exposed_file", "no_rate_limit", "cors_misconfig"}
    idor = kinds["idor"]
    assert idor.severity == "critical" and idor.subject == "/api/orders/{id}"
    assert "/api/orders/7" in idor.evidence and "Alice's teapot" in idor.evidence  # A's own order, read by B
    assert "-> 401" in idor.evidence  # logged out it is refused, so the data is private
    assert kinds["exposed_file"].subject == "/.env" and "hunter2" not in kinds["exposed_file"].evidence  # R7
    assert kinds["no_rate_limit"].evidence.count("-> 401") == 15
    assert sent < 200  # bounded: every request was counted against the run's cap


def test_without_two_accounts_only_account_free_checks_run(shop, monkeypatch):
    from worker.browser import session as session_module
    from worker.browser.session import BrowserSession

    monkeypatch.setattr(session_module, "MIN_PROBE_INTERVAL_S", 0)
    url, vulnerable = shop
    with BrowserSession(url, capture_security=True) as session:
        checks = ActiveChecks(session, [])
        kinds = {i.kind for i in checks.run()}
    assert any("two test accounts" in n for n in checks.notes)
    assert "idor" not in kinds and "no_rate_limit" not in kinds
    assert ("exposed_file" in kinds) is vulnerable


def test_request_cap_stops_active_checks(shop):
    from worker.browser.session import BrowserSession

    url, _ = shop
    with BrowserSession(url, capture_security=True, max_requests=3) as session:
        ActiveChecks(session, []).run()
        assert session.request_cap_reached and session.request_count <= 3
