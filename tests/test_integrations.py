"""Phase 8: GitHub issues from findings, and the public read-only demo."""

import json
import uuid
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from conftest import make_project, signup
from sqlalchemy import select

from ghostqa_api import github
from ghostqa_api.models import AuditLog, Finding, Run
from ghostqa_api.security import decrypt_secret

TOKEN = "github_pat_test_123"


class FakeGitHub:
    """Stands in for api.github.com. Records what GhostQA sent."""

    def __init__(self, private=True, token=TOKEN):
        self.private, self.token, self.created = private, token, []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") != f"Bearer {self.token}":
            return httpx.Response(401, json={"message": "Bad credentials"})
        if request.method == "GET" and request.url.path == "/repos/acme/shop":
            body = {"full_name": "acme/shop", "private": self.private, "has_issues": True}
            return httpx.Response(200, json={**body, "html_url": "https://github.com/acme/shop"})
        if request.method == "POST" and request.url.path == "/repos/acme/shop/issues":
            self.created.append(json.loads(request.content))
            n = len(self.created)
            return httpx.Response(201, json={"number": n, "html_url": f"https://github.com/acme/shop/issues/{n}"})
        return httpx.Response(404, json={"message": "Not Found"})


@pytest.fixture
def gh(env):
    from ghostqa_api.main import app

    fake = FakeGitHub()
    app.dependency_overrides[github.github_client] = lambda: httpx.Client(
        base_url=github.API, transport=httpx.MockTransport(fake.handler)
    )
    return fake


def _finding(env, project_id, category="bug", **extra) -> str:
    with env.sessions() as db:
        run = Run(project_id=uuid.UUID(project_id), model="crawler", status="done")
        db.add(run)
        db.flush()
        f = Finding(
            run_id=run.id,
            ref="F-001",
            type="broken_link" if category == "bug" else "idor",
            category=category,
            severity="high",
            title="Link to /shipping is broken" if category == "bug" else "Other users' orders are readable",
            description="The footer links to a page that returns 404.",
            page="http://shop.test/",
            details={"href": "http://shop.test/shipping", "status": 404, **extra},
            evidence_files=["runs/x/screens/step-3.png"],
            repro_steps=["Open http://shop.test/", "Click 'Shipping' in the footer"],
            fix_suggestion="Fix the link or add the page.",
        )
        db.add(f)
        db.commit()
        return str(f.id)


# --- the issue text ----------------------------------------------------------------------


def test_parse_repo_accepts_urls_and_rejects_junk():
    assert github.parse_repo("https://github.com/acme/shop.git") == "acme/shop"
    assert github.parse_repo(" acme/shop/ ") == "acme/shop"
    for bad in ("acme", "acme/shop/issues", "a b/c", "../x/y"):
        with pytest.raises(ValueError):
            github.parse_repo(bad)


def test_issue_body_has_steps_screenshot_fix_and_link_back(env):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    fid = _finding(env, p["id"])
    with env.sessions() as db:
        body = github.issue_body(db.get(Finding, uuid.UUID(fid)))
    assert "**Severity:** high" in body
    assert "1. Open http://shop.test/\n2. Click 'Shipping' in the footer" in body
    assert "![Screenshot" in body and "http://localhost:8100/files/runs/x/screens/step-3.png?exp=" in body
    assert "### How to fix\n\nFix the link or add the page." in body
    assert "http://localhost:3200/runs/" in body and f"/findings/{fid}" in body
    assert '"href": "http://shop.test/shipping"' in body  # technical details


def test_prefilled_link_stays_short_with_long_security_fixes(env):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    fixes = {s: "x = 1\n" * 400 for s in ("nextjs", "express", "django_fastapi", "nginx")}
    fid = _finding(env, p["id"], category="security", fixes=fixes, why="Anyone can read anyone's orders.")
    with env.sessions() as db:
        url = github.prefill_url("acme/shop", db.get(Finding, uuid.UUID(fid)))
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://github.com/acme/shop/issues/new?")
    assert q["title"] == ["[Security] Other users' orders are readable"]
    assert len(q["body"][0]) <= github.PREFILL_MAX_BODY
    assert "Why it matters" in q["body"][0]


