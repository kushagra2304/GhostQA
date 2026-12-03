"""Phase 6: passive security checks, fixes, OSV parsing, ownership verification and the API gate."""

import io
import json
import uuid

import pytest
from conftest import make_project, signup

from worker.security.checks import (
    check_cookies,
    check_forms,
    check_headers,
    check_libraries,
    check_secrets,
    check_transport,
    detect_libraries,
    redact,
)
from worker.security.fixes import FIXES, STACKS, fixes_for
from worker.security.osv import Vulnerabilities, query_osv
from worker.security.targets import is_local_target

GOOD_HEADERS = {
    "content-security-policy": "default-src 'self'; frame-ancestors 'none'",
    "x-frame-options": "DENY",
    "x-content-type-options": "nosniff",
    "strict-transport-security": "max-age=63072000",
}

# Built from parts so this test file does not look like it contains a real key.
FAKE_STRIPE = "sk" + "_live_" + "51Gh0stQAunitTESTkey00000000000"


# --- S1 headers ----------------------------------------------------------------------------------


def test_headers_all_present_is_clean():
    assert check_headers([("https://s.test/", 200, GOOD_HEADERS)], https=True) == []


def test_each_missing_header_is_reported_once_for_the_site():
    pages = [("http://s.test/", 200, {}), ("http://s.test/cart", 200, {}), ("http://s.test/x", 404, {})]
    issues = check_headers(pages, https=False)
    assert {i.kind for i in issues} == {"missing_csp", "clickjacking", "missing_nosniff"}  # no HSTS on http
    csp = next(i for i in issues if i.kind == "missing_csp")
    assert "2 of 2 pages" in csp.description and csp.repro[0].startswith("Run: curl -sI")


def test_frame_ancestors_counts_as_clickjacking_protection_and_hsts_only_on_https():
    h = {"content-security-policy": "frame-ancestors 'self'", "x-content-type-options": "nosniff"}
    assert check_headers([("http://s.test/", 200, h)], https=False) == []
    assert [i.kind for i in check_headers([("https://s.test/", 200, h)], https=True)] == ["missing_hsts"]


# --- S2 cookies ----------------------------------------------------------------------------------


def test_session_cookie_without_httponly_is_reported():
    issues = check_cookies([("http://s.test/api/login", "app_session=abc123def456; Path=/; SameSite=Lax")], https=False)
    assert len(issues) == 1 and issues[0].subject == "app_session" and issues[0].severity == "medium"
    assert "HttpOnly" in issues[0].description and "abc123" in issues[0].evidence and "def456" not in issues[0].evidence


def test_good_cookies_logout_and_non_session_cookies_are_fine():
    cookies = [
        ("http://s.test/", "sid=x; Path=/; HttpOnly; SameSite=Lax"),
        ("http://s.test/logout", "token=; Path=/; Max-Age=0"),
        ("http://s.test/", "theme=dark; Path=/"),
    ]
    assert check_cookies(cookies, https=False) == []
    secure = check_cookies([("https://s.test/", "sid=x; Path=/; HttpOnly; SameSite=Lax")], https=True)
    assert "Secure" in secure[0].description and secure[0].severity == "low"


# --- S3 secrets ----------------------------------------------------------------------------------


def test_secret_in_own_script_is_found_and_redacted():
    js = f'window.cfg = {{ stripe: "{FAKE_STRIPE}" }};'
    issues = check_secrets({"http://s.test/app.js": js}, {}, "http://s.test")
    assert len(issues) == 1 and issues[0].severity == "high"
    assert FAKE_STRIPE not in issues[0].evidence and redact(FAKE_STRIPE) in issues[0].evidence
    assert "Stripe" in issues[0].title


def test_secrets_in_third_party_scripts_are_not_this_sites_leak():
    js = f'var k = "{FAKE_STRIPE}";'
    assert check_secrets({"https://cdn.other.test/lib.js": js}, {}, "http://s.test") == []
    assert check_secrets({}, {"http://s.test/": f"<script>{js}</script>"}, "http://s.test")  # inline HTML counts


# --- S8 libraries --------------------------------------------------------------------------------


def test_library_detection_from_banner_and_file_name():
    found = detect_libraries(
        {
            "http://s.test/vendor/jquery-1.12.4.min.js": "/*! jQuery v1.12.4 | (c) jQuery Foundation */",
            "http://s.test/js/b.js": "/*!\n * Bootstrap v3.3.7 (http://getbootstrap.com)",
            "http://s.test/js/moment-2.18.1.js": "(function(){})",
            "http://s.test/app.js": "console.log('hi')",
        }
    )
    assert set(found) == {("jquery", "1.12.4"), ("bootstrap", "3.3.7"), ("moment", "2.18.1")}


