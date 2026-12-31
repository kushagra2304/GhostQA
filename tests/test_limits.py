"""Limits on a public server: sign-in attempts, new accounts, and scans per user."""

import uuid

import pytest
from conftest import make_project, signup
from sqlalchemy import update
from starlette.requests import Request

from ghostqa_api import limits
from ghostqa_api.models import AuditLog, Project, Run
from ghostqa_api.runs import DONE


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("GHOSTQA_HOSTED", "1")


@pytest.fixture
def verified_project(env, hosted):
    """(login headers, project id) for a site this user has proven they own."""
    auth = signup(env.client)
    return auth, _verified(env, auth)


def _verified(env, auth):
    p = make_project(env.client, auth, url="https://shop.test")
    with env.sessions() as db:
        db.get(Project, uuid.UUID(p["id"])).verified = True
        db.commit()
    return p["id"]


def _login(env, email="a@example.com", password="wrong-password"):
    return env.client.post("/auth/login", json={"email": email, "password": password})


def _scan(env, auth, project_id, **body):
    return env.client.post(f"/projects/{project_id}/runs", json={"model": "crawler", **body}, headers=auth)


def _finish_all(env):
    with env.sessions() as db:
        db.execute(update(Run).values(status=DONE))
        db.commit()


# --- signing in ---------------------------------------------------------------------


def test_wrong_passwords_are_limited(env):
    signup(env.client)
    assert [_login(env).status_code for _ in range(10)] == [401] * 10
    blocked = _login(env, email="A@Example.com")  # upper case is the same account
    assert blocked.status_code == 429 and "Try again in 15 minutes" in blocked.json()["detail"]
    assert 0 < int(blocked.headers["Retry-After"]) <= 15 * 60
    assert _login(env, password="password123").status_code == 429  # the right password cannot be confirmed either
    assert _login(env, email="b@example.com").status_code == 401  # other accounts still work


def test_unknown_emails_are_limited_the_same_way(env):
    """Otherwise the limit would reveal which emails have an account."""
    assert [_login(env, email="nobody@example.com").status_code for _ in range(11)] == [401] * 10 + [429]


def test_signing_in_clears_the_count(env):
    signup(env.client)
    for _ in range(3):
        for _ in range(9):
            assert _login(env).status_code == 401
        assert _login(env, password="password123").status_code == 200


def test_one_address_cannot_try_many_accounts(env, monkeypatch):
    monkeypatch.setenv("GHOSTQA_LOGIN_FAILURES_PER_IP", "3")
    codes = [_login(env, email=f"user{i}@example.com").status_code for i in range(4)]
    assert codes == [401, 401, 401, 429]


def test_correct_sign_ins_do_not_use_up_the_address_limit(env, monkeypatch):
    monkeypatch.setenv("GHOSTQA_LOGIN_FAILURES_PER_IP", "3")
    signup(env.client)
    assert [_login(env, password="password123").status_code for _ in range(6)] == [200] * 6


def test_limit_ends_after_the_window(env):
    signup(env.client)
    for _ in range(11):
        _login(env)
    keys = env.redis.keys("ghostqa:limit:*")
    assert keys and all(env.redis.ttl(k) > 0 for k in keys)  # every counter expires by itself
    env.redis.delete(*keys)
    assert _login(env, password="password123").status_code == 200


def test_sign_in_still_works_when_redis_is_down(env):
    from redis import ConnectionError as RedisDown

    from ghostqa_api.deps import redis_dep
    from ghostqa_api.main import app

    class DownRedis:
        def __getattr__(self, name):
            raise RedisDown("no redis")

    signup(env.client)
    app.dependency_overrides[redis_dep] = lambda: DownRedis()
    assert _login(env, password="password123").status_code == 200


# --- signing up ---------------------------------------------------------------------


def test_signups_are_limited_on_the_hosted_service(env, hosted):
    for i in range(5):
        signup(env.client, f"user{i}@example.com")
    r = env.client.post("/auth/register", json={"email": "six@example.com", "name": "x", "password": "password123"})
    assert r.status_code == 429 and "Too many new accounts" in r.json()["detail"]


def test_signups_are_not_limited_when_self_hosted(env):
    for i in range(8):
        signup(env.client, f"user{i}@example.com")


@pytest.mark.parametrize(
    "host, expected",
    [
        ("203.0.113.9", "203.0.113.9"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::"),  # one user has a whole /64
        ("2001:db8:1:2:bbbb::9", "2001:db8:1:2::"),
        ("::ffff:203.0.113.9", "203.0.113.9"),
        ("testclient", "testclient"),
    ],
)
def test_client_address(host, expected):
    assert limits.client_address(Request({"type": "http", "client": (host, 1234)})) == expected


# --- scans --------------------------------------------------------------------------


def test_one_active_scan_per_user(env, verified_project):
    auth, project = verified_project
    first = _scan(env, auth, project)
    assert first.status_code == 201
    second = _scan(env, auth, project)
    assert second.status_code == 429 and "already have a scan" in second.json()["detail"]
    assert _scan(env, auth, _verified(env, auth)).status_code == 429  # a second project does not help

    other = signup(env.client, "b@example.com")
    assert _scan(env, other, _verified(env, other)).status_code == 201  # other users are not affected

    env.client.post(f"/runs/{first.json()['id']}/stop", headers=auth)
    assert _scan(env, auth, project).status_code == 201


def test_daily_scan_limit(env, verified_project):
    auth, project = verified_project
    for _ in range(5):
        last = _scan(env, auth, project)
        assert last.status_code == 201
        _finish_all(env)
    r = _scan(env, auth, project)
    assert r.status_code == 429 and "your 5 scans" in r.json()["detail"]
    assert env.client.post(f"/runs/{last.json()['id']}/retry", headers=auth).status_code == 429  # a retry is a scan

    assert env.client.delete(f"/projects/{project}", headers=auth).status_code == 204
    assert _scan(env, auth, _verified(env, auth)).status_code == 429  # deleting the project gives nothing back

    with env.sessions() as db:  # a day later
        db.execute(update(AuditLog).values(created_at=limits.now() - limits.timedelta(hours=25)))
        db.commit()
    assert _scan(env, auth, _verified(env, auth)).status_code == 201


def test_step_limit(env, verified_project):
    auth, project = verified_project
    r = _scan(env, auth, project, max_steps=101)
    assert r.status_code == 400 and "at most 100 steps" in r.json()["detail"]
    assert _scan(env, auth, project, max_steps=100).status_code == 201


def test_self_hosted_has_no_scan_limits(env):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    assert [_scan(env, auth, p["id"], max_steps=500).status_code for _ in range(7)] == [201] * 7


def test_limits_can_be_changed(env, verified_project, monkeypatch):
    monkeypatch.setenv("GHOSTQA_ACTIVE_SCANS_PER_USER", "0")
    monkeypatch.setenv("GHOSTQA_SCANS_PER_DAY", "7")
    auth, project = verified_project
    assert [_scan(env, auth, project).status_code for _ in range(8)] == [201] * 7 + [429]


def test_demo_scan_goes_ahead_of_waiting_scans(env, verified_project, monkeypatch):
    monkeypatch.setenv("GHOSTQA_DEMO_URL", "http://bugshop:3000")
    auth, project = verified_project
    waiting = _scan(env, auth, project).json()
    demo = env.client.post("/demo/scan", json={}).json()
    assert env.queue.job_ids == [f"run-{demo['run_id']}", f"run-{waiting['id']}"]