# --- API: connect a repository, preview, file -------------------------------------------------


def test_without_token_the_finding_gets_a_prefilled_link_only(env, gh):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    fid = _finding(env, p["id"])
    assert env.client.get(f"/findings/{fid}/github-issue", headers=auth).status_code == 409  # no repo yet
    r = env.client.put(f"/projects/{p['id']}/github", json={"repo": "github.com/acme/shop"}, headers=auth)
    assert r.status_code == 200 and r.json()["github_repo"] == "acme/shop" and not r.json()["github_connected"]
    plan = env.client.get(f"/findings/{fid}/github-issue", headers=auth).json()
    assert plan["can_create"] is False and plan["prefill_url"].startswith("https://github.com/acme/shop/issues/new?")
    assert env.client.post(f"/findings/{fid}/github-issue", headers=auth).status_code == 409
    assert gh.created == []


def test_with_token_ghostqa_creates_the_issue_and_marks_it_filed(env, gh):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    fid = _finding(env, p["id"])
    r = env.client.put(f"/projects/{p['id']}/github", json={"repo": "acme/shop", "token": TOKEN}, headers=auth)
    assert r.status_code == 200 and r.json()["github_connected"] and "token" not in json.dumps(r.json()).lower()
    with env.sessions() as db:
        from ghostqa_api.models import Project

        stored = db.get(Project, uuid.UUID(p["id"])).github_token_encrypted
        assert stored != TOKEN and decrypt_secret(stored) == TOKEN
    r = env.client.post(f"/findings/{fid}/github-issue", headers=auth)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "filed" and r.json()["github_issue_url"] == "https://github.com/acme/shop/issues/1"
    assert gh.created[0]["title"] == "Link to /shipping is broken" and "Steps to reproduce" in gh.created[0]["body"]
    assert env.client.post(f"/findings/{fid}/github-issue", headers=auth).status_code == 409  # not twice
    with env.sessions() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "github_issue_filed"))


def test_bad_token_is_rejected_and_not_stored(env, gh):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    r = env.client.put(f"/projects/{p['id']}/github", json={"repo": "acme/shop", "token": "wrong"}, headers=auth)
    assert r.status_code == 400 and "rejected the token" in r.json()["detail"]
    r = env.client.put(f"/projects/{p['id']}/github", json={"repo": "acme/other", "token": TOKEN}, headers=auth)
    assert r.status_code == 400 and "cannot reach acme/other" in r.json()["detail"]
    assert env.client.get(f"/projects/{p['id']}", headers=auth).json()["github_connected"] is False


def test_security_findings_are_never_filed_in_a_public_repo(env, gh):
    gh.private = False
    auth = signup(env.client)
    p = make_project(env.client, auth)
    fid = _finding(env, p["id"], category="security")
    env.client.put(f"/projects/{p['id']}/github", json={"repo": "acme/shop", "token": TOKEN}, headers=auth)
    plan = env.client.get(f"/findings/{fid}/github-issue", headers=auth).json()
    assert plan["can_create"] is False and "repository is public" in plan["warning"]
    r = env.client.post(f"/findings/{fid}/github-issue", headers=auth)
    assert r.status_code == 409 and gh.created == []
    # in a private repository it is allowed
    gh.private = True
    env.client.put(f"/projects/{p['id']}/github", json={"repo": "acme/shop", "token": TOKEN}, headers=auth)
    assert env.client.post(f"/findings/{fid}/github-issue", headers=auth).status_code == 201


def test_other_users_cannot_file_or_preview(env, gh):
    a, b = signup(env.client, "a@example.com"), signup(env.client, "b@example.com")
    p = make_project(env.client, a)
    fid = _finding(env, p["id"])
    env.client.put(f"/projects/{p['id']}/github", json={"repo": "acme/shop", "token": TOKEN}, headers=a)
    assert env.client.get(f"/findings/{fid}/github-issue", headers=b).status_code == 404
    assert env.client.post(f"/findings/{fid}/github-issue", headers=b).status_code == 404
    assert env.client.put(f"/projects/{p['id']}/github", json={"repo": "x/y"}, headers=b).status_code == 404


