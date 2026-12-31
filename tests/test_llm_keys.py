"""Each user can bring their own OpenRouter key; scans use it."""

import uuid

import httpx
import pytest
from conftest import make_project, signup

from ghostqa_api import llm_keys
from ghostqa_api.main import app
from ghostqa_api.models import Project, Run, User

GOOD = "sk-or-v1-" + "a" * 56 + "1234"


@pytest.fixture
def openrouter(env, monkeypatch):
    """Fake OpenRouter: GOOD is a valid key, anything else is rejected."""
    seen = []
    monkeypatch.delenv("GHOSTQA_LLM_BASE_URL", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.url.path == "/api/v1/key"
        if request.headers["Authorization"] == f"Bearer {GOOD}":
            return httpx.Response(200, json={"data": {"label": "mine", "limit": None, "is_free_tier": True}})
        return httpx.Response(401, json={"error": {"message": "No auth credentials found"}})

    app.dependency_overrides[llm_keys.openrouter_client] = lambda: httpx.Client(transport=httpx.MockTransport(handler))
    return seen


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("GHOSTQA_HOSTED", "1")
    monkeypatch.delenv("GHOSTQA_SHARE_SERVER_KEY", raising=False)


def _verified_project(env, auth, url="https://shop.test"):
    p = make_project(env.client, auth, url=url)
    with env.sessions() as db:
        db.get(Project, uuid.UUID(p["id"])).verified = True
        db.commit()
    return p


def _save(env, auth, key=GOOD):
    return env.client.put("/auth/me/openrouter-key", json={"key": key}, headers=auth)


def test_save_key_checks_it_and_stores_it_encrypted(env, openrouter):
    auth = signup(env.client)
    r = _save(env, auth, f"  {GOOD}\n")  # pasted with whitespace around it
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["openrouter_key_hint"] == "sk-or-v1-…1234"
    assert GOOD not in r.text and GOOD not in env.client.get("/auth/me", headers=auth).text
    assert openrouter[-1].headers["Authorization"] == f"Bearer {GOOD}"
    with env.sessions() as db:
        user = db.query(User).one()
        assert user.openrouter_key_encrypted and GOOD not in user.openrouter_key_encrypted
        assert llm_keys.key_for(user) == (GOOD, "user")


def test_rejected_key_is_not_saved(env, openrouter):
    auth = signup(env.client)
    r = _save(env, auth, "sk-or-v1-wrongwrongwrong")
    assert r.status_code == 400 and "rejected this key" in r.json()["detail"]
    assert env.client.get("/auth/me", headers=auth).json()["openrouter_key_hint"] is None


def test_openrouter_unreachable_is_reported(env):
    def down(request):
        raise httpx.ConnectError("no route")

    app.dependency_overrides[llm_keys.openrouter_client] = lambda: httpx.Client(transport=httpx.MockTransport(down))
    r = _save(env, signup(env.client))
    assert r.status_code == 502 and "Could not reach OpenRouter" in r.json()["detail"]


def test_remove_key(env, openrouter):
    auth = signup(env.client)
    _save(env, auth)
    r = env.client.delete("/auth/me/openrouter-key", headers=auth)
    assert r.status_code == 200 and r.json()["openrouter_key_hint"] is None
    with env.sessions() as db:
        assert db.query(User).one().openrouter_key_encrypted is None


def test_keys_are_per_user(env, openrouter):
    a, b = signup(env.client, "a@example.com"), signup(env.client, "b@example.com")
    _save(env, a)
    assert env.client.get("/auth/me", headers=b).json()["openrouter_key_hint"] is None


def test_hosted_ai_scan_needs_your_own_key(env, openrouter, hosted, monkeypatch):
    monkeypatch.setenv("GHOSTQA_ACTIVE_SCANS_PER_USER", "0")  # this test starts two scans in a row
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-server-key-not-for-users")
    auth = signup(env.client)
    p = _verified_project(env, auth)
    assert env.client.get("/auth/me", headers=auth).json()["server_key_available"] is False
    r = env.client.post(f"/projects/{p['id']}/runs", json={}, headers=auth)
    assert r.status_code == 400 and "OpenRouter key" in r.json()["detail"]
    # the free crawler needs no key
    assert env.client.post(f"/projects/{p['id']}/runs", json={"model": "crawler"}, headers=auth).status_code == 201
    _save(env, auth)
    assert env.client.post(f"/projects/{p['id']}/runs", json={}, headers=auth).status_code == 201


def test_hosted_operator_can_share_the_server_key(env, hosted, monkeypatch):
    monkeypatch.setenv("GHOSTQA_SHARE_SERVER_KEY", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-server")
    auth = signup(env.client)
    p = _verified_project(env, auth)
    assert env.client.get("/auth/me", headers=auth).json()["server_key_available"] is True
    assert env.client.post(f"/projects/{p['id']}/runs", json={}, headers=auth).status_code == 201


def test_self_hosted_falls_back_to_the_server_key(env, openrouter, monkeypatch):
    monkeypatch.delenv("GHOSTQA_HOSTED", raising=False)
    monkeypatch.delenv("GHOSTQA_SHARE_SERVER_KEY", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-server")
    auth = signup(env.client)
    p = make_project(env.client, auth, url="http://localhost:3000")
    assert env.client.post(f"/projects/{p['id']}/runs", json={}, headers=auth).status_code == 201
    with env.sessions() as db:
        assert llm_keys.key_for(db.query(User).one()) == ("sk-or-v1-server", "server")
    _save(env, auth)  # your own key wins over the server's
    with env.sessions() as db:
        assert llm_keys.key_for(db.query(User).one()) == (GOOD, "user")


def test_demo_token_cannot_set_a_key(env, openrouter, monkeypatch):
    monkeypatch.setenv("GHOSTQA_DEMO_URL", "http://bugshop:3000")
    token = env.client.post("/demo/scan", json={"mode": "qa"}).json()["token"]
    r = _save(env, {"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_the_worker_uses_the_run_owners_key(env, openrouter, site_url, monkeypatch):
    import worker.jobs as jobs

    monkeypatch.setenv("GHOSTQA_SHARE_SERVER_KEY", "0")
    used = []

    def capture(model, api_key=None):
        used.append((model, api_key))
        raise RuntimeError("stop here")

    monkeypatch.setattr(jobs, "make_decider", capture)
    auth = signup(env.client)
    _save(env, auth)
    p = make_project(env.client, auth, url=site_url.rsplit("/", 1)[0])
    rid = env.client.post(f"/projects/{p['id']}/runs", json={"model": "some/model"}, headers=auth).json()["id"]
    jobs.process_run(rid, sessions=env.sessions, redis=env.redis, storage=env.storage)
    assert used == [("some/model", GOOD)]


def test_ai_run_without_any_key_fails_with_a_clear_reason(env, site_url, monkeypatch):
    import worker.jobs as jobs

    monkeypatch.setenv("GHOSTQA_SHARE_SERVER_KEY", "0")
    auth = signup(env.client)
    p = make_project(env.client, auth, url=site_url.rsplit("/", 1)[0])
    with env.sessions() as db:  # e.g. the key was removed after the scan was queued
        run = Run(project_id=uuid.UUID(p["id"]), model="some/model", max_steps=5, max_cost_usd=0.1)
        db.add(run)
        db.commit()
        rid = str(run.id)
    assert jobs.process_run(rid, sessions=env.sessions, redis=env.redis, storage=env.storage) == "failed"
    with env.sessions() as db:
        assert "Add yours in Settings" in db.get(Run, uuid.UUID(rid)).error
