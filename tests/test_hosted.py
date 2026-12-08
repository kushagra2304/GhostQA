"""Phase 8: the hosted service (GHOSTQA_HOSTED=1) never scans or fetches the server's own network."""

import uuid
from urllib.parse import urlparse

import pytest
from conftest import make_project, signup

from ghostqa_api.models import Project
from ghostqa_api.verification import check_file
from worker.security import targets


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("GHOSTQA_HOSTED", "1")


def _verify(env, project_id):
    with env.sessions() as db:
        db.get(Project, uuid.UUID(project_id)).verified = True
        db.commit()


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:5432",
        "http://127.0.0.1:8100",
        "http://10.1.2.3",
        "http://169.254.169.254/computeMetadata/v1/",  # cloud metadata
        "http://metadata.google.internal",
        "http://storage:9000",  # Docker service name
        "http://[::1]/",
        "http://100.64.0.1",  # carrier-grade NAT: not global
    ],
)
def test_private_urls(url):
    assert targets.is_private_url(url)


def test_public_name_resolving_to_a_private_address_counts_as_private(monkeypatch):
    targets._resolves_private.cache_clear()
    monkeypatch.setattr(targets.socket, "getaddrinfo", lambda host, port: [(2, 1, 6, "", ("10.0.0.7", 0))])
    assert targets.is_private_url("https://evil.example.com")
    targets._resolves_private.cache_clear()
    monkeypatch.setattr(targets.socket, "getaddrinfo", lambda host, port: [(2, 1, 6, "", ("93.184.216.34", 0))])
    assert not targets.is_private_url("https://example.com")
    targets._resolves_private.cache_clear()


def test_self_hosted_keeps_localhost_exempt(env):
    auth = signup(env.client)
    p = make_project(env.client, auth, url="http://localhost:3000")
    assert p["security_allowed"] is True
    assert env.client.post(f"/projects/{p['id']}/runs", json={}, headers=auth).status_code == 201


def test_hosted_refuses_private_targets_in_every_mode(env, hosted):
    auth = signup(env.client)
    p = make_project(env.client, auth, url="http://localhost:3000")
    assert p["security_allowed"] is False
    r = env.client.post(f"/projects/{p['id']}/runs", json={}, headers=auth)
    assert r.status_code == 403 and "localhost or private-network" in r.json()["detail"]
    _verify(env, p["id"])  # even if somehow marked verified
    r = env.client.post(f"/projects/{p['id']}/runs", json={"mode": "security", "accept_terms": True}, headers=auth)
    assert r.status_code == 403
    v = env.client.get(f"/projects/{p['id']}/verification", headers=auth).json()
    assert v["local_target"] is False and v["security_allowed"] is False


def test_hosted_needs_a_verified_domain_even_for_qa(env, hosted):
    auth = signup(env.client)
    p = make_project(env.client, auth, url="https://shop.test")
    crawl = {"model": "crawler"}  # AI scans on the hosted service also need the user's key (test_llm_keys)
    r = env.client.post(f"/projects/{p['id']}/runs", json=crawl, headers=auth)
    assert r.status_code == 403 and "proof that you own" in r.json()["detail"]
    _verify(env, p["id"])
    assert env.client.post(f"/projects/{p['id']}/runs", json=crawl, headers=auth).status_code == 201


def test_hosted_demo_still_scans_its_own_shop(env, hosted, monkeypatch):
    monkeypatch.setenv("GHOSTQA_DEMO_URL", "http://bugshop:3000")
    for mode in ("qa", "security"):
        r = env.client.post("/demo/scan", json={"mode": mode})
        assert r.status_code == 200 and r.json()["reused"] is False, r.text


def test_hosted_verification_never_fetches_private_addresses(hosted):
    ok, detail = check_file("http://169.254.169.254/.well-known/ghostqa-abc.txt", "abc")
    assert not ok and "PermissionError" in detail


def test_hosted_scan_browser_cannot_reach_private_addresses(site_url, monkeypatch, hosted):
    """The page (served from 127.0.0.1, standing in for a public site) asks for http://localhost/..."""
    from worker.browser.session import BrowserSession

    monkeypatch.setattr(targets, "is_private_url", lambda url: urlparse(url).hostname == "localhost")
    port = urlparse(site_url).port
    with BrowserSession(site_url) as s:
        assert s.block_private
        s.navigate(site_url)
        s.drain_events()
        got = s.page.evaluate(f"fetch('http://localhost:{port}/index.html').then(() => 'loaded', () => 'blocked')")
        events = s.drain_events()
    assert got == "blocked"
    assert any(e.kind == "blocked_private" for e in events)