def test_vulnerable_library_issue_uses_osv_answer():
    scripts = {"http://s.test/jquery-1.12.4.min.js": "/*! jQuery v1.12.4 */"}

    def lookup(pkg, version):
        return Vulnerabilities(ids=["CVE-2019-11358", "CVE-2020-11022"], summaries=["a", "b"], fixed_in="3.5.0")

    issue = check_libraries(scripts, lookup)[0]
    assert issue.subject == "jquery@1.12.4" and "CVE-2019-11358" in issue.description and "3.5.0" in issue.description
    assert check_libraries(scripts, lambda p, v: Vulnerabilities()) == []  # no known vulns
    assert check_libraries(scripts, lambda p, v: Vulnerabilities(error="offline")) == []  # OSV down: say nothing


def test_osv_minimum_safe_version(monkeypatch):
    payload = {
        "vulns": [
            {
                "id": "GHSA-1",
                "aliases": ["CVE-1"],
                "affected": [
                    {
                        "package": {"name": "jquery"},
                        "ranges": [
                            {"events": [{"introduced": "0"}, {"fixed": "3.0.0"}]},
                            {"events": [{"introduced": "4.0.0"}, {"fixed": "4.4.0"}]},
                        ],
                    }
                ],
            },
            {
                "id": "GHSA-2",
                "aliases": ["CVE-2"],
                "database_specific": {"severity": "HIGH"},
                "affected": [{"package": {"name": "jquery"}, "ranges": [{"events": [{"fixed": "3.5.0"}]}]}],
            },
        ]
    }

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout: Resp(json.dumps(payload).encode()))
    query_osv.cache_clear()
    v = query_osv("jquery", "1.12.4")
    assert v.ids == ["CVE-1", "CVE-2"] and v.fixed_in == "3.5.0" and v.severe
    query_osv.cache_clear()


# --- S9 forms and transport ----------------------------------------------------------------------


def form(action, fields=("email",)):
    return {"action": action, "method": "post", "fields": list(fields), "label": "Early access"}


def test_insecure_forms():
    third_party = check_forms("http://localhost:3000/", [form("http://partner.example/sub")], local_target=True)
    assert third_party[0].kind == "insecure_form" and "another site" in third_party[0].title
    assert check_forms("http://localhost:3000/", [form("http://localhost:3000/sub")], local_target=True) == []
    https_page = check_forms("https://s.test/", [form("http://s.test/login", ("email", "password"))], False)
    assert https_page[0].severity == "high"
    assert check_forms("https://s.test/", [form("https://s.test/sub")], local_target=False) == []


def test_transport():
    assert [i.kind for i in check_transport("http://shop.example", False, [])] == ["site_not_https"]
    assert check_transport("http://localhost:3000", True, []) == []
    mixed = check_transport("https://s.test", False, [("https://s.test/", "http://cdn.test/a.js")])
    assert mixed[0].kind == "mixed_content"


# --- fixes, targets ------------------------------------------------------------------------------


def test_every_finding_type_has_a_reason_and_fixes_for_all_four_stacks():
    for kind, entry in FIXES.items():
        assert entry["why"], kind
        assert set(fixes_for(kind)) == set(STACKS), kind


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("http://localhost:3000", True),
        ("http://127.0.0.1:8080", True),
        ("http://192.168.1.20", True),
        ("http://10.0.0.5", True),
        ("http://bugshop:3000", True),
        ("http://app.localhost", True),
        ("http://host.docker.internal:3000", True),
        ("https://example.com", False),
        ("http://8.8.8.8", False),
        ("https://staging.myshop.io", False),
    ],
)
def test_local_targets(url, local):
    assert is_local_target(url) is local


# --- API: ownership verification and the security gate -------------------------------------------


def test_security_mode_refused_on_unverified_public_domain(env):
    auth = signup(env.client)
    p = make_project(env.client, auth, url="https://shop.example.com")
    assert p["security_allowed"] is False
    r = env.client.post(f"/projects/{p['id']}/runs", json={"mode": "security", "accept_terms": True}, headers=auth)
    assert r.status_code == 403 and "Verify the domain" in r.json()["detail"]
    assert env.client.post(f"/projects/{p['id']}/runs", json={"mode": "qa"}, headers=auth).status_code == 201