# --- the public demo -------------------------------------------------------------------------


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv("GHOSTQA_DEMO_URL", "http://bugshop:3000")
    monkeypatch.setenv("GHOSTQA_DEMO_ACCOUNTS", "alice@bugshop.test:password123,bob@bugshop.test:password123")
    monkeypatch.setenv("GHOSTQA_DEMO_PER_HOUR", "2")


def test_demo_is_off_unless_configured(env, monkeypatch):
    monkeypatch.delenv("GHOSTQA_DEMO_URL", raising=False)
    assert env.client.get("/demo").json() == {"enabled": False, "target": None, "model": None, "max_steps": None}
    assert env.client.post("/demo/scan", json={}).status_code == 404


def test_demo_scan_starts_once_and_visitors_share_it(env, demo):
    assert env.client.get("/demo").json()["enabled"] is True
    first = env.client.post("/demo/scan", json={}).json()
    second = env.client.post("/demo/scan", json={}).json()
    assert first["reused"] is False and second == {**second, "run_id": first["run_id"], "reused": True}
    assert len(env.queue.jobs) == 1
    viewer = {"Authorization": f"Bearer {first['token']}"}
    run = env.client.get(f"/runs/{first['run_id']}", headers=viewer).json()
    assert run["model"] == "crawler" and run["max_steps"] == 40 and run["mode"] == "qa"
    projects = env.client.get("/projects", headers=viewer).json()
    assert [p["base_url"] for p in projects] == ["http://bugshop:3000"]


def test_demo_security_scan_gets_user_a_and_b(env, demo):
    from ghostqa_api.models import Project
    from worker.jobs import project_test_accounts

    out = env.client.post("/demo/scan", json={"mode": "security"}).json()
    with env.sessions() as db:
        project = db.get(Project, db.get(Run, uuid.UUID(out["run_id"])).project_id)
        accounts = project_test_accounts(project)
    assert [(a.username, a.password) for a in accounts] == [
        ("alice@bugshop.test", "password123"),
        ("bob@bugshop.test", "password123"),
    ]


def test_demo_token_is_read_only(env, demo):
    out = env.client.post("/demo/scan", json={}).json()
    viewer = {"Authorization": f"Bearer {out['token']}"}
    pid = env.client.get("/projects", headers=viewer).json()[0]["id"]
    assert env.client.get(f"/runs/{out['run_id']}/findings", headers=viewer).status_code == 200
    for method, path, body in [
        ("post", "/projects", {"name": "x", "base_url": "https://example.com"}),
        ("post", f"/projects/{pid}/runs", {}),
        ("patch", f"/projects/{pid}", {"base_url": "https://example.com"}),
        ("post", f"/runs/{out['run_id']}/stop", None),
        ("put", f"/projects/{pid}/github", {"repo": "a/b"}),
        ("delete", f"/projects/{pid}", None),
    ]:
        r = env.client.request(method.upper(), path, json=body, headers=viewer)
        assert r.status_code == 403 and "read-only" in r.json()["detail"], (method, path, r.status_code)


def test_demo_hourly_limit_shows_the_latest_finished_scan(env, demo):
    from ghostqa_api.runs import DONE

    ids = []
    for _ in range(2):
        out = env.client.post("/demo/scan", json={}).json()
        ids.append(out["run_id"])
        with env.sessions() as db:
            db.get(Run, uuid.UUID(out["run_id"])).status = DONE  # finish it
            db.commit()
    third = env.client.post("/demo/scan", json={}).json()
    assert third["reused"] is True and third["run_id"] == ids[-1]
    assert len(env.queue.jobs) == 2


def test_demo_account_cannot_log_in_with_a_password(env, demo):
    env.client.post("/demo/scan", json={})
    r = env.client.post("/auth/login", json={"email": "demo@ghostqa.invalid", "password": "password123"})
    assert r.status_code in (401, 422)
    r = env.client.post(
        "/auth/register", json={"email": "demo@ghostqa.invalid", "name": "x", "password": "password123"}
    )
    assert r.status_code in (409, 422)