def test_security_mode_on_local_target_needs_the_terms(env):
    auth = signup(env.client)
    p = make_project(env.client, auth, url="http://bugshop:3000")
    assert p["security_allowed"] is True
    r = env.client.post(f"/projects/{p['id']}/runs", json={"mode": "security"}, headers=auth)
    assert r.status_code == 400 and "permission" in r.json()["detail"]
    ok = env.client.post(f"/projects/{p['id']}/runs", json={"mode": "security", "accept_terms": True}, headers=auth)
    assert ok.status_code == 201 and ok.json()["mode"] == "security"
    from sqlalchemy import select

    from ghostqa_api.models import AuditLog

    with env.sessions() as db:
        assert "start_security_scan_terms_accepted" in db.scalars(select(AuditLog.action)).all()


def test_verification_flow_dns_and_url_change_resets(env, monkeypatch):
    import ghostqa_api.routes as routes

    auth = signup(env.client)
    p = make_project(env.client, auth, url="https://shop.example.com")
    v = env.client.get(f"/projects/{p['id']}/verification", headers=auth).json()
    assert v["dns_name"] == "shop.example.com" and v["dns_value"].startswith("ghostqa-verify=")
    assert v["file_url"].startswith("https://shop.example.com/.well-known/ghostqa-")
    token = v["file_content"]
    assert env.client.get(f"/projects/{p['id']}/verification", headers=auth).json()["file_content"] == token

    monkeypatch.setattr(routes, "check_dns", lambda host, t: (False, "no TXT record yet"))
    r = env.client.post(f"/projects/{p['id']}/verify", json={"method": "dns"}, headers=auth)
    assert r.status_code == 400 and "no TXT record" in r.json()["detail"]

    monkeypatch.setattr(routes, "check_dns", lambda host, t: (t == token and host == "shop.example.com", "found"))
    done = env.client.post(f"/projects/{p['id']}/verify", json={"method": "dns"}, headers=auth).json()
    assert done["verified"] and done["security_allowed"]
    assert (
        env.client.post(
            f"/projects/{p['id']}/runs", json={"mode": "security", "accept_terms": True}, headers=auth
        ).status_code
        == 201
    )

    moved = env.client.patch(f"/projects/{p['id']}", json={"base_url": "https://other.example.com"}, headers=auth)
    assert moved.json()["verified"] is False and moved.json()["security_allowed"] is False


def test_file_and_dns_checks_directly():
    from ghostqa_api.verification import check_dns, check_file

    assert check_file("https://s.test/.well-known/ghostqa-t.txt", "tok", fetch=lambda u: (200, "tok\n"))[0]
    assert not check_file("https://s.test/x", "tok", fetch=lambda u: (301, ""))[0]  # redirects not followed
    assert not check_file("https://s.test/x", "tok", fetch=lambda u: (200, "other"))[0]
    records = {"example.com": ["v=spf1 -all", "ghostqa-verify=tok"]}
    assert check_dns("www.example.com", "tok", resolve=lambda n: records.get(n, []))[0]  # apex works for www
    assert not check_dns("example.com", "nope", resolve=lambda n: records.get(n, []))[0]


# --- end to end on the fixture site (no security headers there) ------------------------------------


def test_security_scan_of_fixture_site(session, tmp_path):
    from worker.agent.llm import ScriptedDecider
    from worker.agent.loop import Explorer
    from worker.config import Budget

    log = Explorer(
        session,
        ScriptedDecider([{"action": "scroll", "text": "down", "reason": "r"}]),
        Budget(max_steps=3),
        tmp_path,
        security=True,
        check_links=False,
        check_mobile=False,
    ).run()
    findings = json.loads((log.dir / "findings.json").read_text(encoding="utf-8"))
    security = {f["detector"]: f for f in findings if f["category"] == "security"}
    assert {"missing_csp", "clickjacking", "missing_nosniff"} <= set(security)
    assert set(security["missing_csp"]["fixes"]) == set(STACKS) and security["missing_csp"]["why"]
    assert log.security is True


def test_request_cap_stops_the_run(session, tmp_path):
    from worker.agent.llm import ScriptedDecider
    from worker.agent.loop import Explorer
    from worker.config import Budget

    session.max_requests = session.request_count + 1
    decider = ScriptedDecider([{"action": "navigate", "url": f"/page2.html?n={uuid.uuid4().hex}", "reason": "r"}] * 5)
    log = Explorer(session, decider, Budget(max_steps=10), tmp_path, detect=False).run()
    assert log.stop_reason == "request_cap"
